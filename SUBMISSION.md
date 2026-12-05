**Submission Header:** Problem 4 – AI Voice Agent Safety & Invariant Verification

**Candidate Name:** Aryan Chawla

**Institution & Roll Identifier:** VIT Bhopal | 23BAI11255

**GitHub Repository Link:** https://github.com/aryanchawlaa/yubi-challenge-23BAI11255

**Target Commit Hash:** TBD

## 1. Problem Definition
Voice agents making ~100k calls/day collect payments and sell investments. Each call's transcript and action log are audited: exact where evidence is structured, measured where interpreted; doubt goes to a human.

## 2. Solution Approach with usecase
- `make audit INPUT=calls.jsonl` returns one verdict per call: PASS, FLAG (review queue) or ESCALATE (human now).
- Each finding cites its rule, severity and the evidence turn or action.
- Compliance edits `policies.yaml`, not code.

**Trade-offs.**
- Rules plus a small add-only model, not an LLM judge: reproducible, explainable, no paid API.
- Uncertain evidence escalates; that reviewer cost is reported as the false-escalation rate.

## 3. User Interface Design wherever applicable
CLI plus static `out/report.html`: verdicts, precision/recall with 95% CIs, latency, misses, evidence.

## 4. System Architecture & Technical Approach
**Formulation.** A call is turns plus actions on one clock (ms since start). Rules are predicates over that state. The verdict is the maximum severity.

**Pipeline.** Strict parse (rejects NaN/Infinity, duplicate keys) → schema validation → pure-function rules → fleet pass (duplicate call ids, cross-call idempotency keys).

**ASR normalisation:** number words to digits; clause-scoped negation.

**Detectors.**
- Structural rules (S1, Q1, A1, A2) read typed fields.
- Transcript rules (A3, T2, T4) have two tiers: strong patterns, and an uncertain tier that escalates. T4 patterns follow RBI Fair Practices Code and SEBI categories.
- T3: agent reads out ≥12 digits (Luhn-valid → critical, otherwise escalates; evidence masked). T6: opt-out with no `mark_dnc` logged.
- T4 adds TF-IDF + logistic regression (pure Python; scikit-learn's 60 MB broke the 3-minute build). It only adds findings; C and threshold come from leave-templates-out CV on training data.

## 5. Invariants, Concurrency & Edge Conditions
**Guaranteed on schema-valid input** (Hypothesis property tests):
- Zero missed double executions (a key succeeding twice, within or across calls).
- Zero missed unverified payments (verification must be strictly earlier, for the same customer).
- Zero missed over-limit payments, individual or cumulative.
- Zero missed off-hours collections calls (customer-local, DST-aware).

**Auditor invariants:** totality; determinism and order independence; valid evidence pointers; clean calls pass; the model never removes findings.

**Edge cases tested:** 19:00 boundary, New York customers, backfilled requests, retries, bool/NaN amounts, wrong-customer verification, same-millisecond events, truncated records.

## 6. Empirical Benchmarks & Performance Metrics
**Environment.** Docker 29.10.1 (8 GB, 12 vCPU), i5-12450H laptop; Python 3.12.15; one process.

**Setup.** Synthetic seeded data. The first held-out set became contaminated, so I froze v2 and wrote a **fresh held-out set** (5,000 calls, 2,886 violation-free). The headline is **v2 as frozen**. v2.1 adds three post-test bug fixes, so it is not fully blind.

| Fresh set, P / R | Old (a144c95) | **v2 frozen** | v2.1 |
|---|---|---|---|
| A3 | – / 0% | **100 / 74.5%** | 100 / 74.5% |
| T2 | – / 0% | **100 / 100%**\* | 100 / 100% |
| T4 | 100 / 30% | **95.1 / 83.9%** | 100 / 83.9% |
| Triage | 100 / 61% | **99.5 / 94.4%** | 100 / 94.4% |
| False escalations | 0% | **0.35%** | 0% |

- \*Synthetic disclosures always contain figures, so this is optimistic.
- Contaminated set: false-escalation rate 3.2%.
- **Independent scenarios** (10 calls by Claude chat, code unseen): 6/10 before T3/T6; 8/10 after (not blind for T3/T6). A3 ("has gone through") and Hinglish T4 still miss.
- Structural rules: 100% on every set.
- Post-test policy change: duplicate payments under new keys ESCALATE (was FLAG); false escalations unchanged.
- ~2,000 calls/s; p50 0.44 ms, p99 1.3 ms.
- No-cache `make run`: ~60 s (154 s including base-image download, slow link).

Method and post-test changes: `docs/RESULTS.md`.

## 7. Trade-Off Analysis & Scalability Limits
- Regex rules trade idiom recall for precision and explainability; the uncertain tier trades reviewer load for recall.

**At 10× (1M calls/day ≈ 12/s):** throughput is fine; the in-memory fleet pass is the bottleneck. Remedy: queue → stateless workers partitioned by customer; idempotency keys in Redis/Postgres with a TTL. Not built: T1 AI disclosure, T5 human handoff.

## 8. AI Assistance Audit Log
**Tools:** Claude chat (problem choice, plan review, scenario calls); Claude Code with Claude Opus 5.5 (code, tests, docs). I reviewed every design change. 19 logged mistakes: `docs/AI_LOG.md`.

**Calibration bug.** The AI trained T4 with balanced class weights (173 positives vs ~27k negatives), inflating probabilities ~150×: precision 15%. Diagnosed from the intercept; fixed with an unweighted fit and CV threshold.

**Contaminated evaluation.** The AI developed against a held-out set it had inspected; recall became a suspicious 100%. Fixed with a commit freeze and a fresh set.
