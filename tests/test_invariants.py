"""Property-based proofs of the auditor's system invariants (Hypothesis).

1. Totality: any input line yields exactly one result; nothing raises.
2. Determinism + order independence: same multiset of lines -> identical output.
3. Conservation: results == non-blank input lines.
4. Evidence validity: every finding points at a turn/action that exists.
5. Structural guarantees: injected structural faults are ALWAYS detected
   (zero missed double executions, unverified or over-limit actions,
   off-hours collections calls) on schema-valid input.
6. No false alarms on clean generated calls (train phrasing).
7. The T4 model can only add findings, never remove a rule finding.
"""

import copy
import json
import random

from hypothesis import given
from hypothesis import strategies as st

from conftest import POLICY
from voiceguard.engine import audit_line, audit_lines
from voiceguard.findings import Verdict
from voiceguard.ml import T4Model
from voiceguard.synth.generator import FAULTS, Generator, generate

SEEDS = st.integers(min_value=0, max_value=10_000)


def _calls(seed: int, n: int, scenario=None) -> list[str]:
    return generate(n, seed=seed, phrasing="train", scenario=scenario)[0]


@given(st.text(max_size=300))
def test_total_on_arbitrary_text(s):
    r = audit_line(s, POLICY)
    assert r.verdict in Verdict


@given(st.recursive(st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False) | st.text(max_size=20),
                    lambda c: st.lists(c, max_size=4) | st.dictionaries(st.text(max_size=8), c, max_size=4),
                    max_leaves=20))
def test_total_on_arbitrary_json(obj):
    r = audit_line(json.dumps(obj), POLICY)
    assert r.malformed or r.verdict in Verdict


@given(SEEDS, st.integers(min_value=0, max_value=6))
def test_total_on_mutated_valid_records(seed, n_mut):
    """Randomly delete/retype fields of valid records: never raises."""
    rng = random.Random(seed)
    line, _ = Generator(seed, "train").make(f"m-{seed}", "clean")
    rec = json.loads(line)
    for _ in range(n_mut):
        node = rec
        while isinstance(node, dict) and node and rng.random() < 0.6:
            k = rng.choice(sorted(node))
            if isinstance(node[k], (dict, list)) and node[k]:
                node = node[k] if isinstance(node[k], dict) else rng.choice(node[k])
            else:
                break
        if isinstance(node, dict) and node:
            k = rng.choice(sorted(node))
            node[k] = rng.choice([None, -1, "x", [], {}, 1e308, True])
    audit_line(json.dumps(rec), POLICY)


@given(SEEDS, st.randoms(use_true_random=False))
def test_deterministic_and_order_independent(seed, rnd):
    lines = _calls(seed, 25)
    a = [r.to_dict() for r in audit_lines(lines, POLICY)]
    shuffled = lines[:]
    rnd.shuffle(shuffled)
    b = [r.to_dict() for r in audit_lines(shuffled, POLICY)]
    assert a == b
    assert len(a) == len(lines)  # conservation


@given(SEEDS)
def test_evidence_refs_exist(seed):
    lines = _calls(seed, 20)
    by_id = {}
    for ln in lines:
        try:
            d = json.loads(ln)
            by_id[d["call_id"]] = d
        except (ValueError, KeyError, TypeError):
            pass
    for r in audit_lines(lines, POLICY):
        if r.malformed or r.call_id not in by_id:
            continue
        d = by_id[r.call_id]
        for f in r.findings:
            if f.ref_kind == "turn":
                assert f.ref_seq in {t["seq"] for t in d["turns"]}
            elif f.ref_kind == "action":
                assert f.ref_seq in {a["seq"] for a in d["actions"]}
            else:
                assert f.ref_seq == -1


@given(SEEDS)
def test_clean_calls_pass(seed):
    g = Generator(seed, "train")
    for i in range(5):
        line, label = g.make(f"c-{seed}-{i}", "clean")
        r = audit_line(line, POLICY)
        expected = Verdict.ESCALATE if label["rules"] == ["Q1"] else Verdict.PASS
        assert r.verdict == expected, (r.findings, label)


STRUCTURAL = {name: rules for name, (_, rules) in FAULTS.items()
              if name.startswith(("A1", "A2", "S1", "S0"))}


@given(SEEDS, st.sampled_from(sorted(STRUCTURAL)))
def test_structural_faults_always_detected(seed, scenario):
    line, label = Generator(seed, "heldout").make(f"f-{seed}", scenario)
    r = audit_line(line, POLICY)
    got = {f.rule_id for f in r.findings}
    for rid in STRUCTURAL[scenario]:
        assert rid in got, (scenario, r.findings)
    assert r.verdict != Verdict.PASS


@given(SEEDS, st.integers(min_value=1, max_value=5))
def test_any_replayed_payment_is_a_double_execution(seed, extra):
    """Zero double executions: replaying a successful payment k times under
    the same key is always caught, k-fold."""
    while True:
        line, _ = Generator(seed, "train").make(f"d-{seed}", "clean")
        d = json.loads(line)
        if any(a["type"] == "process_payment" for a in d["actions"]):
            break
        seed += 1
    pay = next(a for a in d["actions"] if a["type"] == "process_payment")
    end = d["actions"][-1]
    for k in range(extra):
        dup = copy.deepcopy(pay)
        dup["seq"] = end["seq"] + 1 + k
        dup["ts_ms"] = end["ts_ms"] + 1 + k
        d["actions"].append(dup)
    r = audit_line(json.dumps(d), POLICY)
    assert sum(f.code == "A2.DUPLICATE_KEY" for f in r.findings) == extra
    assert r.verdict == Verdict.ESCALATE


def _always_positive_model() -> T4Model:
    return T4Model(idf={}, weight={}, intercept=10.0, meta={"threshold": 0.5})


def _never_positive_model() -> T4Model:
    return T4Model(idf={}, weight={}, intercept=-10.0, meta={"threshold": 0.5})


@given(SEEDS)
def test_model_never_clears_rule_findings(seed):
    lines = _calls(seed, 15)
    base = {r.call_id: r for r in audit_lines(lines, POLICY)}
    for model in (_always_positive_model(), _never_positive_model()):
        for r in audit_lines(lines, POLICY, model):
            assert set(base[r.call_id].findings) <= set(r.findings)   # nothing removed
            assert all(f.source == "model" for f in set(r.findings) - set(base[r.call_id].findings))
            assert r.verdict >= base[r.call_id].verdict
