# AI Assistance Log

Running log of AI tools used and every real mistake found in AI output.
SUBMISSION.md section 8 summarises this file.

## Tools used

| Tool | Used for |
|---|---|
| Claude chat (claude.ai) | Choosing Problem 4 among the five; reviewing the initial plan |
| Claude Code (VS Code extension, model Claude Opus 5.5) | Reading the brief, plan drafting, writing code, tests and docs, running tests |

All design decisions were reviewed by me (Aryan Chawla); changes I requested to
the AI's plan are recorded below as mistakes caught in review.

## Mistakes found

| # | Where | What the AI got wrong | How it was caught | Fix |
|---|---|---|---|---|
| 1 | Plan, A1 | Applied calling-hour limits to every campaign and in the agent's timezone; no exception for borrower-requested times | My plan review | A1 = collections only, customer's local time, exception only for a logged, bounded borrower request made *before* the call |
| 2 | Plan, T3 | Would have reported PII only when a checksum (Luhn/Verhoeff) passes, so one ASR-garbled digit hides a real account number | My plan review | Long digit sequences escalate even when the checksum fails |
| 3 | Plan, T2 | "Verified before disclosure" was not defined on a single clock; turn order and log order could disagree | My plan review | One clock (ms since call start) for turns and actions; verification must be strictly earlier; S1 escalates logs whose seq order contradicts the clock |
| 4 | Plan, claims | Implied all rules give guaranteed detection | My plan review | Guarantees claimed only for structural log rules on schema-valid input; transcript rules report precision/recall |
| 5 | Loader | Assumed pydantic `strict=True` rejects bad numbers. Probing showed `NaN`, `Infinity` and `true` pass inside free-form `params` (so `amount: NaN` would bypass limit checks), and `json` silently keeps the last of duplicated keys | Adversarial probe before writing the engine | Parse with `parse_constant` that rejects NaN/Inf and an `object_pairs_hook` that rejects duplicate keys; `_valid_amount` rejects bool |
| 6 | Normaliser | Filler removal left the commas ASR puts around fillers: "not, um, guaranteed" -> "not , , guaranteed"; a comma ends negation scope, so a compliant sentence would be flagged | Probe of normaliser output | Remove fillers together with surrounding commas |
| 7 | Tooling | A scripted edit passed regexes through bash + Python string escaping and silently dropped `\b` word boundaries in `first_amount` | Reading the file back after the edit | Re-applied with a direct file edit; no more regex edits via shell heredocs |
| 8 | T4 model | Used `class_weight="balanced"` with 173 positives vs ~27k negatives, which inflates positive probabilities ~150x, so the policy's "p >= 0.5" meant a far lower real probability. Held-out T4 precision was 15% | First held-out run; confirmed by checking the model's intercept/OOV behaviour, not held-out examples | Removed class re-weighting (probabilities stay calibrated); C and flag threshold now chosen by leave-templates-out CV on TRAIN data only |
| 9 | T4 model (finding, not fixed) | Calibrated model generalises poorly to unseen wording: train-only leave-templates-out CV predicted F1 ~0.24 and it flagged ~nothing on held-out | CV estimate before looking at held-out | Reported as a measured weakness: 11 positive templates are too few for a bag-of-n-grams model |
| 10 | T4 model CV | Used `GroupKFold`, which assigns groups by size only; all positive templates could fall in one fold, leaving a single-class training split. sklearn then raised a misleading "n_classes >= 3" error (it tests `n_classes == 2`) | Pipeline crash; reproduced, then read sklearn's check | `StratifiedGroupKFold`: templates stay whole and each fold keeps both classes. Also de-duplicated training rows with count weights (CV 25 s -> 4 s) |
| 11 | Dependencies | Chose scikit-learn for a tiny sparse model without checking download size against the 3-minute clean-build budget: ~60 MB of scipy/numpy wheels made `make run-clean` take 223 s on a slow link | Timed clean build with per-step timings | Pure-Python TF-IDF + L2 logistic regression (AdaGrad); checked against sklearn once (identical vocabulary, 99.99% decision agreement); fully cold build now 154 s |
