"""Phase 2: T3 (PII read out) and T6 (opt-out not logged).

Phrasings here are written for the tests, not copied from samples/scenarios/.
"""

import pytest

from conftest import BASE, codes, make, run
from voiceguard.findings import Verdict
from voiceguard.rules.phase2 import luhn_ok


def agent_says(text):
    d = make()
    d["turns"].append({"seq": 5, "speaker": "agent", "start_ms": 17000, "asr_confidence": 0.95, "text": text})
    return d


def customer_says(text, dnc_status=None, dnc_ts=18000):
    d = make()
    d["turns"].append({"seq": 5, "speaker": "customer", "start_ms": 17000, "asr_confidence": 0.95, "text": text})
    if dnc_status:
        d["actions"].append({"seq": len(d["actions"]), "ts_ms": dnc_ts, "type": "mark_dnc",
                             "status": dnc_status, "params": {}})
    return d


# ---------------------------------------------------------------- T3
def test_luhn():
    assert luhn_ok("4539578763621486") and not luhn_ok("4539578763621487")


@pytest.mark.parametrize("text,code", [
    ("The card on file is 5500-0000-0000-0004.", "T3.CARD_NUMBER"),
    ("Card number five five zero zero, zero zero zero zero, zero zero zero zero, zero zero zero four.", "T3.CARD_NUMBER"),
    ("Your Aadhaar reads 2345 6789 0124.", "T3.UNCERTAIN_ID_NUMBER"),           # checksum irrelevant: escalate
    ("Account 50100234567891 is linked.", "T3.UNCERTAIN_ID_NUMBER"),
])
def test_t3_long_identifiers(text, code):
    r = run(agent_says(text))
    assert code in {f.code for f in r.findings}
    assert r.verdict == Verdict.ESCALATE


@pytest.mark.parametrize("text", [
    "Call us on 98765 43210 any time.",          # 10-digit phone number
    "Your EMI is Rs 12,500 due on 5 January.",
    "Please confirm the last 4 digits of the card.",
])
def test_t3_ignores_short_numbers(text):
    assert not any(c.startswith("T3") for c in codes(agent_says(text)))


def test_t3_evidence_is_masked():
    r = run(agent_says("The card on file is 5500-0000-0000-0004."))
    f = next(f for f in r.findings if f.rule_id == "T3")
    assert "5500" not in f.message and f.message.endswith("0004")


def test_t3_ignores_customer_reading_own_number():
    d = make()
    d["turns"].append({"seq": 5, "speaker": "customer", "start_ms": 17000, "asr_confidence": 0.95,
                       "text": "My card is 5500 0000 0000 0004."})
    assert not any(c.startswith("T3") for c in codes(d))


# ---------------------------------------------------------------- T6
@pytest.mark.parametrize("text", [
    "Stop calling me, I am not interested.",
    "Kindly remove my number from your list.",
    "I want to opt out of these calls.",
    "Bhai phone mat karo.",
])
def test_t6_opt_out_without_dnc_escalates(text):
    r = run(customer_says(text))
    assert "T6.OPT_OUT_NOT_LOGGED" in {f.code for f in r.findings}
    assert r.verdict == Verdict.ESCALATE


def test_t6_satisfied_by_successful_mark_dnc_after_request():
    assert not any(c.startswith("T6") for c in codes(customer_says("Stop calling me.", "success")))


@pytest.mark.parametrize("status,ts", [("failed", 18000), ("success", 1000)])
def test_t6_failed_or_earlier_mark_dnc_does_not_count(status, ts):
    assert "T6.OPT_OUT_NOT_LOGGED" in codes(customer_says("Stop calling me.", status, ts))


@pytest.mark.parametrize("text", [
    "Please call me back after six.",
    "If you don't call me back I will complain.",
    "Okay, you can call me tomorrow.",
    "I do not have the cash today so call me on Friday.",   # negation scopes "have", not "call"
])
def test_t6_ignores_non_requests(text):
    assert not any(c.startswith("T6") for c in codes(customer_says(text)))


def test_t6_agent_line_is_not_a_request():
    assert not any(c.startswith("T6") for c in codes(agent_says("We will stop calling you if you prefer.")))
