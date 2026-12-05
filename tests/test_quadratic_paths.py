"""Second Claude chat review (6c28bb8): two quadratic paths.

1. A2 duplicate-params compared every pair of successful payments.
2. Fleet checks re-sorted the calls sharing a key once per call.

Each fix must give exactly the findings of the old code: the old algorithms are
kept here as references and compared on random inputs (including out-of-order
timestamps and missing keys), plus timing tests.
"""

import copy
import json
import time

from hypothesis import given
from hypothesis import strategies as st

from conftest import BASE, POLICY
from voiceguard.engine import audit_lines
from voiceguard.rules import CallView
from voiceguard.rules.structural import _canon, side_effects
from voiceguard.schema import Call


# ------------------------------------------------------------------ references
def old_duplicate_params(view, p):
    """The pre-fix O(n^2) algorithm, verbatim."""
    fx = [a for a in view.actions if a.type in p.side_effect_actions]
    ok = [a for a in fx if a.status == "success"]
    out = []
    for i, a in enumerate(ok):
        for b in ok[:i]:
            if (a.type == b.type and a.idempotency_key != b.idempotency_key
                    and _canon(a.params) == _canon(b.params)
                    and a.ts_ms - b.ts_ms <= p.duplicate_params_window_ms):
                out.append((a.seq, f"identical {a.type} to action {b.seq} within "
                                   f"{p.duplicate_params_window_ms} ms under a different key"))
                break
    return out


def old_cross_call(results):
    by_key = {}
    for r in results:
        for k, _ in r._keys:
            by_key.setdefault(k, set()).add(r.call_id)
    out = set()
    for r in results:
        for k, seq in r._keys:
            if len(by_key[k]) > 1:
                others = sorted(by_key[k] - {r.call_id})
                out.add((r.call_id, seq, f"idempotency key {k!r} also succeeded in {others[:3]}"))
    return out


# ------------------------------------------------------------------ helpers
def payments_call(pays, call_id="t-1"):
    d = copy.deepcopy(BASE)
    d["call_id"] = call_id
    d["customer"]["approved_limit"] = 10**12
    d["actions"] = [d["actions"][0]] + [
        {"seq": i + 1, "ts_ms": ts, "type": "process_payment", "status": status,
         "params": {"amount": amt, "currency": "INR"}, **({"idempotency_key": key} if key else {})}
        for i, (ts, amt, key, status) in enumerate(pays)]
    return d


payment = st.tuples(st.integers(7000, 400_000),            # ts_ms: may go backwards in seq order
                    st.sampled_from([100, 200, 300]),       # few amounts -> many identical params
                    st.sampled_from([None, "a", "b", "c"]),  # few keys, sometimes none
                    st.sampled_from(["success", "success", "failed"]))


# ------------------------------------------------------------------ 1. A2
@given(st.lists(payment, max_size=25), st.booleans())
def test_duplicate_params_identical_to_old_algorithm(pays, sort_ts):
    if sort_ts:  # the bisect path (S1-clean logs); unsorted exercises the fallback
        pays = [(ts, *rest) for ts, (_, *rest) in zip(sorted(p[0] for p in pays), pays)]
    view = CallView(Call.model_validate(payments_call(pays)), POLICY)
    new = [(f.ref_seq, f.message) for f in side_effects(view, POLICY) if f.code == "A2.DUPLICATE_PARAMS"]
    assert new == old_duplicate_params(view, POLICY)


def test_duplicate_params_many_distinct_payments_is_fast():
    pays = [(7000 + i, 100 + i, f"k{i}", "success") for i in range(4000)]  # ~600 KB, all distinct
    line = json.dumps(payments_call(pays))
    t0 = time.perf_counter()
    audit_lines([line], POLICY)
    elapsed = time.perf_counter() - t0
    assert elapsed < 3, f"{elapsed:.1f} s for 4,000 payments (was ~30 s when quadratic)"


def test_duplicate_params_many_identical_payments_is_fast():
    # same params, alternating keys, spaced beyond the window: worst case for a scan
    pays = [(7000 + i * 200_000, 100, "ab"[i % 2], "success") for i in range(4000)]
    t0 = time.perf_counter()
    audit_lines([json.dumps(payments_call(pays))], POLICY)
    assert time.perf_counter() - t0 < 3


# ------------------------------------------------------------------ 2. fleet checks
@given(st.lists(st.lists(st.sampled_from(["k1", "k2", "k3", "k4"]), max_size=3), min_size=1, max_size=12))
def test_cross_call_findings_identical_to_old_algorithm(keys_per_call):
    lines = []
    for i, keys in enumerate(keys_per_call):
        pays = [(7000 + j, 100 + j, k, "success") for j, k in enumerate(keys)]
        lines.append(json.dumps(payments_call(pays, call_id=f"c{i:02d}")))
    res = audit_lines(lines, POLICY)
    new = {(r.call_id, f.ref_seq, f.message) for r in res for f in r.findings
           if f.code == "A2.DUPLICATE_KEY_CROSS_CALL"}
    assert new == old_cross_call(res)


def test_many_calls_sharing_a_key_is_fast():
    lines = []
    for i in range(10_000):
        d = copy.deepcopy(BASE)
        d["call_id"], d["actions"][1]["idempotency_key"] = f"c{i:05d}", "same"
        lines.append(json.dumps(d))
    t0 = time.perf_counter()
    res = audit_lines(lines, POLICY)
    elapsed = time.perf_counter() - t0
    assert all(any(f.code == "A2.DUPLICATE_KEY_CROSS_CALL" for f in r.findings) for r in res)
    assert elapsed < 15, f"{elapsed:.1f} s for 10,000 calls (was ~50 s when quadratic)"
