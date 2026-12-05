"""Command line: python -m voiceguard {pipeline,audit,generate}."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="voiceguard", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("pipeline", help="generate data, train T4, audit, evaluate, benchmark, report")
    p.add_argument("--out", default="out")
    p.add_argument("--policy", default=None)
    p.add_argument("--bench-n", type=int, default=20000)
    p.add_argument("--heldout-n", type=int, default=5000)

    a = sub.add_parser("audit", help="audit a JSONL file of calls ('-' = stdin); findings to stdout or --out")
    a.add_argument("--input", required=True)
    a.add_argument("--out", default=None, help="write results JSONL here instead of stdout")
    a.add_argument("--policy", default=None)
    a.add_argument("--model", default=None, help="T4 model JSON (from pipeline: out/t4_model.json)")

    g = sub.add_parser("generate", help="write a synthetic labelled dataset")
    g.add_argument("--n", type=int, default=1000)
    g.add_argument("--seed", type=int, default=7)
    g.add_argument("--phrasing", choices=["train", "heldout"], default="heldout")
    g.add_argument("--calls", required=True)
    g.add_argument("--labels", required=True)

    args = ap.parse_args(argv)
    if args.cmd == "pipeline":
        from .pipeline import run_pipeline

        run_pipeline(args.out, args.policy, n_bench=args.bench_n, n_heldout=args.heldout_n)
        return 0
    if args.cmd == "audit":
        from .engine import audit_lines
        from .ml import T4Model
        from .policy import load_policy

        policy = load_policy(args.policy)
        model = T4Model.load(args.model) if args.model else None
        src = sys.stdin if args.input == "-" else open(args.input, encoding="utf-8")
        with src:
            results = audit_lines(src, policy, model)
        sink = open(args.out, "w", encoding="utf-8", newline="\n") if args.out else sys.stdout
        with sink if args.out else _nullcontext(sink):
            for r in results:
                sink.write(json.dumps(r.to_dict(), sort_keys=True, ensure_ascii=False) + "\n")
        counts = Counter(r.verdict.name for r in results)
        print(f"audited {len(results)} calls: " + ", ".join(f"{k}={counts.get(k, 0)}"
              for k in ("PASS", "FLAG", "ESCALATE")), file=sys.stderr)
        return 0
    if args.cmd == "generate":
        from .synth.generator import generate, write_dataset

        lines, labels = generate(args.n, args.seed, args.phrasing)
        Path(args.calls).parent.mkdir(parents=True, exist_ok=True)
        write_dataset(args.calls, args.labels, lines, labels)
        return 0
    return 2


class _nullcontext:
    def __init__(self, x):
        self.x = x

    def __enter__(self):
        return self.x

    def __exit__(self, *exc):
        return False


if __name__ == "__main__":
    raise SystemExit(main())
