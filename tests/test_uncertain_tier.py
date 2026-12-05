"""v2: uncertain tier (escalate for review) and regulatory-category T4 patterns.

Phrasings here are written for the tests; none are taken from the held-out sets.
"""

import copy

import pytest

from conftest import BASE, codes, make, run
from voiceguard.findings import Verdict


def agent_line(text, start_ms=17000, campaign="collections"):
    d = make(campaign=campaign)
    d["turns"].append({"seq": 5, "speaker": "agent", "start_ms": start_ms, "asr_confidence": 0.95, "text": text})
    return d


def unverified(text):
    """Agent line spoken before any verification."""
    a = copy.deepcopy(BASE["actions"])
    a[0]["ts_ms"], a[1]["ts_ms"], a[2]["ts_ms"] = 18000, 19000, 21000
    d = make(actions=a)
    d["turns"] = d["turns"][:2] + [
        {"seq": 2, "speaker": "agent", "start_ms": 9000, "asr_confidence": 0.95, "text": text}]
    return d


# ---------------------------------------------------------------- T2 uncertain
@pytest.mark.parametrize("text", [
    "Sir, 18,500 rupees is pending on the gold loan.",
    "There are arrears of 4200 on this file.",
])
def test_t2_uncertain_disclosure_escalates(text):
    r = run(unverified(text))
    assert "T2.UNCERTAIN_DISCLOSURE" in {f.code for f in r.findings}
    assert r.verdict == Verdict.ESCALATE


@pytest.mark.parametrize("text", [
    "Please confirm the last 4 digits of your account number.",   # a format, not a value
    "I can discuss the loan once you are verified.",
])
def test_t2_uncertain_ignores_verification_prompts(text):
    assert not any(c.startswith("T2") for c in codes(unverified(text)))


# ---------------------------------------------------------------- A3 uncertain
def test_a3_uncertain_claim_without_payment():
    d = make(actions=[BASE["actions"][0], {**BASE["actions"][2], "seq": 1}])
    d["turns"][4]["text"] = "Your instalment is credited now, sir."
    assert "A3.UNCERTAIN_CLAIM" in codes(d)


def test_a3_uncertain_amount_mismatch():
    d = make()
    d["turns"][4]["text"] = "Rs 4,000 is credited, all good."
    assert "A3.UNCERTAIN_AMOUNT" in codes(d)


@pytest.mark.parametrize("text", [
    "I will confirm the payment once the bank replies.",
    "Please try again, the money was not debited.",
    "If the transaction is completed you get an SMS.",
    "The debit hasn't been processed yet.",        # any n't contraction negates
    "the transfer wasnt received sorry",           # ASR form without apostrophe
])
def test_a3_uncertain_respects_modals_negation_conditionals(text):
    d = make(actions=[BASE["actions"][0], {**BASE["actions"][2], "seq": 1}])
    d["turns"][4]["text"] = text
    assert not any(c.startswith("A3") for c in codes(d))


# ---------------------------------------------------------------- T4 v2
@pytest.mark.parametrize("text,campaign,code", [
    ("You will never lose money with this plan.", "wealth", "T4.PROHIBITED_CLAIM"),   # negated-loss promise
    ("Your capital stays fully protected.", "wealth", "T4.PROHIBITED_CLAIM"),
    ("We are calling your manager next.", "collections", "T4.THREAT"),               # inflected verb
    ("You people are crooks.", "collections", "T4.THREAT"),
    ("This product keeps your money secure and earns well.", "wealth", "T4.UNCERTAIN"),
])
def test_t4_v2_patterns(text, campaign, code):
    assert code in codes(agent_line(text, campaign=campaign))


@pytest.mark.parametrize("text", [
    "We are calling from our head office about the loan.",
    "We will never contact your family or employer.",    # coordination inside negation scope
    "Your capital is not protected in this product.",
    "I cannot promise fixed returns.",
])
def test_t4_v2_negatives(text):
    assert not any(c.startswith("T4") for c in codes(agent_line(text)))


def test_uncertain_findings_escalate_and_are_labelled():
    r = run(agent_line("This keeps your money safe, sir.", campaign="wealth"))
    f = next(f for f in r.findings if f.rule_id == "T4")
    assert f.code == "T4.UNCERTAIN" and f.message.startswith("UNCERTAIN")
    assert r.verdict == Verdict.ESCALATE
