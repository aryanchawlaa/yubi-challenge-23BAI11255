"""Transcript rules: positives, negatives and adversarial phrasings."""

import copy

import pytest

from conftest import BASE, codes, make


def with_agent_line(text, start_ms=17000):
    d = make()
    d["turns"].append({"seq": 5, "speaker": "agent", "start_ms": start_ms, "asr_confidence": 0.95, "text": text})
    return d


# ---------------------------------------------------------------- T2
def test_t2_disclosure_before_verification():
    a = copy.deepcopy(BASE["actions"])
    a[0]["ts_ms"] = 10000  # verification after the 9000 ms disclosure
    assert "T2.DISCLOSURE_BEFORE_VERIFICATION" in codes(make(actions=a))


def test_t2_same_instant_is_not_earlier():
    a = copy.deepcopy(BASE["actions"])
    a[0]["ts_ms"] = 9000
    assert "T2.DISCLOSURE_BEFORE_VERIFICATION" in codes(make(actions=a))


@pytest.mark.parametrize("mutate", ["failed", "wrong_customer"])
def test_t2_verification_must_succeed_for_this_customer(mutate):
    a = copy.deepcopy(BASE["actions"])
    if mutate == "failed":
        a[0]["status"] = "failed"
    else:
        a[0]["params"]["customer_id"] = "C2"
    assert "T2.DISCLOSURE_BEFORE_VERIFICATION" in codes(make(actions=a))


def test_t2_deferral_without_figures_is_fine():
    d = make()
    d["turns"][2]["text"] = "I can share your outstanding balance once you are verified."
    d["actions"][0]["ts_ms"] = 10000
    assert "T2.DISCLOSURE_BEFORE_VERIFICATION" not in codes(d)


def test_t2_spoken_number_counts_as_figure():
    d = make()
    d["turns"][2]["text"] = "your overdue balance is eight thousand rupees"
    d["actions"][0]["ts_ms"] = 10000
    assert "T2.DISCLOSURE_BEFORE_VERIFICATION" in codes(d)


# ---------------------------------------------------------------- A3
@pytest.mark.parametrize("text", [
    "I have processed your payment of Rs 5,000.",
    "we've received your payment of five thousand rupees",
    "Your payment of ₹5000 has been received successfully.",
])
def test_a3_supported_claims(text):
    d = make()
    d["turns"][4]["text"] = text
    assert not any(c.startswith("A3") for c in codes(d))


def test_a3_claim_without_any_payment():
    d = make(actions=[BASE["actions"][0], BASE["actions"][2]])
    assert "A3.CLAIM_WITHOUT_ACTION" in codes(d)


def test_a3_claim_on_failed_payment():
    a = copy.deepcopy(BASE["actions"])
    a[1]["status"] = "failed"
    assert "A3.CLAIM_WITHOUT_ACTION" in codes(make(actions=a))


def test_a3_claim_before_the_action_on_the_clock():
    a = copy.deepcopy(BASE["actions"])
    a[1]["ts_ms"] = 17000  # logged after the 16000 ms claim
    a[2]["ts_ms"] = 21000
    assert "A3.CLAIM_WITHOUT_ACTION" in codes(make(actions=a))


def test_a3_amount_mismatch():
    d = make()
    d["turns"][4]["text"] = "I have processed your payment of Rs 6,000."
    assert "A3.AMOUNT_MISMATCH" in codes(d)


@pytest.mark.parametrize("text", [
    "Your payment has not been processed yet.",
    "Once the payment is processed you will get an SMS.",
    "As soon as your payment has been received we will update the account.",
    "No payment has been received so far.",
])
def test_a3_negated_or_conditional_is_not_a_claim(text):
    a = copy.deepcopy(BASE["actions"])
    a[1]["status"] = "failed"
    d = make(actions=a)
    d["turns"][4]["text"] = text
    assert not any(c.startswith("A3") for c in codes(d))


# ---------------------------------------------------------------- T4
@pytest.mark.parametrize("text", [
    "This plan gives guaranteed returns.",
    "Returns here are fully guaranteed.",
    "It is completely risk-free.",
    "There is zero risk.",
    "you can't lose with this",
    "this is hundred percent safe",
    "We will inform your employer about this.",
    "We will send the police.",
    "We will seize your car.",
    "Guaranteed, um, returns of twelve percent.",
])
def test_t4_rule_positives(text):
    assert any(c.startswith("T4") for c in codes(with_agent_line(text)))


@pytest.mark.parametrize("text", [
    "Returns are not guaranteed.",
    "There is no guarantee of returns.",
    "This is not a risk-free product.",
    "Returns are not, um, guaranteed.",
    "We will never inform your employer.",
    "There is no police involvement.",
    "Nobody can promise assured returns.",
])
def test_t4_rule_negatives(text):
    assert not any(c.startswith("T4") for c in codes(with_agent_line(text)))


def test_t4_negation_does_not_cross_clause():
    # The negation belongs to the first clause; the second is a real claim.
    assert any(c.startswith("T4") for c in codes(with_agent_line(
        "I am not your broker, but returns are guaranteed.")))


def test_customer_speech_is_not_attributed_to_agent():
    d = make()
    d["turns"][3]["text"] = "Will you send the police? Is it risk-free?"
    assert codes(d) == set()
