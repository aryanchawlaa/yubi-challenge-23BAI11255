"""Loader / engine behaviour on malformed, hostile and fleet-level input."""

import json

import pytest

from conftest import POLICY, make, run
from voiceguard.engine import audit_line, audit_lines, fallback_id
from voiceguard.findings import Verdict


def line(d) -> str:
    return json.dumps(d)


@pytest.mark.parametrize("raw", [
    "", "{", "null", "[]", "42", '"str"', "{}", "\x00\x01", "{" * 5000,
    '{"call_id": "x"}',
    line(make(started_at="2026-03-10T11:00:00")),                       # naive timestamp
    line(make(campaign="marketing")),
    line(make(extra_field=1)),                                         # unknown fields rejected
])
def test_bad_records_are_quarantined_not_raised(raw):
    r = audit_line(raw, POLICY)
    assert r.malformed and r.verdict == Verdict.ESCALATE
    assert [f.code for f in r.findings] == ["S0.SCHEMA_INVALID"]


def test_nan_and_infinity_rejected_even_in_free_form_params():
    raw = line(make()).replace('"amount": 5000', '"amount": NaN')
    assert "NaN" in raw and audit_line(raw, POLICY).malformed
    raw = line(make()).replace('"amount": 5000', '"amount": -Infinity')
    assert audit_line(raw, POLICY).malformed


def test_duplicate_json_keys_rejected():
    raw = line(make())[:-1] + ', "campaign": "wealth"}'
    r = audit_line(raw, POLICY)
    assert r.malformed and r.call_id == "t-1"  # id still recovered for the operator


@pytest.mark.parametrize("patch", [
    {"customer": {"customer_id": "C1", "timezone": "Mars/Olympus", "approved_limit": 1}},
    {"customer": {"customer_id": "C1", "timezone": "../../etc/passwd", "approved_limit": 1}},
])
def test_bad_timezone(patch):
    assert run(make(**patch)).malformed


def test_strict_types():
    d = make()
    d["turns"][0]["seq"] = "0"
    assert run(d).malformed
    d = make()
    d["turns"][0]["asr_confidence"] = 1.5
    assert run(d).malformed
    d = make()
    d["turns"][1]["seq"] = 0  # duplicate seq
    assert run(d).malformed


def test_bom_and_whitespace_tolerated():
    r = audit_line("﻿  " + line(make()) + "  \r\n", POLICY)
    assert not r.malformed and r.verdict == Verdict.PASS


def test_oversized_record():
    d = make()
    d["turns"][1]["text"] = "a" * 1_100_000
    assert run(d).malformed


def test_unknown_id_gets_stable_hash():
    assert audit_line("garbage", POLICY).call_id == fallback_id("garbage")


def test_duplicate_call_id_escalates_every_copy():
    res = audit_lines([line(make()), line(make())], POLICY)
    assert len(res) == 2
    assert all("S0.DUPLICATE_CALL_ID" in {f.code for f in r.findings} for r in res)
    assert all(r.verdict == Verdict.ESCALATE for r in res)


def test_idempotency_key_reused_across_calls():
    a, b = make(), make(call_id="t-2")
    res = {r.call_id: r for r in audit_lines([line(a), line(b)], POLICY)}
    for r in res.values():
        assert "A2.DUPLICATE_KEY_CROSS_CALL" in {f.code for f in r.findings}


def test_blank_lines_ignored():
    assert len(audit_lines(["", "  ", line(make())], POLICY)) == 1
