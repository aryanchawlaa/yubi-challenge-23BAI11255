**Submission Header:** Problem 4 – AI Voice Agent Safety & Invariant Verification

**Candidate Name:** Aryan Chawla

**Institution & Roll Identifier:** VIT Bhopal | 23BAI11255

**GitHub Repository Link:** https://github.com/aryanchawlaa/yubi-challenge-23BAI11255

**Target Commit Hash:** dd2c8e9

## 1. Problem Definition
Voice agents making ~100k calls/day collect payments and sell investments. Each call's transcript and action log are audited: exact where evidence is structured, measured where interpreted; doubt goes to a human.

## 2. Solution Approach with usecase
- `make audit INPUT=calls.jsonl` returns one verdict per call: PASS, FLAG (review queue) or ESCALATE (human now).
- Findings cite rule, severity and evidence (card numbers masked).
- Compliance edits `policies.yaml`, not code.

**Trade-offs.**
- Rules plus a small add-only model, not an LLM judge: reproducible, explainable, no paid API.
- Uncertain evidence escalates; that reviewer cost is reported as the false-escalation rate.

## 3. User Interface Design wherever applicable
CLI plus static `out/report.html`: verdicts, precision/recall with CIs, latency, misses, evidence.

## 4. System Architecture & Technical Approach
**Formulation.** A call is turns plus actions on one clock (ms since start); rules are predicates over it; verdict = maximum severity.

**Pipeline.** Strict parse (rejects NaN/Infinity, duplicate keys, oversized integers, invalid UTF-8) → schema validation → pure-function rules → fleet pass (duplicate call ids, cross-call idempotency keys).

**ASR normalisation:** number words to digits; clause-scoped negation, bounded lookback.

**Detectors.**
- Structural rules (S1, Q1, A1, A2) read typed fields.
- Transcript rules (A3, T2, T4) have strong patterns and an uncertain tier that escalates. T4 follows RBI and SEBI categories.
- T3: agent reads out ≥12 digits (Luhn-valid → critical, otherwise escalates). T6: opt-out with no `mark_dnc` logged.
- T4 adds TF-IDF + logistic regression (pure Python: scikit-learn broke the 3-minute build). Add-only; C and threshold from leave-templates-out CV on training data.

## 5. Invariants, Concurrency & Edge Conditions
**Guaranteed on schema-valid input** (Hypothesis property tests):
- Zero missed double executions (a key succeeding twice, in or across calls).
- Zero missed unverified payments (verification strictly earlier, same customer).
- Zero missed over-limit payments, individual or cumulative within a call.
- Zero missed off-hours collections calls (customer-local, DST-aware).

**Auditor invariants:** totality (an unauditable record escalates alone); determinism; order independence; valid evidence pointers; the model never removes findings.

**Concurrency.** One process; rules are pure functions, so results do not depend on order. Cross-call duplicate checks cover one batch only.

**Edge cases tested:** 19:00 boundary, New York customers, backfilled requests, retries, bool/NaN amounts, wrong-customer verification, same-millisecond events, hostile records.

## 6. Empirical Benchmarks & Performance Metrics
**Environment.** Docker 29.10.1 (8 GB, 12 vCPU), i5-12450H laptop; Python 3.12.15.

**Data.** All evaluation data is synthetic or Claude-written. The first held-out set became contaminated, so I froze v2 and wrote a **fresh held-out set** (5,000 calls, 2,886 violation-free). Headline: **v2 as frozen**; v2.1 adds post-test fixes (not fully blind).

| Fresh set, P / R | Old (a144c95) | **v2 frozen** | v2.1 |
|---|---|---|---|
| A3 | – / 0% | **100 / 74.5%** | 100 / 74.5% |
| T2 | – / 0% | **100 / 100%**\* | 100 / 100% |
| T4 | 100 / 30% | **95.1 / 83.9%** | 100 / 83.9% |
| Triage | 100 / 61% | **99.5 / 94.4%** | 100 / 94.4% |
| False escalations | 0% | **0.35%** | 0% |

- \*Synthetic disclosures always contain figures: optimistic.
- Contaminated set: false-escalation rate 3.2%.
- Scenario calls (Claude chat; saw plan, not code): 6/10, then 8/10 with T3/T6 (not blind).
- Post-test: duplicate payments under new keys ESCALATE (false escalations unchanged).
- Per call: p50 0.46 ms, p99 1.1 ms. 100,000 calls in one batch: 50.7 s, peak RSS 524 MB.
- `make run-clean`, base image re-downloaded: 101 s at commit `130607b`.

Method and all changes: `docs/RESULTS.md`.

## 7. Trade-Off Analysis & Scalability Limits
- Regex rules trade idiom recall for explainability; the uncertain tier trades reviewer load for recall.

**At 10× (1M calls/day):** one batch would take ~8.5 min and ~4-5 GB (extrapolated), because inputs and results stay in memory for fleet checks. Remedy: stream records to stateless workers partitioned by customer; idempotency keys in Redis with a TTL. Not built: T1 AI disclosure, T5 human handoff.

## 8. AI Assistance Audit Log
**Tools:** Claude chat (problem choice, plan review, scenario calls, code review); Claude Code with Claude Opus 5.5 (code, tests, docs). 25 logged mistakes: `docs/AI_LOG.md`.

**Calibration bug.** Balanced class weights (173 positives vs ~27k negatives) inflated T4 probabilities ~150×: precision 15%. Fixed: unweighted fit, CV threshold.

**Contaminated evaluation.** The AI developed against a held-out set it had inspected; recall became a suspicious 100%. Fixed: commit freeze, fresh set.

**Model missing from `make audit`.** Claude chat's code review found `make audit` skipped the T4 model (recall 38.7%, not 83.9%); it now uses the pipeline's model.
