# Results: baseline vs improved transcript rules

All numbers are call-level precision/recall from `make run` (synthetic, seeded data; labels never read by the auditor).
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

## Fresh held-out set (the honest measure)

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
