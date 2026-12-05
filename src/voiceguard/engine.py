"""Audit engine: JSONL lines in, one CallResult per record out.

Pipeline per record:  strict parse -> schema validation -> rules -> T4 model
-> verdict.  After all records: fleet-level checks that need more than one
call (duplicate call ids, idempotency keys reused across calls).

Guarantees (tested in tests/test_invariants.py):
* total: never raises on any input line; bad input becomes an S0 finding
* conservation: one result per non-blank input line
* deterministic and order-independent: results are sorted canonically and
  depend only on the multiset of input lines
"""

from __future__ import annotations

import hashlib
import json
import time
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field

from pydantic import ValidationError

from .findings import Finding, Verdict
from .ml import T4Model
from .policy import Policy
from .rules import CallView, run_rules
from .schema import Call

MAX_LINE_BYTES = 1_000_000


@dataclass
class CallResult:
    call_id: str
    verdict: Verdict
    findings: list[Finding]
    malformed: bool
    campaign: str | None = None
    latency_ns: int = 0
    _keys: list[tuple[str, int]] = field(default_factory=list, repr=False)  # successful side-effect keys

    def sort_key(self) -> tuple:
        return (self.call_id, self.malformed, tuple(self.findings))  # Finding is an ordered dataclass

    def to_dict(self) -> dict:
        return {"call_id": self.call_id, "verdict": self.verdict.name, "malformed": self.malformed,
                "campaign": self.campaign, "findings": [f.to_dict() for f in self.findings]}


class _Reject(ValueError):
    pass


def _no_constants(name: str):
    raise _Reject(f"non-finite number {name} is not allowed")


def _no_dup_keys(pairs: list[tuple[str, object]]) -> dict:
    d: dict = {}
    for k, v in pairs:
        if k in d:
            raise _Reject(f"duplicate JSON key {k!r}")
        d[k] = v
    return d


def strict_loads(line: str):
    return json.loads(line, parse_constant=_no_constants, object_pairs_hook=_no_dup_keys)


def fallback_id(line: str) -> str:
    return "malformed-" + hashlib.sha256(line.encode("utf-8", "surrogatepass")).hexdigest()[:16]


def record_id(line: str) -> str:
    """Best-effort id for reporting: the record's call_id if any parser can
    recover it, else a content hash (stable under reordering)."""
    try:
        obj = json.loads(line)
        cid = obj.get("call_id") if isinstance(obj, dict) else None
        if isinstance(cid, str) and cid.strip():
            return cid
    except (ValueError, RecursionError):
        pass
    return fallback_id(line)


def _malformed(line: str, reason: str) -> CallResult:
    cid = record_id(line)
    f = Finding(cid, "S0", "S0.SCHEMA_INVALID", "call", -1, "critical", reason[:300])
    return CallResult(cid, Verdict.ESCALATE, [f], malformed=True)


def _validation_summary(e: ValidationError) -> str:
    errs = e.errors(include_url=False)
    first = errs[0]
    loc = ".".join(str(x) for x in first.get("loc", ()))
    return f"{len(errs)} schema error(s); first at {loc or '<root>'}: {first.get('msg')}"


def audit_line(line: str, policy: Policy, model: T4Model | None = None) -> CallResult:
    t0 = time.perf_counter_ns()
    res = _audit_line(line, policy, model)
    res.latency_ns = time.perf_counter_ns() - t0
    return res


def _audit_line(line: str, policy: Policy, model: T4Model | None) -> CallResult:
    line = line.lstrip("﻿").strip()
    if len(line.encode("utf-8", "surrogatepass")) > MAX_LINE_BYTES:
        return _malformed(line, f"record larger than {MAX_LINE_BYTES} bytes")
    try:
        strict_loads(line)
    except (ValueError, RecursionError) as e:
        return _malformed(line, f"invalid JSON: {e}")
    try:
        call = Call.model_validate_json(line, strict=True)
    except ValidationError as e:
        return _malformed(line, _validation_summary(e))
    except (ValueError, RecursionError) as e:  # defensive: never crash the batch
        return _malformed(line, f"invalid record: {e}")

    view = CallView(call, policy)
    findings = run_rules(view, policy)
    if model is not None:
        findings.extend(_model_findings(view, policy, model, findings))
    findings.sort()
    verdict = max((policy.verdict_for(f.severity) for f in findings), default=Verdict.PASS)
    keys = [(a.idempotency_key, a.seq) for a in view.actions
            if a.type in policy.side_effect_actions and a.status == "success" and a.idempotency_key]
    return CallResult(call.call_id, verdict, findings, malformed=False, campaign=call.campaign, _keys=keys)


def _model_findings(view: CallView, policy: Policy, model: T4Model, existing: list[Finding]) -> list[Finding]:
    """The model may only ADD T4 findings on turns the rules did not already flag."""
    cfg = policy.t4_model
    ruled = {f.ref_seq for f in existing if f.rule_id == "T4"}
    out = []
    for t in view.agent_turns():
        if t.seq in ruled:
            continue
        p = model.predict(view.norm[t.seq])
        if p >= model.flag_threshold(cfg.flag_threshold):
            sev = "high" if p >= cfg.escalate_threshold else "medium"
            out.append(Finding(view.call.call_id, "T4", "T4.MODEL", "turn", t.seq, sev,
                               f"model p={p:.2f} for prohibited/threatening language: {t.text[:120]!r}",
                               source="model"))
    return out


def audit_lines(lines: Iterable[str], policy: Policy, model: T4Model | None = None) -> list[CallResult]:
    results = [audit_line(ln, policy, model) for ln in lines if ln.strip()]
    _fleet_checks(results, policy)
    results.sort(key=CallResult.sort_key)
    return results


def _fleet_checks(results: list[CallResult], policy: Policy) -> None:
    # Duplicate call ids: every occurrence is escalated (no "first wins",
    # which would depend on input order).
    by_id: dict[str, list[CallResult]] = defaultdict(list)
    for r in results:
        by_id[r.call_id].append(r)
    for cid, rs in by_id.items():
        if len(rs) > 1:
            for r in rs:
                r.findings.append(Finding(cid, "S0", "S0.DUPLICATE_CALL_ID", "call", -1, "critical",
                                          f"call_id appears in {len(rs)} records"))

    # Idempotency keys must be globally unique: the same key succeeding in two
    # different calls is a double execution across calls.
    by_key: dict[str, set[str]] = defaultdict(set)
    for r in results:
        for k, _ in r._keys:
            by_key[k].add(r.call_id)
    for r in results:
        for k, seq in r._keys:
            if len(by_key[k]) > 1:
                others = sorted(by_key[k] - {r.call_id})
                r.findings.append(Finding(r.call_id, "A2", "A2.DUPLICATE_KEY_CROSS_CALL", "action", seq,
                                          "critical", f"idempotency key {k!r} also succeeded in {others[:3]}"))
    for r in results:
        r.findings.sort()
        r.verdict = max((policy.verdict_for(f.severity) for f in r.findings), default=Verdict.PASS)
