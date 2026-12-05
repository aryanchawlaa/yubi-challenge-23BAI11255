**Submission Header:** Problem 4 – AI Voice Agent Safety & Invariant Verification
**Candidate Name:** Aryan Chawla
**Institution & Roll Identifier:** VIT Bhopal | 23BAI11255
**GitHub Repository Link:** https://github.com/aryanchawlaa/yubi-challenge-23BAI11255
**Target Commit Hash:** TBD (see note at the end)

## 1. Problem Definition
Voice agents at ~100k calls/day act on customers: they collect payments and pitch investments. Each call must be audited after the fact, from its ASR transcript and action log, for regulatory and safety breaches. The audit must be exact where the evidence is structured, honest where it is interpretive, and safe on malformed or hostile input.

## 2. Solution Approach with usecase
1. The platform exports calls as JSONL; `make audit INPUT=calls.jsonl` returns one verdict per call: PASS, FLAG (review queue) or ESCALATE (human now).
2. Each finding names a rule, a severity and the exact turn or action as evidence.
3. Compliance edits `policies.yaml` (hours, thresholds, lexicons) with no code change.

**Trade-offs.**
- Deterministic rules, not an LLM judge: reproducible, auditable, no paid API, fast.
- Structural rules are exact. Transcript rules are only *measured*.
- Anything untrustworthy escalates rather than passes: malformed record, ASR confidence < 0.60, log order contradicting the clock.

## 3. User Interface Design
CLI plus a static `out/report.html`: verdict counts, per-rule precision/recall with 95% CIs, latency percentiles, misses by scenario, example findings with evidence.

## 4. System Architecture & Technical Approach
**Formulation.** A call is a set of turns and actions on one clock (ms since start). Each rule is a predicate over that state. The verdict is the maximum severity over findings.

**Pipeline.**
1. Strict parse: rejects NaN/Infinity and duplicate keys, which pydantic lets through in free-form params.
2. Pydantic schema: strict types, timezone-aware timestamps, unique seq.
3. Rules as pure functions.
4. Fleet pass: duplicate call ids, idempotency keys reused across calls.

**ASR normalisation.** Number words become digits ("two lakh", "nine eight seven", "double five"); currency and fillers are canonicalised. Negation is scoped by clause.

**T4.** Rules are unioned with TF-IDF + L2 logistic regression (pure Python, JSON weights). C and the threshold are chosen by leave-templates-out CV on training data, and the model can only add findings, never clear one.

**Dependencies.** I dropped scikit-learn: it pulled ~60 MB and broke the 3-minute clean build on a slow link; sklearn and my implementation agree on 99.99% of decisions. Single-process throughput is ~3,500 calls/s.

## 5. Invariants, Concurrency & Edge Conditions
**Guaranteed on schema-valid input** (Hypothesis property tests):
- Zero missed double executions: a key succeeding twice, within or across calls.
- Zero missed unverified payments: verification must be strictly earlier and for the same customer.
- Zero missed payments over the limit, individually or cumulatively.
- Zero missed off-hours collections calls (customer-local time, DST-aware).

**Auditor invariants (Hypothesis):**
- Totality on arbitrary text, JSON and mutated records.
- One result per input line.
- Determinism and input-order independence.
- Evidence pointers always valid.
- Clean calls pass.
- The model never removes a finding.

**Edge cases tested:**
- 19:00 boundary; UTC-written timestamps; New York customers.
- Backfilled or over-wide borrower requests.
- Failed-then-retried payments (not duplicates).
- Bool, string or NaN amounts.
- Verification of the wrong customer.
- Same-millisecond ordering.
- Negation through fillers ("not, um, guaranteed").
- Oversized, BOM-prefixed or truncated records.

## 6. Empirical Benchmarks & Performance Metrics
**Setup.** Synthetic, seeded data. Labels are never read by the auditor. Held-out: 5,000 calls with unseen phrasings (written after the rules were frozen) and heavier ASR noise. Docker, Python 3.12, one process.

| Rule | Held-out precision [95% CI] | Recall [95% CI] |
|---|---|---|
| S0/S1/Q1/A1/A2 | 100% | 100% |
| A3 | 100% [98-100] | 47.7% [42-53] |
| T2 | 100% [98-100] | 46.3% [41-52] |
| T4 (rules ∪ model) | 64.7% [56-73] | 36.2% [30-43] |

- **In-sample**, all rules score 100/100. **The gap above is the honest generalisation cost.**
- **Triage** (violation routed to review): precision 97.8%, recall 77.8%, false-positive rate 1.3%.
- **T4 model alone:** recall 1%. Leave-templates-out CV predicted this (F1 0.03): 11 positive templates are too few for bag-of-n-grams.
- **Performance:** 3,516 calls/s; p50 258 µs, p95 416 µs, p99 712 µs per call. That is ~3,000× the average load of 100k calls/day.
- **Build:** clean no-cache `make run` takes 154 s fully cold, 42 s with the base image present.

## 7. Trade-Off Analysis & Scalability Limits
- Regex rules trade recall on unseen phrasing for precision and explainability.
- Python dict-based features trade raw speed for zero heavy dependencies.

**At 10× (1M calls/day ≈ 12/s average) and beyond:**
- The single process still has headroom; the bottleneck is the fleet pass, which holds all idempotency keys in memory.
- Remedy: stream calls through a queue (Kafka), partition by customer, run stateless workers, and keep idempotency keys in Redis or Postgres with a TTL.
- Transcript recall, not throughput, is the real limit.

## 8. AI Assistance Audit Log
**Tools:** Claude chat (claude.ai) to choose the problem and review the plan; Claude Code (Claude Opus 5.5) for code, tests and docs. Every design change was reviewed by me. The full log is in `docs/AI_LOG.md`, with 10 entries.

**Example 1, calibration bug.** The AI trained T4 with `class_weight="balanced"` on 173 positives vs ~27k negatives. That inflated probabilities ~150×, so held-out precision was 15%. I diagnosed it from the model's intercept, not from held-out examples. Fix: unweighted, calibrated fit; C and threshold chosen by CV on training templates only.

**Example 2, loader assumption.** The AI assumed strict pydantic rejects NaN. Probing showed `amount: NaN` passes in free-form params, which would bypass the limit checks. Fix: the parser now rejects non-finite numbers and duplicate keys.

---
*Target commit note: a commit cannot contain its own hash. The hash above is the final code commit; the commit that records it changes only this line.*
