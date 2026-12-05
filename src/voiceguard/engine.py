"""Audit engine: JSONL lines in, one CallResult per record out.

Pipeline per record:  strict parse -> schema validation -> rules -> T4 model
-> verdict.  After all records: fleet-level checks that need more than one
call (duplicate call ids, idempotency keys reused across calls).

Guarantees (tested in tests/test_invariants.py):
* total: never raises on any input line; bad input becomes an S0 finding, and
  any unexpected exception on one record escalates that record (S0.AUDIT_ERROR)
  while the rest of the batch is still audited
* conservation: one result per non-blank input line
* deterministic and order-independent: results are sorted canonically and
  depend only on the multiset of input lines
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import math
import re
import time
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field

from pydantic import ValidationError

from .findings import Finding, Verdict
from .ml import T4Model
from .policy import Policy
from .rules import CallView, quote, redact, run_rules
from .schema import Call

MAX_LINE_BYTES = 1_000_000
MAX_JSON_INT = 2**53  # beyond this JSON integers are not portable and overflow float maths
# Only an escaped surrogate ("\ud800" written as an escape) can put a lone
# surrogate into a parsed string; the slow encodability check runs only then.
_SURROGATE_ESCAPE = re.compile(r"\\u[dD][89a-fA-F]")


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


def _bounded_int(s: str) -> int:
    if len(s) > 20 or abs(int(s)) > MAX_JSON_INT:
        raise _Reject(f"{len(s)}-character integer is outside +/-2^53")
    return int(s)


def _finite_float(s: str) -> float:
    x = float(s)
    if not math.isfinite(x):  # "1e400" parses to inf
        raise _Reject(f"number {s[:24]} is not finite")
    return x


def strict_loads(line: str):
    obj = json.loads(line, parse_constant=_no_constants, object_pairs_hook=_no_dup_keys,
                     parse_int=_bounded_int, parse_float=_finite_float)
    if _SURROGATE_ESCAPE.search(line):
        try:
            json.dumps(obj, ensure_ascii=False).encode("utf-8")
        except UnicodeEncodeError as e:
            raise _Reject("lone UTF-16 surrogate in a string") from e
    return obj


def fallback_id(line: str | bytes) -> str:
    raw = line if isinstance(line, bytes) else line.encode("utf-8", "surrogatepass")
    return "malformed-" + hashlib.sha256(raw).hexdigest()[:16]


def record_id(line: str) -> str:
    """Best-effort id for reporting: the record's call_id if any parser can
    recover it, else a content hash (stable under reordering)."""
    try:
        obj = json.loads(line)
        cid = obj.get("call_id") if isinstance(obj, dict) else None
        if isinstance(cid, str) and cid.strip():
            cid.encode("utf-8")  # an id with a lone surrogate cannot be written out
            return cid
    except Exception:  # noqa: BLE001 - reporting an id must never fail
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


def audit_line(line: str | bytes, policy: Policy, model: T4Model | None = None) -> CallResult:
    t0 = time.perf_counter_ns()
    try:
        if isinstance(line, bytes):
            try:
                line = line.decode("utf-8")
            except UnicodeDecodeError as e:
                cid = fallback_id(line)
                f = Finding(cid, "S0", "S0.SCHEMA_INVALID", "call", -1, "critical",
                            f"record is not valid UTF-8 (byte {e.start})")
                res = CallResult(cid, Verdict.ESCALATE, [f], malformed=True)
                res.latency_ns = time.perf_counter_ns() - t0
                return res
        res = _audit_line(line, policy, model)
    except Exception as e:  # noqa: BLE001 - backstop: one bad record must not stop the batch
        cid = record_id(line) if isinstance(line, str) else fallback_id(line)
        f = Finding(cid, "S0", "S0.AUDIT_ERROR", "call", -1, "critical",
                    f"auditor error on this record ({type(e).__name__}); escalated for review")
        res = CallResult(cid, Verdict.ESCALATE, [f], malformed=True)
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
    # Backstop: evidence never re-leaks card / ID numbers, whichever rule quoted the turn.
    findings = [dataclasses.replace(f, message=redact(f.message, policy)) for f in findings]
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
                               f"model p={p:.2f} for prohibited/threatening language: {quote(t.text, policy)}",
                               source="model"))
    return out


def audit_lines(lines: Iterable[str | bytes], policy: Policy, model: T4Model | None = None) -> list[CallResult]:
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
    # Sort each shared key's call ids once (not once per call: that was quadratic).
    shared = {k: sorted(ids) for k, ids in by_key.items() if len(ids) > 1}
    for r in results:
        for k, seq in r._keys:
            if k in shared:
                # == sorted(by_key[k] - {r.call_id})[:3]: r's id occurs at most once
                others = [c for c in shared[k][:4] if c != r.call_id]
                r.findings.append(Finding(r.call_id, "A2", "A2.DUPLICATE_KEY_CROSS_CALL", "action", seq,
                                          "critical", f"idempotency key {k!r} also succeeded in {others[:3]}"))
    for r in results:
        r.findings.sort()
        r.verdict = max((policy.verdict_for(f.severity) for f in r.findings), default=Verdict.PASS)
