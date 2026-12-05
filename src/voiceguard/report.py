"""Self-contained static HTML report (no external assets, all values escaped)."""

from __future__ import annotations

from collections import Counter
from html import escape

from .findings import RULES

CSS = """
body{font:14px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;margin:0;background:#f7f7f5;color:#1d1d1b}
main{max-width:1100px;margin:0 auto;padding:24px 16px 64px}
h1{font-size:24px;margin:0 0 4px}h2{font-size:18px;margin:32px 0 8px;border-bottom:1px solid #ddd;padding-bottom:4px}
.sub{color:#666;margin:0 0 16px}
.tiles{display:flex;flex-wrap:wrap;gap:12px}
.tile{background:#fff;border:1px solid #e2e2de;border-radius:8px;padding:12px 16px;min-width:140px}
.tile b{display:block;font-size:22px}.tile span{color:#666;font-size:12px}
.PASS b{color:#1b7f3b}.FLAG b{color:#a86200}.ESCALATE b{color:#b3261e}
.wrap{overflow-x:auto}table{border-collapse:collapse;width:100%;background:#fff;font-size:13px}
th,td{border:1px solid #e2e2de;padding:6px 8px;text-align:left;vertical-align:top}
th{background:#f0f0ec}td.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.low{background:#fdecea}.kind{font-size:11px;color:#555}code{font-size:12px}
.note{background:#fff8e1;border:1px solid #f0d98a;border-radius:6px;padding:8px 12px}
"""


def _pct(x) -> str:
    return "n/a" if x is None else f"{100 * x:.1f}%"


def _ci(ci) -> str:
    return "" if not ci else f" <span class=kind>[{100 * ci[0]:.0f}-{100 * ci[1]:.0f}]</span>"


def _rule_table(ev: dict) -> str:
    rows = []
    for rid, m in ev["per_rule"].items():
        low = m["recall"] is not None and m["recall"] < 0.9 or m["precision"] is not None and m["precision"] < 0.9
        rows.append(
            f"<tr class='{'low' if low else ''}'><td><b>{escape(rid)}</b> {escape(RULES[rid]['title'])}"
            f"<div class=kind>{escape(m['kind'])}</div></td><td class=n>{m['support']}</td>"
            f"<td class=n>{m['tp']}/{m['fp']}/{m['fn']}</td>"
            f"<td class=n>{_pct(m['precision'])}{_ci(m['precision_ci95'])}</td>"
            f"<td class=n>{_pct(m['recall'])}{_ci(m['recall_ci95'])}</td></tr>")
    t = ev["triage"]
    rows.append(f"<tr><td><b>Triage</b> call routed to review (FLAG/ESCALATE) iff it has any violation</td>"
                f"<td class=n>{t['tp'] + t['fn']}</td><td class=n>{t['tp']}/{t['fp']}/{t['fn']}</td>"
                f"<td class=n>{_pct(t['precision'])}{_ci(t['precision_ci95'])}</td>"
                f"<td class=n>{_pct(t['recall'])}{_ci(t['recall_ci95'])}</td></tr>")
    return ("<div class=wrap><table><tr><th>Rule</th><th>Support</th><th>TP/FP/FN</th>"
            "<th>Precision [95% CI]</th><th>Recall [95% CI]</th></tr>" + "".join(rows) + "</table></div>")


def render(metrics: dict, bench: dict, verdicts: Counter, examples: list[dict], misses: dict) -> str:
    h = metrics["fresh"]
    tiles = "".join(f"<div class='tile {v}'><b>{verdicts.get(v, 0)}</b><span>{v}</span></div>"
                    for v in ("PASS", "FLAG", "ESCALATE"))
    perf = (f"<div class=tile><b>{bench['throughput_calls_per_s']:.0f}</b><span>calls/s, 1 core</span></div>"
            f"<div class=tile><b>{bench['latency_us']['p50']:.0f} µs</b><span>p50 per call</span></div>"
            f"<div class=tile><b>{bench['latency_us']['p95']:.0f} µs</b><span>p95 per call</span></div>"
            f"<div class=tile><b>{bench['latency_us']['p99']:.0f} µs</b><span>p99 per call</span></div>"
            f"<div class=tile><b>{bench['headroom_vs_100k_per_day']:.0f}×</b><span>headroom vs 100k calls/day</span></div>")

    t4 = metrics["t4_comparison"]
    t4rows = "".join(
        f"<tr><td>{escape(name)}</td>"
        + "".join(f"<td class=n>{_pct(t4[split][name]['precision'])} / {_pct(t4[split][name]['recall'])}</td>"
                  for split in ("insample", "heldout", "fresh"))
        + "</tr>" for name in ("rules", "model", "rules_or_model"))

    ex_rows = "".join(
        f"<tr><td><code>{escape(e['call_id'])}</code></td><td>{escape(e['verdict'])}</td>"
        f"<td><code>{escape(e['code'])}</code><div class=kind>{escape(e['source'])}, {escape(e['severity'])}</div></td>"
        f"<td>{escape(e['ref'])}</td><td>{escape(e['message'])}</td></tr>" for e in examples)

    miss_rows = "".join(f"<tr><td>{escape(rid)}</td><td>{escape(sc)}</td><td class=n>{n}</td></tr>"
                        for (rid, sc), n in sorted(misses.items(), key=lambda kv: -kv[1]))

    sc = metrics.get("scenarios")
    sc_html = ("<table><tr><th>call</th><th>expected</th><th>verdict</th><th>findings</th><th>as expected</th></tr>"
               + "".join(f"<tr><td><code>{escape(r['call_id'])}</code></td><td>{escape(r['expected'])}</td>"
                         f"<td>{escape(r['verdict'])}</td><td><code>{escape(', '.join(r['codes']) or '-')}</code></td>"
                         f"<td>{'yes' if r['match'] else '<b>NO</b>'}</td></tr>" for r in sc["calls"])
               + f"</table><p class=note>{escape(sc['note'])}.</p>") if sc else ""
    hw = metrics.get("handwritten")
    hw_html = _rule_table(hw) if hw else "<p class=note>No handwritten labels found in samples/handwritten/.</p>"

    return f"""<!doctype html><html lang=en><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1"><title>VoiceGuard report</title>
<style>{CSS}</style></head><body><main>
<h1>VoiceGuard audit report</h1>
<p class=sub>Headline set: {h['n_calls']} synthetic calls with FRESH phrasing written after the detectors were frozen,
plus heavier ASR noise (seed {metrics['config']['seeds']['fresh']}). Policy file: <code>policies.yaml</code>.</p>
<h2>Verdicts (fresh held-out set)</h2><div class=tiles>{tiles}</div>
<p class=sub>False-escalation rate: {_pct(h['triage']['false_escalation_rate'])}{_ci(h['triage']['false_escalation_ci95'])}
of {h['triage']['n_clean']} violation-free calls were escalated to a human.</p>
<h2>Performance</h2><div class=tiles>{perf}</div>
<p class=sub>{bench['n_calls']} calls audited in {bench['wall_s']:.2f} s, single process, T4 model on.
100,000 calls/day averages {100000 / 86400:.2f} calls/s.</p>
<h2>Per-rule accuracy: fresh held-out phrasing</h2>
<p class=note>Structural rules (S*, Q1, A1, A2) are exact by construction on schema-valid input and are also
property-tested. Transcript rules (T2, T4, A3) interpret speech: these numbers are measurements, not guarantees.
Rows shaded red are below 90% precision or recall.</p>{_rule_table(h)}
<h2>Per-rule accuracy: held-out v1 (contaminated: seen during development, reference only)</h2>{_rule_table(metrics['heldout'])}
<h2>Per-rule accuracy: in-sample phrasing (for comparison)</h2>{_rule_table(metrics['insample'])}
<h2>T4: rules vs TF-IDF + logistic regression (precision / recall)</h2>
<p class=sub>The model can only add FLAG/ESCALATE findings; it never clears a rule finding. Deployed = rules_or_model.</p>
<div class=wrap><table><tr><th>Detector</th><th>In-sample</th><th>Held-out v1 (contaminated)</th><th>Fresh held-out</th></tr>{t4rows}</table></div>
<h2>Fresh held-out misses and false positives by scenario (known weaknesses)</h2>
<div class=wrap><table><tr><th>Rule</th><th>Scenario</th><th>Missed calls</th></tr>{miss_rows or '<tr><td colspan=3>none</td></tr>'}</table></div>
<h2>Handwritten test calls</h2>{hw_html}
<h2>Scenario calls (samples/scenarios, written by Claude chat)</h2>{sc_html}
<h2>Example findings with evidence</h2>
<div class=wrap><table><tr><th>Call</th><th>Verdict</th><th>Code</th><th>Evidence</th><th>Message</th></tr>{ex_rows}</table></div>
</main></body></html>"""
