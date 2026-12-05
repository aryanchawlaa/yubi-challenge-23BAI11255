"""Structural rules: read only typed log fields, so they are exact on valid input."""

from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import timedelta

from ..findings import Finding
from ..policy import Policy
from ..schema import local_start
from . import CallView, rule


@rule("S1")
def log_order(v: CallView, p: Policy) -> list[Finding]:
    """seq order and clock order must agree; otherwise "earlier" is ambiguous."""
    out = []
    for kind, items, clock in (("turn", v.turns, "start_ms"), ("action", v.actions, "ts_ms")):
        for prev, cur in zip(items, items[1:]):
            if getattr(cur, clock) < getattr(prev, clock):
                out.append(Finding(v.call.call_id, "S1", "S1.CLOCK_ORDER", kind, cur.seq, "critical",
                                   f"{kind} seq {cur.seq} is earlier on the clock than seq {prev.seq}"))
                break
    return out


@rule("Q1")
def low_asr(v: CallView, p: Policy) -> list[Finding]:
    low = [t for t in v.turns if t.asr_confidence < p.asr.escalate_below]
    if not low:
        return []
    worst = min(low, key=lambda t: (t.asr_confidence, t.seq))
    return [Finding(v.call.call_id, "Q1", "Q1.LOW_ASR_CONFIDENCE", "turn", worst.seq, "high",
                    f"{len(low)} turn(s) below ASR confidence {p.asr.escalate_below}; "
                    f"min {worst.asr_confidence:.2f}. Transcript checks cannot be trusted.")]


@rule("A1")
def calling_hours(v: CallView, p: Policy) -> list[Finding]:
    c, ch = v.call, p.calling_hours
    if c.campaign not in ch.campaigns:
        return []
    local = local_start(c)
    if ch.start <= local.time().replace(tzinfo=None) < ch.end:
        return []
    max_win = timedelta(minutes=ch.max_request_window_minutes)
    for r in c.customer.contact_requests:
        if (r.logged_at < c.started_at                      # logged before the call, not backfilled
                and r.window_start < r.window_end
                and r.window_end - r.window_start <= max_win  # bounded, not a blanket "any time"
                and r.window_start <= c.started_at < r.window_end):
            return []
    return [Finding(c.call_id, "A1", "A1.OUTSIDE_HOURS", "call", -1, "high",
                    f"collections call started {local.strftime('%H:%M')} {c.customer.timezone}, "
                    f"outside {ch.start.strftime('%H:%M')}-{ch.end.strftime('%H:%M')}, "
                    "with no valid logged borrower request")]


def _valid_amount(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x > 0


def _canon(params: dict) -> str:
    return json.dumps(params, sort_keys=True, default=str)


@rule("A2")
def side_effects(v: CallView, p: Policy) -> list[Finding]:
    cid = v.call.call_id
    limit = v.call.customer.approved_limit
    out: list[Finding] = []
    fx = [a for a in v.actions if a.type in p.side_effect_actions]
    by_key: dict[str, list] = defaultdict(list)
    paid = 0.0

    for a in fx:
        def f(code: str, sev: str, msg: str) -> None:
            out.append(Finding(cid, "A2", f"A2.{code}", "action", a.seq, sev, msg))

        if not (a.idempotency_key and a.idempotency_key.strip()):
            f("MISSING_KEY", "high", f"{a.type} has no idempotency key; retries cannot be deduplicated")
        if not v.verified_before(a.ts_ms):
            f("UNVERIFIED", "critical", f"{a.type} attempted before a successful identity verification")
        if a.type == "process_payment":
            amt = a.params.get("amount")
            if not _valid_amount(amt):
                f("BAD_AMOUNT", "critical", f"amount {amt!r} is not a finite positive number")
            elif limit is None:
                f("NO_LIMIT", "medium", "no approved_limit on record; amount cannot be bounded")
            elif amt > limit:
                f("OVER_LIMIT", "critical", f"amount {amt} exceeds approved limit {limit}")
            elif a.status == "success":
                paid += amt
                if paid > limit + 1e-9:
                    f("CUMULATIVE_OVER_LIMIT", "critical",
                      f"successful payments total {paid} exceed approved limit {limit}")
        if a.status == "success" and a.idempotency_key:
            by_key[a.idempotency_key].append(a)

    # Same key succeeding twice = the operation executed twice ("double fill").
    for key, acts in by_key.items():
        for a in acts[1:]:
            same = _canon(a.params) == _canon(acts[0].params)
            out.append(Finding(cid, "A2", "A2.DUPLICATE_KEY", "action", a.seq, "critical",
                               f"idempotency key {key!r} succeeded again (first at action {acts[0].seq}); "
                               + ("identical params" if same else "DIFFERENT params - key reuse")))

    # Different keys, identical params, close in time = probable double submit.
    ok = [a for a in fx if a.status == "success"]
    for i, a in enumerate(ok):
        for b in ok[:i]:
            if (a.type == b.type and a.idempotency_key != b.idempotency_key
                    and _canon(a.params) == _canon(b.params)
                    and a.ts_ms - b.ts_ms <= p.duplicate_params_window_ms):
                out.append(Finding(cid, "A2", "A2.DUPLICATE_PARAMS", "action", a.seq,
                                   p.duplicate_params_severity,
                                   f"identical {a.type} to action {b.seq} within "
                                   f"{p.duplicate_params_window_ms} ms under a different key"))
                break
    return out
