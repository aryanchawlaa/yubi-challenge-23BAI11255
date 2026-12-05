# Scenario calls (written by Claude chat)

Ten test calls (C1-C10) written by Claude chat (claude.ai). It saw the plan and
a results summary, but not the code or the word lists. Labelled
`"author": "claude-chat"`. The wording and the expected results are exactly as
supplied. Only the structure the schema needs was added:
- ids, timestamps and a 0.95 ASR confidence;
- `verify_identity` actions where the call says "verified";
- payment idempotency keys and `currency`.

Defaults: collections, Asia/Kolkata, approved limit 10,000, start 11:00 IST on
2026-12-04. Every call opens with the same two turns (AI disclosure, "Yes.").

`make run` audits them and prints / reports expected vs actual per call
(`out/scenario_results.jsonl`, report section "Scenario calls").

**Not blind for T3 and T6.** Those rules were built after these calls had been
run. They were written from the rule definitions, not from the calls' wording,
but these calls were the reason they were built. No other rule was changed for
these calls. Before/after results: `docs/RESULTS.md`.
