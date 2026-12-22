"""Standalone HTML report for CSV batch results. No external assets."""
import html
from collections import Counter
from pathlib import Path

COLOURS = {"genuine": "#137333", "plausible-unverified-live": "#b06000",
           "unverified": "#5f6368", "fraud-risk": "#b3261e"}


def render_html_report(results):
    counts = Counter(r.get("verdict", "unknown") for r in results)
    summary = "".join(
        f'<span class="pill" style="border-color:{COLOURS.get(v, "#333")}">'
        f'{html.escape(v)}: {n}</span>' for v, n in sorted(counts.items()))
    rows = []
    for r in results:
        lead = r.get("lead") or {}
        evidence = "<br>".join(
            html.escape(str(e.get("evidence", e) if isinstance(e, dict) else e))
            for e in r.get("evidence", [])[:6])
        verdict = str(r.get("verdict", "unknown"))
        rows.append(
            "<tr>"
            f"<td>{html.escape(str(lead.get('business') or lead.get('name') or ''))}<br>"
            f"<small>{html.escape(str(lead.get('email') or ''))}</small></td>"
            f'<td><strong style="color:{COLOURS.get(verdict, "#333")}">'
            f"{html.escape(verdict)}</strong><br><small>score "
            f"{html.escape(str(r.get('risk_score', '')))} · "
            f"{html.escape(str(r.get('confidence', '')))} confidence</small></td>"
            f"<td>{evidence}</td>"
            f"<td>{html.escape(str(r.get('next_cheapest_step') or r.get('recommended_action') or ''))}</td>"
            "</tr>")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Lead Verification Gate batch report</title>
<style>
body{{font-family:system-ui,-apple-system,Segoe UI,sans-serif;margin:2rem;color:#1a1a1a;background:#fafaf9}}
table{{border-collapse:collapse;width:100%;background:#fff}}th,td{{border:1px solid #ddd;padding:.6rem;vertical-align:top;text-align:left}}
th{{background:#111;color:#fff}}.pill{{display:inline-block;border:2px solid;border-radius:999px;padding:.2rem .7rem;margin:0 .4rem .8rem 0;background:#fff}}
small{{color:#666}}footer{{color:#666;margin-top:1rem;font-size:.9rem}}
</style></head><body>
<h1>Lead Verification Gate batch report</h1>
<p>{len(results)} lead(s) checked. {summary}</p>
<table><thead><tr><th>Lead</th><th>Verdict</th><th>Evidence (first 6 lines)</th><th>Next step</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<footer>Decision support, not proof and not an accusation. Offline checks cap at
plausible-unverified-live: offline can never verify a buyer. Genuine needs live
evidence plus sender binding. Generated locally, no data sent anywhere by this report.</footer>
</body></html>
"""


def write_html_report(results, path):
    Path(path).write_text(render_html_report(results), encoding="utf-8")
    return str(path)
