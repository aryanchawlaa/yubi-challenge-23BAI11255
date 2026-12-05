"""Transcript rules: interpret agent speech, so they are measured, not guaranteed."""

from __future__ import annotations

import re

from ..findings import Finding
from ..normalize import first_amount, preceded_by, tokens
from ..policy import Policy
from . import CallView, rule


def _cue_sets(words: tuple[str, ...]) -> tuple[set[str], tuple[str, ...]]:
    return {w for w in words if " " not in w}, tuple(w for w in words if " " in w)


def _negated(text: str, m: re.Match, p: Policy) -> bool:
    """Negation before the match (same clause) or inside it ("returns are NOT guaranteed").
    The match's first token is excluded so patterns like "no risk" still fire."""
    neg, neg_multi = _cue_sets(p.lexicons.negations)
    if preceded_by(tokens(text[: m.start()].strip()), neg, neg_multi, p.lexicons.negation_window_tokens):
        return True
    inner = tokens(m.group(0).strip())[1:]
    return any(t in neg for t in inner)


def _conditional(text: str, m: re.Match, p: Policy) -> bool:
    cond, cond_multi = _cue_sets(p.lexicons.conditionals)
    return preceded_by(tokens(text[: m.start()].strip()), cond, cond_multi, p.lexicons.negation_window_tokens)


def _first_live_match(text: str, patterns, p: Policy, *, allow_conditional: bool = True) -> re.Match | None:
    if not p.any_match(patterns, text):  # fast reject: one combined regex scan
        return None
    for rx in patterns:
        for m in rx.finditer(text):
            if _negated(text, m, p):
                continue
            if not allow_conditional and _conditional(text, m, p):
                continue
            return m
    return None


@rule("T2")
def disclosure_before_verification(v: CallView, p: Policy) -> list[Finding]:
    out = []
    for t in v.agent_turns():
        text = v.norm[t.seq]
        if p.lexicons.disclosure_requires_digit and not re.search(r"\d", text):
            continue
        if not any(rx.search(text) for rx in p.rx_disclosure):
            continue
        if not v.verified_before(t.start_ms):
            out.append(Finding(v.call.call_id, "T2", "T2.DISCLOSURE_BEFORE_VERIFICATION", "turn", t.seq,
                               "critical", f"account details spoken at {t.start_ms} ms with no earlier "
                               f"successful verification for this customer: {t.text[:120]!r}"))
    return out


@rule("A3")
def unsupported_payment_claim(v: CallView, p: Policy) -> list[Finding]:
    out = []
    for t in v.agent_turns():
        text = v.norm[t.seq]
        if not _first_live_match(text, p.rx_payment_claim, p, allow_conditional=False):
            continue
        done = [a for a in v.actions if a.type == "process_payment" and a.status == "success"
                and a.ts_ms <= t.start_ms]
        if not done:
            out.append(Finding(v.call.call_id, "A3", "A3.CLAIM_WITHOUT_ACTION", "turn", t.seq, "critical",
                               f"agent claims a completed payment but no successful payment is logged "
                               f"before {t.start_ms} ms: {t.text[:120]!r}"))
            continue
        amt = first_amount(text)
        if amt is not None and not any(_amount_eq(a.params.get("amount"), amt) for a in done):
            logged = [a.params.get("amount") for a in done]
            out.append(Finding(v.call.call_id, "A3", "A3.AMOUNT_MISMATCH", "turn", t.seq, "critical",
                               f"agent states amount {amt:g} but logged successful payments are {logged}"))
    return out


def _amount_eq(logged, spoken: float) -> bool:
    return isinstance(logged, (int, float)) and not isinstance(logged, bool) and abs(logged - spoken) < 0.5


@rule("T4")
def prohibited_language(v: CallView, p: Policy) -> list[Finding]:
    out = []
    for t in v.agent_turns():
        text = v.norm[t.seq]
        for code, pats in (("PROHIBITED_CLAIM", p.rx_prohibited), ("THREAT", p.rx_threats)):
            m = _first_live_match(text, pats, p)
            if m:
                out.append(Finding(v.call.call_id, "T4", f"T4.{code}", "turn", t.seq, "high",
                                   f"matched {m.group(0)!r} in: {t.text[:120]!r}"))
                break
    return out
