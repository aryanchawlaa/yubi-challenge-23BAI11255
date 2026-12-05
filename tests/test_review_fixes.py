"""Regression tests for the Claude chat code review of 9091ced (items 1-4)."""

import json
import time

import pytest

from conftest import BASE, POLICY, make, run
from voiceguard import cli, engine, pipeline
from voiceguard.engine import audit_lines
from voiceguard.findings import Verdict


# ------------------------------------------------- 1. `audit` uses the pipeline's model
class StubModel:
    """Flags every agent turn; stands in for the trained T4 model."""
    meta = {"C": 1, "threshold": 0.5, "cv_leave_templates_out_best": {}}

    def predict(self, text):
        return 0.99

    def flag_threshold(self, override=None):
        return 0.5

    def save(self, path):
        open(path, "w").write("{}")


def _cli_codes(tmp_path, *extra):
    src, dst = tmp_path / "in.jsonl", tmp_path / "out.jsonl"
    src.write_text(json.dumps(BASE) + "\n", encoding="utf-8")
    assert cli.main(["audit", "--input", str(src), "--out", str(dst), *extra]) == 0
    return {f["code"] for line in dst.read_text(encoding="utf-8").splitlines() for f in json.loads(line)["findings"]}


def test_audit_uses_default_model_unless_disabled(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(pipeline, "default_model", lambda *a, **k: calls.append(1) or StubModel())
    assert "T4.MODEL" in _cli_codes(tmp_path)          # default: model on
    assert calls == [1]
    assert "T4.MODEL" not in _cli_codes(tmp_path, "--no-model")
    assert calls == [1]


def test_pipeline_and_audit_share_one_model_builder(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(pipeline, "default_model", lambda *a, **k: calls.append(1) or StubModel())
    pipeline.run_pipeline(tmp_path / "out", n_train=60, n_insample=60, n_heldout=60, n_fresh=60, n_bench=60)
    assert calls == [1]


# ------------------------------------------------- 2. one bad record never stops the batch
def _bad_records():
    big = make(call_id="big"); big["actions"][1]["params"]["amount"] = 10**400
    inf = json.dumps(make(call_id="inf")).replace('"amount": 5000', '"amount": 1e400')
    year1 = make(call_id="year1", started_at="0001-01-01T00:00:00+14:00")
    late = make(call_id="late", started_at="9999-12-31T23:59:59-12:00")
    surrogate_id = json.dumps(make(call_id="\ud800"))
    surrogate_text = make(call_id="stext"); surrogate_text["turns"][2]["text"] = "hi \ud800"
    return {"big": json.dumps(big), "inf": inf, "year1": json.dumps(year1), "late": json.dumps(late),
            "surrogate_id": surrogate_id, "surrogate_text": json.dumps(surrogate_text),
            "bad_utf8": b'{"call_id": "\xff\xfe"}'}


@pytest.mark.parametrize("name", list(_bad_records()))
def test_bad_record_escalates_alone(name):
    good = json.dumps(make(call_id="good"))
    res = audit_lines([good, _bad_records()[name]], POLICY)
    assert len(res) == 2
    by = {r.call_id: r for r in res}
    assert by["good"].verdict == Verdict.PASS
    bad = next(r for r in res if r.call_id != "good")
    assert bad.verdict == Verdict.ESCALATE and bad.malformed
    json.dumps(bad.to_dict(), ensure_ascii=False).encode("utf-8")  # writable as UTF-8


def test_valid_surrogate_pair_still_accepted():
    d = make(); d["turns"][1]["text"] = "Yes \U0001F600"
    assert run(d).verdict == Verdict.PASS


def test_unexpected_exception_escalates_only_that_record(monkeypatch):
    real = engine.run_rules

    def flaky(view, policy):
        if view.call.call_id == "boom":
            raise KeyError("simulated rule bug")
        return real(view, policy)

    monkeypatch.setattr(engine, "run_rules", flaky)
    res = {r.call_id: r for r in audit_lines([json.dumps(make(call_id="ok")), json.dumps(make(call_id="boom"))], POLICY)}
    assert res["ok"].verdict == Verdict.PASS
    assert res["boom"].verdict == Verdict.ESCALATE
    assert [f.code for f in res["boom"].findings] == ["S0.AUDIT_ERROR"]


def test_cli_survives_bad_utf8_and_surrogates(tmp_path):
    src, dst = tmp_path / "in.jsonl", tmp_path / "out.jsonl"
    recs = _bad_records()
    src.write_bytes(json.dumps(make(call_id="good")).encode() + b"\n" + recs["bad_utf8"] + b"\n"
                    + recs["surrogate_id"].encode() + b"\n")
    assert cli.main(["audit", "--no-model", "--input", str(src), "--out", str(dst)]) == 0
    out = [json.loads(x) for x in dst.read_text(encoding="utf-8").splitlines()]
    assert sorted(r["verdict"] for r in out) == ["ESCALATE", "ESCALATE", "PASS"]


# ------------------------------------------------- 3. long turns are linear, not quadratic
def test_long_turn_is_linear_time():
    # Many negation / conditional / payment cues: each match used to re-tokenise the whole prefix.
    unit = "not guaranteed returns, your family will know, payment received if you pay. "
    d = make()
    d["turns"][2]["text"] = unit * (900_000 // len(unit))  # ~900 KB, under the 1 MB record cap
    t0 = time.perf_counter()
    r = run(d)
    elapsed = time.perf_counter() - t0
    assert not r.malformed
    assert elapsed < 10, f"{elapsed:.1f} s for a 900 KB turn (was ~60 s when quadratic)"


# ------------------------------------------------- 4. evidence never shows card numbers
@pytest.mark.parametrize("card", ["4111 1111 1111 1111", "4111-1111-1111-1111",
                                  "four one one one, one one one one, one one one one, one one one one"])
def test_evidence_masks_long_digit_runs(card):
    a = [dict(x) for x in BASE["actions"]]
    a[0] = {**a[0], "ts_ms": 30000}  # verification comes too late: T2 fires
    d = make(actions=a, campaign="wealth")
    d["turns"][2]["text"] = f"Your loan account {card} has Rs 8,000 due and returns are guaranteed."
    r = run(d, StubModel())
    msgs = [f.message for f in r.findings]
    assert {"T2", "T4", "T3"} <= {f.rule_id for f in r.findings}
    for m in msgs:
        assert "4111" not in m and "one one one one" not in m, m
    assert any("1111" in m and "*" in m for m in msgs if "loan account" in m)


def test_redaction_keeps_amount_lists_readable():
    a = [dict(x) for x in BASE["actions"]]
    a.append({"seq": 3, "ts_ms": 15000, "type": "process_payment", "status": "success",
              "params": {"amount": 3000, "currency": "INR"}, "idempotency_key": "k2"})
    d = make(actions=a)
    d["turns"][4]["text"] = "I have processed your payment of Rs 7,000."
    msg = next(f.message for f in run(d).findings if f.code == "A3.AMOUNT_MISMATCH")
    assert "5000 / 3000" in msg
