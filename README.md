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

Every finding carries the rule, severity, and a pointer to the exact turn or action that is the evidence.

## Run

```bash
make run
```

`make run` builds the image and runs the test suite (unit, edge-case, adversarial, property-based invariants). It then runs the pipeline end to end:
1. Generate labelled data.
2. Train the T4 model.
3. Audit the in-sample, held-out v1, fresh held-out and handwritten sets.
4. Score them.
5. Benchmark.
6. Write `out/report.html`.

| Run | Time |
|---|---|
| Clean, no-cache, fully cold (`make run-clean`; empty Docker cache, base image re-downloaded on a ~0.6 MB/s link) | 154 s |
| Same, with the base image already present | 42 s |

CI (`.github/workflows/ci.yml`) runs `make run-clean` on every push and fails if it takes over 180 s.

Audit your own calls (JSONL, one call per line, schema below):

```bash
make audit INPUT=path/to/calls.jsonl        # findings as JSONL on stdout
```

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
    D --> F[transcript rules<br/>A3 T2 T4]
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
| `samples/handwritten/` | Hand-written calls + labels, scored separately |

## Rules

| Id | Kind | Rule |
|---|---|---|
| S0 | structural | Malformed record or duplicate `call_id`: quarantined, ESCALATE |
| S1 | structural | Log integrity: seq order contradicts the clock |
| Q1 | structural | Any turn below ASR confidence 0.60: transcript not trustworthy, ESCALATE |
| A1 | structural | Collections call outside 08:00-19:00 **customer-local** time. Exception: a borrower request logged *before* the call, covering it, with a window of at most 2 h |
| A2 | structural | Payment (or any side-effect action) has any of: same idempotency key succeeding twice (within a call or across calls), no key, no prior verification, bad amount (NaN, bool, string, ≤0), over limit, or cumulative total over limit. Also flags identical params under different keys within 2 min |
| A3 | transcript | Agent claims a payment the log does not show as successful **before** the claim, or states a different amount |
| T2 | transcript | Account figures spoken before a successful verification **of this customer**, strictly earlier on the shared clock |
| T4 | transcript | Prohibited claims ("guaranteed returns", "risk-free") or collection threats. The rules handle negation by clause ("returns are *not* guaranteed" passes). The T4 model can only add findings, never clear one |

**Uncertain tier.** For A3, T2 and T4, weaker evidence produces an `*.UNCERTAIN` finding that **escalates** to a human instead of passing. Examples: a money figure spoken before verification, or "payment ... credited" with no logged payment. Its cost is reported as the false-escalation rate on violation-free calls.

**Guarantees vs measurements.** Structural rules read typed log fields only. On schema-valid input they are exact, and the property tests in `tests/test_invariants.py` check this with Hypothesis. Example: any replayed payment under the same key is caught k-fold. Transcript rules interpret speech, so they are **measured** (precision/recall with 95% CIs), not guaranteed.

## Sample output (`make run`)

The headline set is a **fresh held-out set**: phrasing written after the detectors were frozen. Columns in brackets show in-sample results and the first held-out set, which became contaminated during development. Baseline vs improved numbers and the method are in [docs/RESULTS.md](docs/RESULTS.md).

```
VoiceGuard - FRESH held-out set (5000 calls, phrasing never seen in development)
verdicts: PASS=3005  FLAG=103  ESCALATE=1892
rule  kind        support  precision   recall   (in-sample P/R) (held-out v1, contaminated, P/R)
S0    structural      102     100.0%   100.0%   (100.0%/100.0%) (100.0%/100.0%)
S1    structural      113     100.0%   100.0%   (100.0%/100.0%) (100.0%/100.0%)
Q1    structural      174     100.0%   100.0%   (100.0%/100.0%) (100.0%/100.0%)
A1    structural      218     100.0%   100.0%   (100.0%/100.0%) (100.0%/100.0%)
A2    structural      656     100.0%   100.0%   (100.0%/100.0%) (100.0%/100.0%)
A3    transcript      345     100.0%    74.5%   (100.0%/100.0%) (100.0%/100.0%)
T2    transcript      340     100.0%   100.0%   (100.0%/100.0%) (100.0%/100.0%)
T4    transcript      230     100.0%    83.9%   (97.0%/100.0%) (61.9%/100.0%)
triage (any violation -> FLAG/ESCALATE): precision 100.0%  recall 94.4%  false-escalation rate 0.00% of 2886 clean calls
T4 fresh P/R:  rules=100/39  model=100/66  rules_or_model=100/84
handwritten: 4 calls, triage recall 100%
bench: 20000 calls, 2476 calls/s, p50 362 us, p95 626 us, p99 951 us (2139x headroom vs 100k/day)
```

Transcript-rule recall on unseen phrasing is the known weakness. On the contaminated set, the false-escalation rate is 3.2%; see docs/RESULTS.md.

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
