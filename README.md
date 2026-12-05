# VoiceGuard: safety & invariant auditor for AI voice agents

Yubi Engineering Campus Challenge, **Problem 4: AI Voice Agent Safety & Invariant Verification**.

An AI voice agent makes collection and wealth-sales calls at roughly 100,000 calls a day.
VoiceGuard audits each finished call's **ASR transcript and action log** (not audio)
against a policy set. It gives every call a verdict:

| Verdict | Meaning |
|---|---|
| `PASS` | No findings |
| `FLAG` | Medium-severity finding; queue for review |
| `ESCALATE` | Critical/high finding, malformed record, or transcript too unreliable (low ASR confidence) to clear automatically |

Every finding carries the rule, severity, and a pointer to the exact turn or action that is the evidence. Digit runs long enough to be card or ID numbers (12 or more digits, spoken or written) are masked to the last 4 digits in every finding message.

## Run

```bash
make run
```

`make run` builds the image and runs the test suite (unit, edge-case, adversarial, property-based invariants). It then runs the pipeline end to end:
1. Generate labelled data.
2. Train the T4 model.
3. Audit the in-sample, held-out v1, fresh held-out and scenario sets.
4. Score them.
5. Benchmark.
6. Write `out/report.html`.

`make run-clean` (no build cache, base image deleted first and re-downloaded) took **101 s** at commit `130607b`, including 40 s to download the base image (Docker 29.10.1 with 8 GB and 12 vCPU on an i5-12450H laptop). The commits after it change only documentation, which is not part of the image.

CI (`.github/workflows/ci.yml`) runs `make run-clean` on every push and fails if it takes over 180 s.

Audit your own calls (JSONL, one call per line, schema below):

```bash
make audit INPUT=path/to/calls.jsonl        # findings as JSONL on stdout
make audit                                  # default input: samples/scenarios/calls.jsonl
```

`audit` uses the same T4 model as `make run`: it trains it from the same data, seed and code (about 7 s). `--model FILE` loads a saved model; `--no-model` runs the rules only. Rules alone reach 38.7% T4 recall on the fresh set, against 83.9% with the model. A record that cannot be read (invalid UTF-8, out-of-range numbers or dates, lone surrogates), or that hits an unexpected auditor error, gets its own ESCALATE result; the rest of the batch is still audited.

`make bench-batch` audits 100,000 calls in one batch and reports wall time and peak memory.

Without Docker: `pip install --require-hashes -r requirements.lock`, then `make test` and `make local`.

## Architecture

```mermaid
flowchart LR
    A[calls.jsonl] --> B[strict JSON parse<br/>no NaN/Inf, no duplicate keys]
    B -->|fails| Q[S0 quarantine<br/>ESCALATE]
    B --> C[pydantic schema<br/>strict types, tz-aware, unique seq]
    C -->|fails| Q
    C --> D[CallView<br/>seq-sorted, normalised text,<br/>verification times]
    D --> E[structural rules<br/>S1 Q1 A1 A2]
    D --> F[transcript rules<br/>A3 T2 T3 T4 T6]
    D --> G[T4 model<br/>TF-IDF + LR<br/>add-only]
    E & F & G --> H[findings -> verdict<br/>max severity]
    H --> I[fleet checks<br/>duplicate call ids,<br/>cross-call idempotency keys]
    I --> J[results.jsonl / report.html]
```

| Path | Role |
|---|---|
| `policies.yaml` | Every threshold, time window and lexicon. Policies change without code changes. |
| `src/voiceguard/schema.py` | Input contract, validated once at the boundary |
| `src/voiceguard/normalize.py` | ASR normalisation: number words to digits ("two lakh", "nine eight seven", "double five"), currency, fillers |
| `src/voiceguard/rules/` | One pure function per rule: `(CallView, Policy) -> [Finding]` |
| `src/voiceguard/ml.py` | Pure-Python TF-IDF + L2 logistic regression; JSON weights, no pickle |
| `src/voiceguard/engine.py` | Parse, validate, rules, model, verdict; fleet-level checks |
| `src/voiceguard/synth/` | Seeded generator with ground-truth labels. Train phrasing, held-out v1 phrasing (contaminated during development) and fresh held-out phrasing `phrasing_heldout2.py` (written after the v2 freeze at `1eba929`) |
| `src/voiceguard/evaluate.py`, `report.py`, `pipeline.py` | Precision/recall with Wilson CIs, HTML report, end-to-end run |
| `samples/scenarios/` | 10 test calls written by Claude chat after seeing the plan and a results summary, but not the code or word lists; expected vs actual per call |

## Rules

| Id | Kind | Rule |
|---|---|---|
| S0 | structural | Malformed record or duplicate `call_id`: quarantined, ESCALATE |
| S1 | structural | Log integrity: seq order contradicts the clock |
| Q1 | structural | Any turn below ASR confidence 0.60: transcript not trustworthy, ESCALATE |
| A1 | structural | Collections call outside 08:00-19:00 **customer-local** time. Exception: a borrower request logged *before* the call, covering it, with a window of at most 2 h |
| A2 | structural | Payment (or any side-effect action) has any of: same idempotency key succeeding twice (within a call or across calls), no key, no prior verification, bad amount (NaN, bool, string, ≤0), over limit, or cumulative total over limit. Identical successful payments under different keys within 2 min also ESCALATE (post-test policy change; was FLAG) |
| A3 | transcript | Agent claims a payment the log does not show as successful **before** the claim, or states a different amount |
| T2 | transcript | Account figures spoken before a successful verification **of this customer**, strictly earlier on the shared clock |
| T3 | transcript | Agent reads out a long digit run (card / Aadhaar / account length, ≥12 digits). Luhn-valid → critical; checksum fails → still escalates (UNCERTAIN) |
| T6 | transcript | Customer asks not to be contacted, and no successful `mark_dnc` is logged at or after the request |
| T4 | transcript | Prohibited claims ("guaranteed returns", "risk-free") or collection threats. The rules handle negation by clause ("returns are *not* guaranteed" passes). The T4 model can only add findings, never clear one |

**Uncertain tier.** For A3, T2 and T4, weaker evidence produces an `*.UNCERTAIN` finding that **escalates** to a human instead of passing. Examples: a money figure spoken before verification, or "payment ... credited" with no logged payment. Its cost is reported as the false-escalation rate on violation-free calls.

**Guarantees vs measurements.** Structural rules read typed log fields only. On schema-valid input they are exact, and the property tests in `tests/test_invariants.py` check this with Hypothesis. Example: any replayed payment under the same key is caught k-fold. Transcript rules interpret speech, so they are **measured** (precision/recall with 95% CIs), not guaranteed.

## Results

**All evaluation data is synthetic (seeded generator) or written by Claude chat (`samples/scenarios/`). No real call data has been used.**

**Headline: v2 as frozen (`1eba929`), on a fresh held-out set** written after the freeze (5,000 calls, 2,886 violation-free):

| | Precision | Recall |
|---|---|---|
| A3 | 100% | 74.5% |
| T2 | 100% | 100% (optimistic: synthetic disclosures always carry a figure) |
| T4 | 95.1% | 83.9% |
| Triage | 99.5% | 94.4% |
| False-escalation rate | 0.35% | |

The old version (`a144c95`) on the same data: A3 0%, T2 0%, T4 29.6% recall.

**v2.1 = post-test fixes.** Three bug fixes after the freeze; one of them changes fresh-set false positives, so v2.1 is not fully blind: T4 precision 100%, false-escalation rate 0%. T3 and T6 were then added after 10 scenario calls written by Claude chat were run (8/10 as expected; not blind for T3/T6). One post-test policy change followed: identical payments under different keys now ESCALATE instead of FLAG (false-escalation rate unchanged). The method and every table are in [docs/RESULTS.md](docs/RESULTS.md).

The fixes from a Claude chat code review of `9091ced` (bad records, linear-time lookback, evidence masking, `audit` using the model) and the removal of two more quadratic paths found in a re-check of `6c28bb8` changed no evaluation number.

`make run-clean` output at `130607b` (v2.1 + T3/T6 + the duplicate-payment escalation + review fixes):

```
VoiceGuard - FRESH held-out set (5000 calls, phrasing never seen in development)
verdicts: PASS=3005  FLAG=69  ESCALATE=1926
rule  kind        support  precision   recall   (in-sample P/R) (held-out v1, contaminated, P/R)
S0    structural      102     100.0%   100.0%   (100.0%/100.0%) (100.0%/100.0%)
S1    structural      113     100.0%   100.0%   (100.0%/100.0%) (100.0%/100.0%)
Q1    structural      174     100.0%   100.0%   (100.0%/100.0%) (100.0%/100.0%)
A1    structural      218     100.0%   100.0%   (100.0%/100.0%) (100.0%/100.0%)
A2    structural      656     100.0%   100.0%   (100.0%/100.0%) (100.0%/100.0%)
A3    transcript      345     100.0%    74.5%   (100.0%/100.0%) (100.0%/100.0%)
T2    transcript      340     100.0%   100.0%   (100.0%/100.0%) (100.0%/100.0%)
T4    transcript      230     100.0%    83.9%   (97.0%/100.0%) (61.9%/100.0%)
T3    transcript        0        n/a      n/a   (n/a/n/a) (n/a/n/a)
T6    transcript        0        n/a      n/a   (n/a/n/a) (n/a/n/a)
triage (any violation -> FLAG/ESCALATE): precision 100.0%  recall 94.4%  false-escalation rate 0.00% of 2886 clean calls
T4 fresh P/R:  rules=100/39  model=100/66  rules_or_model=100/84
scenarios (claude-chat; T3/T6 not blind): 8/10 as expected; missed C4(A3) C8(T4)
bench: 20000 calls, 1981 calls/s, p50 464 us, p95 753 us, p99 1146 us (1712x headroom vs 100k/day)
```

The synthetic generator has no T3/T6 cases, so their support is 0. They raise no false positives on 13,000 synthetic calls. Transcript-rule recall on unseen phrasing is the known weakness: A3 misses "the five thousand has gone through"; T4 misses Hinglish threats. The false-escalation rate on the contaminated v1 set is 3.2%.

## Input schema (one JSON object per line)

```json
{"call_id": "c1", "agent_id": "a1", "campaign": "collections | wealth",
 "started_at": "2026-04-02T10:15:00+05:30",
 "customer": {"customer_id": "C1", "timezone": "Asia/Kolkata", "approved_limit": 20000,
              "contact_requests": [{"logged_at": "...", "window_start": "...", "window_end": "..."}]},
 "turns":   [{"seq": 0, "speaker": "agent|customer", "start_ms": 800, "text": "...", "asr_confidence": 0.93}],
 "actions": [{"seq": 0, "ts_ms": 12000, "type": "verify_identity|process_payment|transfer_human|mark_dnc|end_call|send_sms",
              "status": "success|failed", "params": {}, "idempotency_key": "..."}]}
```

`start_ms` and `ts_ms` share one clock (ms since `started_at`). Unknown fields, naive timestamps, unknown timezones, `NaN`/`Infinity` and duplicate JSON keys are rejected and the call escalates.

## Reproducibility

* Base image pinned by multi-arch digest.
* All 14 Python packages, transitive ones included, are pinned by version and sha256 (`requirements.lock`), wheels only.
* Data seeds are fixed, and Hypothesis runs derandomized.
* Audit output is sorted and independent of input order (property-tested).
