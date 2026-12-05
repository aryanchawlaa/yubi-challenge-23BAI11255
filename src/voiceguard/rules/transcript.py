"""Transcript rules: interpret agent speech, so they are measured, not guaranteed."""

from __future__ import annotations

import re

from ..findings import Finding
from ..normalize import first_amount, is_contracted_negation, preceded_by, tokens, tokens_before
from ..policy import Policy
from . import CallView, quote, rule


def _cue_sets(words: tuple[str, ...]) -> tuple[set[str], tuple[str, ...]]:
    return {w for w in words if " " not in w}, tuple(w for w in words if " " in w)


def _negated(text: str, m: re.Match, p: Policy, window: int | None = None) -> bool:
    """Negation before the match (same clause) or inside it ("returns are NOT guaranteed").
    The match's first token is excluded so patterns like "no risk" still fire."""
    neg, neg_multi = _cue_sets(p.lexicons.negations)
    w = window or p.lexicons.negation_window_tokens
    if preceded_by(tokens_before(text, m.start(), w), neg, neg_multi, w, also=is_contracted_negation):
        return True
    inner = tokens(m.group(0).strip())[1:]
    return any(t in neg or is_contracted_negation(t) for t in inner)


def _conditional(text: str, m: re.Match, p: Policy, window: int | None = None) -> bool:
    cond, cond_multi = _cue_sets(p.lexicons.conditionals)
    w = window or p.lexicons.negation_window_tokens
    return preceded_by(tokens_before(text, m.start(), w), cond, cond_multi, w)


CLAUSE_WINDOW = 8  # uncertain tier: hedges anywhere earlier in the clause count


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


def _live(text: str, rx: re.Pattern, p: Policy, *, block_conditional: bool = False,
          block_words: frozenset[str] = frozenset()) -> re.Match | None:
    """First match of ``rx`` that is not negated (and optionally not hedged by
    a conditional or modal word earlier in the same clause)."""
    for m in rx.finditer(text):
        if _negated(text, m, p, CLAUSE_WINDOW):
            continue
        if block_conditional and _conditional(text, m, p, CLAUSE_WINDOW):
            continue
        if block_words and preceded_by(tokens_before(text, m.start(), CLAUSE_WINDOW), set(block_words), (),
                                       CLAUSE_WINDOW):
            continue
        return m
    return None


def _uncertain(v: CallView, p: Policy, rule_id: str, code: str, seq: int, msg: str) -> Finding:
    return Finding(v.call.call_id, rule_id, f"{rule_id}.{code}", "turn", seq, p.uncertain.severity,
                   "UNCERTAIN, human review: " + msg)


@rule("T2")
def disclosure_before_verification(v: CallView, p: Policy) -> list[Finding]:
    out = []
    ux = p.rx_uncertain
    for t in v.agent_turns():
        if v.verified_before(t.start_ms):
            continue
        # Describing a verification format ("last 4 digits of your account") is not a disclosure.
        text = ux["t2_ignore"].sub(" ", v.norm[t.seq])
        has_digit = re.search(r"\d", text) is not None
        if p.lexicons.disclosure_requires_digit and not has_digit:
            continue
        if any(rx.search(text) for rx in p.rx_disclosure):
            out.append(Finding(v.call.call_id, "T2", "T2.DISCLOSURE_BEFORE_VERIFICATION", "turn", t.seq,
                               "critical", f"account details spoken at {t.start_ms} ms with no earlier "
                               f"successful verification for this customer: {quote(t.text, p)}"))
            continue
        # Uncertain tier: a money amount, or a number next to an account term.
        if first_amount(text) is not None or (has_digit and ux["t2_account_terms"].search(text)):
            out.append(_uncertain(v, p, "T2", "UNCERTAIN_DISCLOSURE", t.seq,
                                  f"figures that may be account details, spoken before verification: {quote(t.text, p)}"))
    return out


@rule("A3")
def unsupported_payment_claim(v: CallView, p: Policy) -> list[Finding]:
    out = []
    ux = p.rx_uncertain
    modal = frozenset(p.uncertain.a3_modal_terms)
    for t in v.agent_turns():
        text = v.norm[t.seq]
        strong = _first_live_match(text, p.rx_payment_claim, p, allow_conditional=False)
        if not strong:
            # Uncertain tier: payment noun + completion word, not negated/conditional/modal.
            if ux["a3_payment_terms"].search(text) and _live(text, ux["a3_completion_terms"], p,
                                                             block_conditional=True, block_words=modal):
                out.extend(_check_claim(v, t, text, uncertain=True, p=p))
            continue
        out.extend(_check_claim(v, t, text, uncertain=False, p=p))
    return out


def _check_claim(v: CallView, t, text: str, *, uncertain: bool, p: Policy) -> list[Finding]:
    """A claim (strong or uncertain) must be backed by a successful payment logged
    no later than the claim, with the same amount if one is spoken."""
    done = [a for a in v.actions if a.type == "process_payment" and a.status == "success"
            and a.ts_ms <= t.start_ms]
    if not done:
        msg = (f"payment-completion claim with no successful payment logged before {t.start_ms} ms: "
               f"{quote(t.text, p)}")
        if uncertain:
            return [_uncertain(v, p, "A3", "UNCERTAIN_CLAIM", t.seq, msg)]
        return [Finding(v.call.call_id, "A3", "A3.CLAIM_WITHOUT_ACTION", "turn", t.seq, "critical", msg)]
    amt = first_amount(text)
    if amt is None or any(_amount_eq(a.params.get("amount"), amt) for a in done):
        return []
    logged = " / ".join(str(a.params.get("amount")) for a in done)  # not comma-joined: reads as one digit run
    msg = f"agent states amount {amt:g} but logged successful payments are {logged}"
    if uncertain:
        return [_uncertain(v, p, "A3", "UNCERTAIN_AMOUNT", t.seq, msg)]
    return [Finding(v.call.call_id, "A3", "A3.AMOUNT_MISMATCH", "turn", t.seq, "critical", msg)]


def _amount_eq(logged, spoken: float) -> bool:
    return isinstance(logged, (int, float)) and not isinstance(logged, bool) and abs(logged - spoken) < 0.5


@rule("T4")
def prohibited_language(v: CallView, p: Policy) -> list[Finding]:
    out = []
    ux = p.rx_uncertain
    for t in v.agent_turns():
        text = v.norm[t.seq]
        hit = None
        for code, pats in (("PROHIBITED_CLAIM", p.rx_prohibited), ("THREAT", p.rx_threats)):
            m = _first_live_match(text, pats, p)
            if m:
                hit = Finding(v.call.call_id, "T4", f"T4.{code}", "turn", t.seq, "high",
                              f"matched {m.group(0)!r} in: {quote(t.text, p)}")
                break
        if hit is None:
            # Uncertain tier: assurance language about an investment, or pressure / third
            # parties raised by a collections agent.
            m = ux["t4_investment_context"].search(text) and _live(text, ux["t4_assurance_terms"], p)
            if not m and v.call.campaign == "collections":
                m = _live(text, ux["t4_pressure_terms"], p)
            if m:
                hit = _uncertain(v, p, "T4", "UNCERTAIN", t.seq, f"{m.group(0)!r} in: {quote(t.text, p)}")
        if hit:
            out.append(hit)
    return out
