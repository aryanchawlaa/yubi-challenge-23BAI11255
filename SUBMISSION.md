**Submission Header:** Problem 4 – AI Voice Agent Safety & Invariant Verification
**Candidate Name:** Aryan Chawla
**Institution & Roll Identifier:** VIT Bhopal | 23BAI11255
**GitHub Repository Link:** https://github.com/aryanchawlaa/yubi-challenge-23BAI11255
**Target Commit Hash:** TBD

## 1. Problem Definition
Voice agents making ~100k calls/day collect payments and sell investments. Each call is audited from its transcript and action log: exact where evidence is structured, measured where it is interpreted, and any doubt goes to a human.

## 2. Solution Approach with usecase
- `make audit INPUT=calls.jsonl` returns one verdict per call: PASS, FLAG (review queue) or ESCALATE (human now).
- Each finding names its rule, severity and the exact turn or action as evidence.
- Compliance edits `policies.yaml`, not code.

**Trade-offs.**
- Rules plus a small add-only model, not an LLM judge: reproducible, explainable, no paid API.
- Uncertain evidence escalates rather than passes. Recall then costs reviewer time, which I report as the false-escalation rate.

## 3. User Interface Design wherever applicable
CLI plus static `out/report.html`: verdicts, precision/recall with 95% CIs, latency, misses, evidence.

## 4. System Architecture & Technical Approach
**Formulation.** A call is turns plus actions on one clock (ms since start). Rules are predicates over that state. The verdict is the maximum severity.

**Pipeline.**
1. Strict parse: rejects NaN/Infinity and duplicate keys (pydantic strict mode accepts them in free-form params).
2. Schema validation.
3. Pure-function rules.
4. Fleet pass: duplicate call ids, cross-call idempotency keys.

**ASR normalisation:** number words to digits; clause-scoped negation.

**Detectors.**
- Structural rules (S1, Q1, A1, A2) read typed fields.
- Transcript rules (A3, T2, T4) have two tiers: strong patterns, and an uncertain tier that escalates. T4 patterns are organised by RBI Fair Practices Code and SEBI categories.
- T4 adds TF-IDF + logistic regression, pure Python with JSON weights. It can only add findings, and its C and threshold come from leave-templates-out CV on training data.

scikit-learn was dropped: its 60 MB of wheels broke the 3-minute build.

## 5. Invariants, Concurrency & Edge Conditions
**Guaranteed on schema-valid input** (Hypothesis property tests):
- Zero missed double executions (a key succeeding twice, within or across calls).
- Zero missed unverified payments (verification must be strictly earlier, for the same customer).
- Zero missed over-limit payments, individual or cumulative.
- Zero missed off-hours collections calls (customer-local, DST-aware).

**Auditor invariants:** totality on arbitrary input; one result per line; determinism and order independence; valid evidence pointers; clean calls pass; the model never removes a finding.

**Edge cases tested:** 19:00 boundary, New York customers, backfilled borrower requests, retries, bool/NaN amounts, wrong-customer verification, same-millisecond events, truncated records.

## 6. Empirical Benchmarks & Performance Metrics
**Environment.** Docker 29.10.1 (8 GB, 12 vCPU), i5-12450H laptop; Python 3.12.15; one process.

**Setup.** Synthetic seeded data. The first held-out set became contaminated during development, so I froze v2, wrote a **fresh held-out set** (5,000 calls, 2,886 violation-free), and ran the old code on it too.

| Fresh set | Baseline (a144c95) | Final |
|---|---|---|
| A3 precision / recall | – / 0% | 100% / 74.5% [70-79] |
| T2 precision / recall | – / 0% | 100% / 100%* |
| T4 precision / recall | 100% / 30% | 100% / 84% [79-88] |
| Triage recall | 61% | 94% |
| False-escalation rate | 0% | 0% [0-0.13] |

- \*Synthetic disclosures always contain figures, so T2's 100% is optimistic.
- On the contaminated set, the final false-escalation rate is **3.2%**, so plan reviewer capacity for that.
- Structural rules: 100% on every set.
- ~2,500 calls/s; p50 0.35 ms, p99 0.95 ms.
- No-cache `make run`: 50 s (154 s with base-image download on a slow link).

Method and post-freeze fixes: `docs/RESULTS.md`.

## 7. Trade-Off Analysis & Scalability Limits
- Regex rules trade recall on idioms ("zero chance of loss") for precision and explainability.
- The uncertain tier trades reviewer load for recall.

**At 10× (1M calls/day ≈ 12/s):** throughput is fine; the in-memory fleet pass is the bottleneck. Remedy: a queue feeding stateless workers partitioned by customer, with idempotency keys in Redis/Postgres under a TTL. Not built: T1 AI disclosure, T3 PII, T5 human handoff, T6 do-not-call.

## 8. AI Assistance Audit Log
**Tools:** Claude chat (problem choice, plan review); Claude Code with Claude Opus 5.5 (code, tests, docs). I reviewed every design change. The 16 logged mistakes are in `docs/AI_LOG.md`.

**Calibration bug.** The AI trained T4 with balanced class weights (173 positives vs ~27k negatives), inflating probabilities ~150×; held-out precision was 15%. Diagnosed from the intercept; fixed with an unweighted fit and CV-chosen threshold.

**Contaminated evaluation.** The AI developed against a held-out set it had inspected; recall became a suspicious 100%. Fixed with a commit freeze, a fresh set and re-running the old code.
