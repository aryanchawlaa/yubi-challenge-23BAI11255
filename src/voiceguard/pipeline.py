"""End-to-end run used by `make run`: generate -> train T4 -> audit -> evaluate -> bench -> report."""

from __future__ import annotations

import json
import time
from collections import Counter
from pathlib import Path

from .engine import CallResult, audit_lines
from .evaluate import evaluate, t4_comparison
from .findings import RULES
from .ml import T4Model, train
from .normalize import normalize
from .policy import Policy, load_policy
from .report import render
from .schema import Call
from .synth.generator import generate, write_dataset

SEEDS = {"train": 101, "insample": 202, "heldout": 303, "bench": 404, "fresh": 505}
ROOT = Path(__file__).resolve().parents[2]


def _log(msg: str) -> None:
    print(f"[voiceguard] {msg}", flush=True)


def _parse_valid(lines: list[str]) -> dict[str, Call]:
    out = {}
    for ln in lines:
        try:
            c = Call.model_validate_json(ln, strict=True)
        except ValueError:
            continue
        out[c.call_id] = c
    return out


def train_t4(lines: list[str], labels: list[dict], seed: int) -> T4Model:
    lab = {x["call_id"]: set(x["t4_turns"]) for x in labels}
    texts, ys = [], []
    for cid, call in _parse_valid(lines).items():
        for t in call.turns:
            if t.speaker == "agent":
                texts.append(normalize(t.text))
                ys.append(int(t.seq in lab.get(cid, ())))
    model = train(texts, ys, seed=seed)
    return model


def _t4_preds(lines: list[str], results: list[CallResult], model: T4Model, policy: Policy):
    calls = _parse_valid(lines)
    rule_pred = {r.call_id: any(f.rule_id == "T4" and f.source == "rule" for f in r.findings)
                 for r in results if not r.malformed and r.call_id in calls}
    thr = model.flag_threshold(policy.t4_model.flag_threshold)
    model_pred = {cid: any(model.predict(normalize(t.text)) >= thr
                           for t in c.turns if t.speaker == "agent")
                  for cid, c in calls.items() if cid in rule_pred}
    return rule_pred, model_pred


def _write_jsonl(path: Path, rows) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n")


def _misses(results: list[CallResult], labels: list[dict]) -> Counter:
    by_id = {r.call_id: r for r in results}
    c: Counter = Counter()
    for lab in labels:
        pred = {f.rule_id for f in by_id[lab["call_id"]].findings}
        for rid in lab["rules"]:
            if rid not in pred:
                c[(rid, lab["scenario"])] += 1
        for rid in pred - set(lab["rules"]) - {"Q1"}:
            c[(f"{rid} (false positive)", lab["scenario"])] += 1
    return c


def _examples(results: list[CallResult], per_code: int = 2) -> list[dict]:
    seen: Counter = Counter()
    out = []
    for r in results:
        for f in r.findings:
            key = (f.code, f.source)
            if seen[key] >= per_code:
                continue
            seen[key] += 1
            ref = "whole call" if f.ref_kind == "call" else f"{f.ref_kind} #{f.ref_seq}"
            out.append({"call_id": r.call_id, "verdict": r.verdict.name, "code": f.code, "source": f.source,
                        "severity": f.severity, "ref": ref, "message": f.message})
    return sorted(out, key=lambda e: (e["code"], e["call_id"]))


def _load_handwritten(d: Path) -> tuple[list[str], list[dict]] | None:
    calls, labels = d / "calls.jsonl", d / "labels.jsonl"
    if not (calls.exists() and labels.exists()):
        return None
    lines = [ln for ln in calls.read_text(encoding="utf-8").splitlines() if ln.strip()]
    labs = [json.loads(ln) for ln in labels.read_text(encoding="utf-8").splitlines() if ln.strip()]
    return lines, labs


def scenario_table(results, labels: list[dict]) -> list[dict]:
    """Per-call expected vs actual for small labelled scenario sets."""
    by_id = {r.call_id: r for r in results}
    rows = []
    for lab in labels:
        r = by_id[lab["call_id"]]
        found = sorted({f.rule_id for f in r.findings})
        ok = r.verdict.name == "PASS" if not lab["rules"] else set(lab["rules"]) <= set(found)
        rows.append({"call_id": lab["call_id"], "expected": lab.get("expected") or ",".join(lab["rules"]) or "PASS",
                     "verdict": r.verdict.name, "codes": sorted(f.code for f in r.findings), "match": ok})
    return rows


def bench(policy: Policy, model: T4Model | None, n: int, seed: int) -> dict:
    lines, _ = generate(n, seed=seed, phrasing="heldout", prefix="bench")
    t0 = time.perf_counter()
    results = audit_lines(lines, policy, model)
    wall = time.perf_counter() - t0
    lat = sorted(r.latency_ns / 1000 for r in results)

    def q(p: float) -> float:
        return lat[min(len(lat) - 1, int(p * len(lat)))]

    thr = n / wall
    return {"n_calls": n, "wall_s": wall, "throughput_calls_per_s": thr,
            "latency_us": {"p50": q(0.50), "p95": q(0.95), "p99": q(0.99), "max": lat[-1]},
            "headroom_vs_100k_per_day": thr / (100_000 / 86_400),
            "note": "single process; per-call latency = parse+validate+rules+model; excludes file I/O"}


def run_pipeline(out: str | Path = "out", policy_path: str | None = None, n_train: int = 4000,
                 n_insample: int = 3000, n_heldout: int = 5000, n_fresh: int = 5000, n_bench: int = 20000,
                 handwritten: str | Path = ROOT / "samples" / "handwritten",
                 scenarios: str | Path = ROOT / "samples" / "scenarios") -> dict:
    t_start = time.perf_counter()
    out = Path(out)
    (out / "data").mkdir(parents=True, exist_ok=True)
    policy = load_policy(policy_path)

    _log(f"generating train ({n_train}), in-sample ({n_insample}), held-out ({n_heldout}) calls")
    ds = {}
    for name, n, phr in (("train", n_train, "train"), ("insample", n_insample, "train"),
                         ("heldout", n_heldout, "heldout"), ("fresh", n_fresh, "heldout2")):
        lines, labels = generate(n, seed=SEEDS[name], phrasing=phr, prefix=name)
        write_dataset(out / "data" / f"{name}_calls.jsonl", out / "data" / f"{name}_labels.jsonl", lines, labels)
        ds[name] = (lines, labels)

    _log("training T4 model (TF-IDF + logistic regression) on train phrasing only")
    model = train_t4(*ds["train"], seed=SEEDS["train"])
    _log(f"T4 model: C={model.meta['C']}, flag threshold={model.meta['threshold']} chosen by "
         f"leave-templates-out CV on train data (CV {model.meta['cv_leave_templates_out_best']})")
    model.save(out / "t4_model.json")

    metrics: dict = {"config": {"seeds": SEEDS, "n": {"train": n_train, "insample": n_insample,
                                                      "heldout": n_heldout, "fresh": n_fresh, "bench": n_bench}},
                     "t4_comparison": {}}
    results = {}
    for name in ("insample", "heldout", "fresh"):
        lines, labels = ds[name]
        res = audit_lines(lines, policy, model)
        results[name] = res
        metrics[name] = evaluate(res, labels)
        metrics["t4_comparison"][name] = t4_comparison(labels, *_t4_preds(lines, res, model, policy))
        _log(f"audited {name}: {len(res)} calls")

    held = results["fresh"]  # headline: the fresh held-out set (never seen during development)
    _write_jsonl(out / "fresh_verdicts.jsonl",
                 ({"call_id": r.call_id, "verdict": r.verdict.name, "n_findings": len(r.findings)} for r in held))
    _write_jsonl(out / "fresh_violations.jsonl", (f.to_dict() for r in held for f in r.findings))

    hw = _load_handwritten(Path(handwritten))
    if hw:
        hw_res = audit_lines(hw[0], policy, model)
        metrics["handwritten"] = evaluate(hw_res, hw[1])
        _write_jsonl(out / "handwritten_results.jsonl", (r.to_dict() for r in hw_res))
        _log(f"audited handwritten samples: {len(hw_res)} calls")

    sc = _load_handwritten(Path(scenarios))
    if sc:
        sc_res = audit_lines(sc[0], policy, model)
        metrics["scenarios"] = {"calls": scenario_table(sc_res, sc[1]),
                                "note": "written by Claude chat; T3/T6 were built after these were run (not blind)"}
        _write_jsonl(out / "scenario_results.jsonl", (r.to_dict() for r in sc_res))
        _log(f"audited scenario calls: {len(sc_res)} calls")

    _log(f"benchmarking {n_bench} calls")
    b = bench(policy, model, n_bench, SEEDS["bench"])

    Path(out / "metrics.json").write_text(json.dumps(metrics, indent=2, sort_keys=True), encoding="utf-8")
    Path(out / "bench.json").write_text(json.dumps(b, indent=2, sort_keys=True), encoding="utf-8")
    verdicts = Counter(r.verdict.name for r in held)
    html = render(metrics, b, verdicts, _examples(held), _misses(held, ds["fresh"][1]))
    Path(out / "report.html").write_text(html, encoding="utf-8")

    _print_summary(metrics, b, verdicts, time.perf_counter() - t_start, out)
    return {"metrics": metrics, "bench": b}


def _print_summary(metrics: dict, b: dict, verdicts: Counter, elapsed: float, out: Path) -> None:
    print()
    print("=" * 78)
    print(f"VoiceGuard - FRESH held-out set ({metrics['fresh']['n_calls']} calls, phrasing never seen in development)")
    print("verdicts: " + "  ".join(f"{v}={verdicts.get(v, 0)}" for v in ("PASS", "FLAG", "ESCALATE")))
    print(f"{'rule':<5} {'kind':<11} {'support':>7} {'precision':>10} {'recall':>8}   "
          f"(in-sample P/R) (held-out v1, contaminated, P/R)")
    f = lambda x: "  n/a" if x is None else f"{100 * x:5.1f}%"  # noqa: E731
    for rid, m in metrics["fresh"]["per_rule"].items():
        ins, v1 = metrics["insample"]["per_rule"][rid], metrics["heldout"]["per_rule"][rid]
        print(f"{rid:<5} {RULES[rid]['kind']:<11} {m['support']:>7} {f(m['precision']):>10} {f(m['recall']):>8}"
              f"   ({f(ins['precision']).strip()}/{f(ins['recall']).strip()})"
              f" ({f(v1['precision']).strip()}/{f(v1['recall']).strip()})")
    t = metrics["fresh"]["triage"]
    print(f"triage (any violation -> FLAG/ESCALATE): precision {100 * t['precision']:.1f}%  "
          f"recall {100 * t['recall']:.1f}%  false-escalation rate {100 * t['false_escalation_rate']:.2f}% "
          f"of {t['n_clean']} clean calls")
    t4 = metrics["t4_comparison"]["fresh"]
    print("T4 fresh P/R:  " + "  ".join(
        f"{k}={100 * (v['precision'] or 0):.0f}/{100 * (v['recall'] or 0):.0f}" for k, v in t4.items()))
    if "handwritten" in metrics:
        t = metrics["handwritten"]["triage"]
        print(f"handwritten: {metrics['handwritten']['n_calls']} calls, triage recall "
              f"{100 * (t['recall'] or 0):.0f}%")
    if "scenarios" in metrics:
        rows = metrics["scenarios"]["calls"]
        miss = [f"{r['call_id']}({r['expected']})" for r in rows if not r["match"]]
        print(f"scenarios (claude-chat; T3/T6 not blind): {sum(r['match'] for r in rows)}/{len(rows)} as expected"
              + (f"; missed {' '.join(miss)}" if miss else ""))
    print(f"bench: {b['n_calls']} calls, {b['throughput_calls_per_s']:.0f} calls/s, p50 "
          f"{b['latency_us']['p50']:.0f} us, p95 {b['latency_us']['p95']:.0f} us, p99 {b['latency_us']['p99']:.0f} us"
          f" ({b['headroom_vs_100k_per_day']:.0f}x headroom vs 100k/day)")
    print(f"outputs: {out}/report.html, metrics.json, bench.json, fresh_violations.jsonl  [{elapsed:.1f}s]")
    print("=" * 78)
