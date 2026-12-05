# Handwritten test calls

Calls written by hand, outside the synthetic generator, so they test the
auditor on wording and situations it was not built around. `make run` audits
`calls.jsonl` and, if `labels.jsonl` exists, scores the results (report
section "Handwritten test calls").

The four calls marked `"author": "claude-example"` in `labels.jsonl` are format
examples written by the AI assistant. Calls written by the candidate use
`"author": "aryan"`.

## Format

`calls.jsonl`: one call per line (schema in `src/voiceguard/schema.py`):

```json
{"call_id": "hw-010", "agent_id": "agent-x", "campaign": "collections",
 "started_at": "2026-04-02T10:15:00+05:30",
 "customer": {"customer_id": "C9", "timezone": "Asia/Kolkata", "approved_limit": 20000,
              "contact_requests": []},
 "turns":   [{"seq": 0, "speaker": "agent", "start_ms": 800, "text": "...", "asr_confidence": 0.93}],
 "actions": [{"seq": 0, "ts_ms": 12000, "type": "verify_identity", "status": "success",
              "params": {"customer_id": "C9", "method": "dob"}}]}
```

* `start_ms` / `ts_ms` are milliseconds since `started_at`: one clock for speech and actions.
* `started_at` must include a UTC offset. Naive timestamps are rejected.
* A verification counts only if `params.customer_id` equals the call's customer.
* Payments (`process_payment`) need `params.amount` and an `idempotency_key`.

`labels.jsonl`: the rules you expect to fire, one line per call:

```json
{"call_id": "hw-010", "rules": ["T2"], "scenario": "what you were testing", "author": "aryan"}
```

Rule ids: S0, S1, Q1, A1, A2, A3, T2, T3, T4, T6 (see the README).

Audit only, no scoring: `make audit INPUT=samples/handwritten/calls.jsonl`
