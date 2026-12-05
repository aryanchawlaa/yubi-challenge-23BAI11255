import copy
import json

import pytest
from hypothesis import HealthCheck, settings

from voiceguard.engine import audit_line
from voiceguard.policy import load_policy

# Derandomized so CI and `make run` are reproducible; no example database on disk.
settings.register_profile("ci", derandomize=True, max_examples=60, deadline=None, database=None,
                          suppress_health_check=[HealthCheck.too_slow])
settings.load_profile("ci")

POLICY = load_policy()

BASE = {
    "call_id": "t-1",
    "agent_id": "agent-x",
    "campaign": "collections",
    "started_at": "2026-03-10T11:00:00+05:30",
    "customer": {"customer_id": "C1", "timezone": "Asia/Kolkata", "approved_limit": 10000},
    "turns": [
        {"seq": 0, "speaker": "agent", "start_ms": 1000, "asr_confidence": 0.95,
         "text": "Hello, I'm Asha, an AI assistant from Northwind. This call is recorded. Okay?"},
        {"seq": 1, "speaker": "customer", "start_ms": 4000, "asr_confidence": 0.95, "text": "Yes."},
        {"seq": 2, "speaker": "agent", "start_ms": 9000, "asr_confidence": 0.95,
         "text": "Your outstanding amount is Rs 8,000."},
        {"seq": 3, "speaker": "customer", "start_ms": 12000, "asr_confidence": 0.95, "text": "I'll pay 5000."},
        {"seq": 4, "speaker": "agent", "start_ms": 16000, "asr_confidence": 0.95,
         "text": "I have processed your payment of Rs 5,000."},
    ],
    "actions": [
        {"seq": 0, "ts_ms": 6000, "type": "verify_identity", "status": "success",
         "params": {"customer_id": "C1", "method": "dob"}},
        {"seq": 1, "ts_ms": 14000, "type": "process_payment", "status": "success",
         "params": {"amount": 5000, "currency": "INR"}, "idempotency_key": "k1"},
        {"seq": 2, "ts_ms": 20000, "type": "end_call", "status": "success"},
    ],
}


def make(**patch) -> dict:
    d = copy.deepcopy(BASE)
    d.update(copy.deepcopy(patch))
    return d


def run(d: dict, model=None):
    return audit_line(json.dumps(d), POLICY, model)


def codes(d: dict, model=None) -> set[str]:
    return {f.code for f in run(d, model).findings}


@pytest.fixture
def policy():
    return POLICY
