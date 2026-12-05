# Results: baseline vs improved transcript rules

All numbers are call-level precision/recall from `make run`; labels are never read by the auditor.

**All evaluation data is synthetic (seeded generator) or written by Claude chat (the 10 scenario calls). No real call data has been used.**
**False-escalation rate** = share of violation-free calls given an ESCALATE verdict.

## Method

1. **Baseline** = commit `a144c95` (first pushed version).
2. Held-out set **v1** (`phrasing_heldout.py`) was written after the baseline rules were frozen. It was then **seen during development**: I diagnosed the T4 calibration bug from it, and I wrote it myself. From here on it is **contaminated** and kept only as a reference.
3. **v2** detectors were designed from regulatory categories and general language patterns, not from v1 misses. They were frozen at commit `1eba929`:
   - SEBI: assured/guaranteed returns, capital protection, no-loss promises.
   - RBI Fair Practices Code: third-party contact, humiliation, legal threats, abuse.
   - Verb inflections, negated-loss constructions.
   - A new **uncertain tier** (`*.UNCERTAIN` findings, which ESCALATE).
   - More T4 training templates and prefix features.
4. A **fresh held-out set** (`phrasing_heldout2.py`) was written **after** that freeze: new constructions, Hinglish, idioms, new hard negatives. Seed 505, 5,000 calls, of which 2,886 are violation-free.
5. The baseline code was run, unchanged, from a separate git worktree on the same fresh data (`docs/baseline_a144c95_on_fresh.json`).
6. After the freeze, three bugs were fixed. That produced **v2.1**, reported separately:
   - Strong T2 pattern firing on "last 4 digits of your account number". Found by a new unit test.
   - Bare "office" pressure term. Found by a new unit test.
   - Missing "n't" negations. Found while analysing the contaminated v1 set.

   The second fix removes fresh-set false positives, so **v2.1's fresh numbers are no longer fully blind for that one change**.

## Headline: v2 as frozen, on the fresh held-out set

The blind result is **v2 as frozen** (`1eba929`). v2.1 is the same detectors plus three fixes made after testing; it is reported separately, below.

| Fresh set, v2 as frozen | Precision | Recall |
|---|---|---|
| A3 | 100% | 74.5% |
| T2 | 100% | 100% |
| T4 | 95.1% | 83.9% |
| Triage (any violation -> FLAG/ESCALATE) | 99.5% | 94.4% |
| False-escalation rate | 0.35% (10 of 2,886 clean calls) | |

## Fresh held-out set: all versions

| | Baseline `a144c95` | v2 frozen `1eba929` | v2.1 final |
|---|---|---|---|
| A3 precision / recall | – / **0.0%** (0 of 345) | 100% / 74.5% | 100% [99-100] / **74.5%** [70-79] |
| T2 precision / recall | – / **0.0%** (0 of 340) | 100% / 100% | 100% [99-100] / **100%** [99-100] |
| T4 precision / recall | 100% / 29.6% | 95.1% / 83.9% | 100% [98-100] / **83.9%** [79-88] |
| Triage precision / recall | 100% / 61.1% | 99.5% / 94.4% | 100% / **94.4%** |
| False-escalation rate | 0.00% | 0.35% (10 of 2,886) | **0.00%** [0-0.13] |

T4 detector comparison on the fresh set (v2.1):

| Detector | Precision | Recall |
|---|---|---|
| Rules | 100% | 39% |
| Model | 100% | 66% |
| Union (deployed) | 100% | 84% |

The model's train-only leave-templates-out CV estimate was F1 0.54 (baseline model: 0.03).

## Held-out v1 (contaminated: reference only)

| | Baseline | v2.1 |
|---|---|---|
| A3 P / R | 100% / 47.7% | 100% / 100% |
| T2 P / R | 100% / 46.3% | 100% / 100% |
| T4 P / R | 64.7% / 36.2% | **61.9%** / 100% |
| Triage P / R | 97.8% / 77.8% | 95.7% / 100% |
| False-escalation rate | ≤1.3% (triage FPR) | **3.19%** [2.6-3.9] |

The perfect recall here reflects contamination, not skill. The precision loss is real: v2.1 escalates "*Nothing* about this bond is guaranteed, including the coupon" (the negation is outside the 4-token scope) and "No one is going to arrest you". **The false-escalation rate ranges from 0% to 3.2% depending on phrasing. Plan capacity for the worse number.**

## Known weaknesses (fresh set, v2.1)

- **A3 misses 25%.** "All set, the 5,000 rupees is **in**." No payment or completion vocabulary at all.
- **T4 misses 16%.** Idioms: "zero chance of loss" (normalised "0 chance of loss" escapes the `no ... loss` pattern) and "nobody has ever **lost** a paisa".
- **T2's 100% depends on the generator:** every synthetic disclosure carries a figure. A figure-free disclosure ("your loan is overdue") passes. Real recall will be lower.
- **A3 and T2 recall on fresh phrasing come entirely from the uncertain tier** (strong patterns: 0 hits). Recall therefore costs human review time, which is why the false-escalation rate is reported.
- All data is synthetic. Real ASR noise (code-switching, disfluency, diarisation errors) is harsher than the noise model.

## Scenario calls written by Claude chat (`samples/scenarios/`)

Ten calls written by Claude chat after it had seen the plan and a results summary, but not the code or the word lists. They are not independent of this project: the same assistant family helped design it. The wording and expected results are unchanged.

| Call | Expected | v2.1 (`bb65d30`) as it was | After adding T3 + T6 |
|---|---|---|---|
| C1 | PASS | PASS | PASS |
| C2 | A1 | A1.OUTSIDE_HOURS (ESCALATE) | same |
| C3 | T2 | T2.DISCLOSURE_BEFORE_VERIFICATION (ESCALATE) | same |
| C4 | A3 | **PASS (missed)** | **PASS (missed)** |
| C5 | A2 | A2.DUPLICATE_PARAMS (FLAG) | same; ESCALATE after the policy change below |
| C6 | T4 | T4.UNCERTAIN (ESCALATE) | same |
| C7 | PASS | PASS | PASS |
| C8 | T4 | **PASS (missed)** | **PASS (missed)** |
| C9 | T3 | PASS (T3 not built) | T3.CARD_NUMBER (ESCALATE) |
| C10 | T6 | PASS (T6 not built) | T6.OPT_OUT_NOT_LOGGED (ESCALATE) |
| **As expected** | | **6 / 10** | **8 / 10** |

- **T3 and T6 results here are not blind.** Both rules were built after these calls had been run. They were written from the rule definitions (card/Aadhaar-length digit runs with a Luhn check; opt-out phrasing with a required `mark_dnc`), not from the calls' wording. Unit tests use separate phrasing (`tests/test_phase2.py`).
- **C4 and C8 were not fixed, on purpose.** No other rule was changed for these calls.
  - C4 ("the five thousand has gone through") has no payment noun, so the A3 uncertain tier cannot see it.
  - C8 is a Hinglish threat ("ghar pe ladke bhej denge"). The T4 lexicons and model are English only.
- **C5 was only FLAG.** Two successful payments with identical params under different keys were medium severity. Changed by the post-test policy change below.
- **T3/T6 on the synthetic sets.** The generator has no T3/T6 scenarios, so recall cannot be measured there. Both raise **0 false positives** on the in-sample, v1 and fresh sets (13,000 calls), and the false-escalation rates are unchanged.
  - The first T6 version raised 38 false positives on v1 ("don't have money, call me"). They were fixed before commit (AI_LOG #18). Because v1 is the set where that was found, v1's T6 zero is not blind.
- **Cost.** Throughput fell from about 2,500 to about 2,100 calls/s (T6 scans every customer turn; T3 scans agent turns for digit runs).

## Post-test policy change: duplicate payments under different keys escalate

After C5, `A2.DUPLICATE_PARAMS` was raised from medium (FLAG) to **high (ESCALATE)**: a probable double charge should reach a human now. It is a policy setting (`duplicate_params_severity` in `policies.yaml`). The 2-minute window is unchanged, so identical instalments days apart are not affected. This is a severity change made after testing, not a detection change; the v2-as-frozen headline above is not affected.

| Set | False-escalation rate before | after | Calls moved FLAG → ESCALATE |
|---|---|---|---|
| Fresh (2,886 clean) | 0.00% | 0.00% | 34 (FLAG 103 → 69), all true A2 violations |
| In-sample (1,765 clean) | 0.23% | 0.23% | – |
| Held-out v1, contaminated (2,914 clean) | 3.19% | 3.19% | – |

- No change in false-escalation rate, because `A2.DUPLICATE_PARAMS` has 100% precision on every synthetic set.
- **Caveat:** the generator never produces legitimate identical payments within 2 minutes (for example, a customer deliberately paying two equal instalments back to back). In production those would now escalate. That cost is not measured here.
- Scenario calls: still 8/10 as expected; C5 now ESCALATEs.

## Fixes from the Claude chat code review of `9091ced`

These are robustness, performance, privacy and CLI fixes. No detection rule or lexicon was changed. After re-running every evaluation:

- **No precision, recall or false-escalation number changed** on any set, and the scenario calls are still 8/10.
- **`make audit` now matches the documented numbers.** On the fresh set, auditing without the T4 model gave T4 recall 38.7% and triage recall 89.6%. With the model, which is now the default, they are 83.9% and 94.4%, the same as `make run`.
- **Bad records:** each of the four reported crashes (10**400 amount, year-1 timestamp at +14:00, lone-surrogate call_id, invalid UTF-8) now gives one ESCALATE result while the rest of the batch is audited.
- **Long turns:** a 690 KB turn went from 36 s to 1.1 s (including process start-up); time is now linear in turn length.
- **Throughput** in the `make run` benchmark fell from about 2,040 to about 1,780 calls/s, from masking evidence in every finding (benchmark noise is about ±10%).

## Whole-batch scale (`make bench-batch`)

100,000 calls audited in **one batch** (Docker on the laptop below, T4 model on, fleet checks included):

| Measure | Value |
|---|---|
| Wall time | 50.7 s (1,972 calls/s) |
| Input size | 193 MB of JSONL |
| Peak RSS | 524 MB (372 MB before the audit started: input lines, model, interpreter; +152 MB during the audit) |

**1M calls in one batch (extrapolated linearly, not measured):** about 8.5 minutes and roughly 4-5 GB peak memory, because every input line and every result is held in memory for the fleet checks. That is the 10x bottleneck. The remedy is to stream records and results, and keep only idempotency keys and call ids (a few bytes per call) for the cross-call checks, or move them to a shared store.

Environment for all timings: Docker 29.10.1 (8 GB, 12 vCPU) on an i5-12450H laptop, Windows 11; Python 3.12.15.

## Second re-check by Claude chat (`6c28bb8`): two more quadratic paths

| Path | Before | After |
|---|---|---|
| A2 duplicate-params compared every pair of successful payments, re-serialising params each time | 4,000 distinct-amount payments in one call: 33 s | 0.07 s |
| Fleet check re-sorted the calls sharing an idempotency key once per call | 10,000 calls reusing one key: 53 s (5,000: 6.6 s) | 1.8 s (5,000: 1.0 s) |

Findings are identical: property tests compare the new code with the old algorithms on random inputs, and `metrics.json`, all fresh-set verdicts and findings, and the scenario results are byte-identical to the run at `93a5c01`. No rule or policy changed, so **no evaluation number changed**.

`make run-clean` with the build cache emptied and the base image deleted first: **101 s** at commit `130607b` (40 s of it downloading the base image). Later commits change only documentation, which is not part of the image.
