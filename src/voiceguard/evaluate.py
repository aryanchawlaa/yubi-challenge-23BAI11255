"""Call-level precision / recall against ground-truth labels, with Wilson 95% CIs."""

from __future__ import annotations

import math
from collections.abc import Iterable

from .engine import CallResult
from .findings import RULES, Verdict


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def prf(tp: int, fp: int, fn: int) -> dict:
    prec = tp / (tp + fp) if tp + fp else None
    rec = tp / (tp + fn) if tp + fn else None
    f1 = 2 * prec * rec / (prec + rec) if prec and rec else (0.0 if prec is not None and rec is not None else None)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": prec, "recall": rec, "f1": f1,
            "precision_ci95": wilson(tp, tp + fp), "recall_ci95": wilson(tp, tp + fn)}


def evaluate(results: Iterable[CallResult], labels: Iterable[dict],
             rule_ids: Iterable[str] = RULES, source: str | None = None) -> dict:
    """Score predictions per rule. ``source`` restricts to findings from 'rule' or 'model'."""
    by_id = {r.call_id: r for r in results}
    labels = list(labels)
    missing = [lab["call_id"] for lab in labels if lab["call_id"] not in by_id]
    if missing:
        raise ValueError(f"{len(missing)} labelled calls have no audit result, e.g. {missing[:3]}")
    per_rule = {}
    for rid in rule_ids:
        tp = fp = fn = 0
        for lab in labels:
            r = by_id[lab["call_id"]]
            pred = any(f.rule_id == rid and (source is None or f.source == source) for f in r.findings)
            gold = rid in lab["rules"]
            tp += pred and gold
            fp += pred and not gold
            fn += gold and not pred
        per_rule[rid] = {**prf(tp, fp, fn), "kind": RULES[rid]["kind"], "support": tp + fn}

        # Split by evidence tier: strong findings vs *.UNCERTAIN (escalate-for-review).
        tiers = {}
        for tier in ("strong", "uncertain"):
            ttp = tfp = 0
            for lab in labels:
                fs = [f for f in by_id[lab["call_id"]].findings if f.rule_id == rid
                      and (source is None or f.source == source)]
                strong = any("UNCERTAIN" not in f.code for f in fs)
                hit = strong if tier == "strong" else (bool(fs) and not strong)
                ttp += hit and rid in lab["rules"]
                tfp += hit and rid not in lab["rules"]
            tiers[tier] = {"tp": ttp, "fp": tfp, "precision": ttp / (ttp + tfp) if ttp + tfp else None}
        per_rule[rid]["tiers"] = tiers

    # Call-level triage: does the call get routed to a human when it should?
    tp = fp = fn = tn = 0
    clean = escalated_clean = 0
    for lab in labels:
        verdict = by_id[lab["call_id"]].verdict
        flagged = verdict != Verdict.PASS
        bad = bool(lab["rules"])
        tp += flagged and bad
        fp += flagged and not bad
        fn += bad and not flagged
        tn += not bad and not flagged
        clean += not bad
        escalated_clean += (not bad) and verdict == Verdict.ESCALATE
    triage = {**prf(tp, fp, fn), "tn": tn, "false_positive_rate": fp / (fp + tn) if fp + tn else None,
              # share of violation-free calls sent to a human as ESCALATE
              "false_escalation_rate": escalated_clean / clean if clean else None,
              "false_escalation_ci95": wilson(escalated_clean, clean), "n_clean": clean}
    return {"n_calls": len(labels), "per_rule": per_rule, "triage": triage}


def t4_comparison(labels: list[dict], rule_pred: dict[str, bool], model_pred: dict[str, bool]) -> dict:
    """Rules vs model vs union (the deployed combination) for T4, call level."""
    out = {}
    for name, pred in (("rules", rule_pred),
                       ("model", model_pred),
                       ("rules_or_model", {k: rule_pred[k] or model_pred[k] for k in rule_pred})):
        tp = fp = fn = 0
        for lab in labels:
            if lab["call_id"] not in pred:
                continue  # malformed records: no transcript to score
            p, g = pred[lab["call_id"]], "T4" in lab["rules"]
            tp += p and g
            fp += p and not g
            fn += g and not p
        out[name] = prf(tp, fp, fn)
    return out
