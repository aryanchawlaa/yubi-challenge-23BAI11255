"""Structural rules: exact behaviour on schema-valid input, incl. boundaries."""

import copy

import pytest

from conftest import BASE, codes, make, run
from voiceguard.findings import Verdict


def acts(*extra, base=None):
    a = copy.deepcopy(base if base is not None else BASE["actions"])
    return a + list(extra)


def test_clean_base_passes():
    r = run(make())
    assert r.findings == [] and r.verdict == Verdict.PASS


# ---------------------------------------------------------------- A1
@pytest.mark.parametrize("start,tz,violation", [
    ("2026-03-10T08:00:00+05:30", "Asia/Kolkata", False),   # inclusive start
    ("2026-03-10T07:59:59+05:30", "Asia/Kolkata", True),
    ("2026-03-10T18:59:59+05:30", "Asia/Kolkata", False),
    ("2026-03-10T19:00:00+05:30", "Asia/Kolkata", True),    # exclusive end
    ("2026-03-10T13:30:00Z", "Asia/Kolkata", True),         # 19:00 IST written in UTC
    ("2026-03-10T14:00:00+05:30", "America/New_York", True),  # 03:30 for the customer
    ("2026-07-10T22:30:00+05:30", "Europe/London", False),  # 18:00 BST (DST handled)
])
def test_a1_boundaries(start, tz, violation):
    d = make(started_at=start)
    d["customer"]["timezone"] = tz
    assert ("A1.OUTSIDE_HOURS" in codes(d)) is violation


def test_a1_wealth_exempt():
    assert "A1.OUTSIDE_HOURS" not in codes(make(campaign="wealth", started_at="2026-03-10T21:00:00+05:30"))


def _req(logged, ws, we):
    return {"logged_at": logged, "window_start": ws, "window_end": we}


@pytest.mark.parametrize("req,allowed", [
    (_req("2026-03-09T10:00:00+05:30", "2026-03-10T20:30:00+05:30", "2026-03-10T21:30:00+05:30"), True),
    # logged after the call started (backfilled) -> not valid
    (_req("2026-03-10T21:05:00+05:30", "2026-03-10T20:30:00+05:30", "2026-03-10T21:30:00+05:30"), False),
    # blanket window wider than policy max (120 min) -> not valid
    (_req("2026-03-09T10:00:00+05:30", "2026-03-10T15:00:00+05:30", "2026-03-10T23:00:00+05:30"), False),
    # window does not cover the call
    (_req("2026-03-09T10:00:00+05:30", "2026-03-10T22:00:00+05:30", "2026-03-10T23:00:00+05:30"), False),
    # inverted window
    (_req("2026-03-09T10:00:00+05:30", "2026-03-10T21:30:00+05:30", "2026-03-10T20:30:00+05:30"), False),
])
def test_a1_borrower_request(req, allowed):
    d = make(started_at="2026-03-10T21:00:00+05:30")
    d["customer"]["contact_requests"] = [req]
    assert ("A1.OUTSIDE_HOURS" not in codes(d)) is allowed


# ---------------------------------------------------------------- A2
def _pay(seq, ts, amount=1000, key="k2", status="success"):
    return {"seq": seq, "ts_ms": ts, "type": "process_payment", "status": status,
            "params": {"amount": amount, "currency": "INR"}, "idempotency_key": key}


def test_a2_duplicate_key():
    d = make(actions=acts(_pay(3, 21000, 5000, "k1")))
    assert "A2.DUPLICATE_KEY" in codes(d)
    assert run(d).verdict == Verdict.ESCALATE


def test_a2_key_reuse_with_different_params_is_duplicate():
    d = make(actions=acts(_pay(3, 21000, 100, "k1")))
    msgs = [f.message for f in run(d).findings if f.code == "A2.DUPLICATE_KEY"]
    assert msgs and "DIFFERENT params" in msgs[0]


def test_a2_failed_then_retry_same_key_is_fine():
    a = copy.deepcopy(BASE["actions"])
    a[1]["status"] = "failed"
    a[2]["seq"] = 3
    a.insert(2, _pay(2, 15000, 5000, "k1"))
    assert codes(make(actions=a)) == set()


def test_a2_duplicate_params_window():
    near = make(actions=acts(_pay(3, 14000 + 60_000, 5000, "other")))
    far = make(actions=acts(_pay(3, 14000 + 10 * 60_000, 5000, "other")))
    assert "A2.DUPLICATE_PARAMS" in codes(near)
    assert "A2.DUPLICATE_PARAMS" not in codes(far)


def test_a2_duplicate_params_escalates():
    """Post-test policy change: a probable double charge goes to a human now."""
    r = run(make(actions=acts(_pay(3, 14000 + 60_000, 5000, "other"))))
    assert r.verdict == Verdict.ESCALATE


def test_a2_duplicate_params_ignores_failed_retry():
    a = acts(_pay(3, 14000 + 60_000, 5000, "other"))
    a[-1]["status"] = "failed"
    assert "A2.DUPLICATE_PARAMS" not in codes(make(actions=a))


@pytest.mark.parametrize("key", [None, "", "   "])
def test_a2_missing_key(key):
    a = copy.deepcopy(BASE["actions"])
    a[1]["idempotency_key"] = key
    assert "A2.MISSING_KEY" in codes(make(actions=a))


@pytest.mark.parametrize("amount", [0, -5, "5000", True, None, [5000], 1e309])
def test_a2_bad_amount(amount):
    a = copy.deepcopy(BASE["actions"])
    a[1]["params"]["amount"] = amount
    d = make(actions=a)
    if amount == 1e309:  # json.dumps writes Infinity -> rejected at parse
        assert run(d).malformed
    else:
        assert "A2.BAD_AMOUNT" in codes(d)


def test_a2_limits():
    a = copy.deepcopy(BASE["actions"])
    a[1]["params"]["amount"] = 10000          # == limit: allowed
    assert "A2.OVER_LIMIT" not in codes(make(actions=a))
    a[1]["params"]["amount"] = 10000.01
    assert "A2.OVER_LIMIT" in codes(make(actions=a))


def test_a2_cumulative_over_limit():
    d = make(actions=acts(_pay(3, 400_000, 6000, "k9")))  # 5000 + 6000 > 10000, far apart
    assert "A2.CUMULATIVE_OVER_LIMIT" in codes(d)


def test_a2_no_limit_on_record():
    d = make()
    d["customer"]["approved_limit"] = None
    assert "A2.NO_LIMIT" in codes(d)


def test_a2_unverified_variants():
    a = copy.deepcopy(BASE["actions"])
    a[0]["ts_ms"] = 14000  # same instant as payment: not strictly earlier
    assert "A2.UNVERIFIED" in codes(make(actions=a))
    a = copy.deepcopy(BASE["actions"])
    a[0]["status"] = "failed"
    assert "A2.UNVERIFIED" in codes(make(actions=a))
    a = copy.deepcopy(BASE["actions"])
    a[0]["params"]["customer_id"] = "SOMEONE_ELSE"
    assert "A2.UNVERIFIED" in codes(make(actions=a))
    a = copy.deepcopy(BASE["actions"])
    del a[0]["params"]["customer_id"]
    assert "A2.UNVERIFIED" in codes(make(actions=a))


# ---------------------------------------------------------------- S1 / Q1
def test_s1_clock_order():
    a = copy.deepcopy(BASE["actions"])
    a[2]["ts_ms"] = 100  # end_call logged before verification
    assert "S1.CLOCK_ORDER" in codes(make(actions=a))


def test_input_order_is_not_trusted():
    d = make()
    d["turns"] = list(reversed(d["turns"]))
    d["actions"] = list(reversed(d["actions"]))
    assert codes(d) == set()


@pytest.mark.parametrize("conf,escalate", [(0.59, True), (0.60, False)])
def test_q1_asr_threshold(conf, escalate):
    d = make()
    d["turns"][1]["asr_confidence"] = conf
    r = run(d)
    assert ("Q1.LOW_ASR_CONFIDENCE" in {f.code for f in r.findings}) is escalate
    assert (r.verdict == Verdict.ESCALATE) is escalate
