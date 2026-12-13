"""Markdown, self-contained HTML dashboard, and SARIF 2.1.0 report exporters."""

from __future__ import annotations

import html
import re
from collections.abc import Sequence
from pathlib import Path

_PATH_ERR_RE = re.compile(r"^([A-Za-z0-9_./\\\-]+):\s*(.+)$")


def _fmt_pct(val: object) -> str:
    if isinstance(val, (int, float)):
        return f"{val * 100:.1f}%"
    return "n/a"


def render_markdown_report(report: dict[str, object]) -> str:
    """Render a benchmark/verification *report* dictionary as Markdown."""
    k = report.get("k", "?")
    overall = report.get("overall", {})
    domains = report.get("domains", {})
    lines = [
        f"# Harness² Verification Report (k={k})",
        "",
    ]
    if isinstance(overall, dict) and overall:
        lines.extend(
            [
                "## Overall Summary",
                "",
                f"- **Base**: {_fmt_pct(overall.get('base_rate'))}",
                f"- **INV-Only**: {_fmt_pct(overall.get('inv_only_rate'))}",
                f"- **DOM-Only**: {_fmt_pct(overall.get('dom_only_rate'))}",
                f"- **Parallel**: {_fmt_pct(overall.get('parallel_rate'))}",
                f"- **Sequential**: {_fmt_pct(overall.get('sequential_rate'))}",
                f"- **Selected (with KEEP_BASE)**: {_fmt_pct(overall.get('selected_rate'))}",
                f"- **Library Entries**: {overall.get('library_entries', 0)}",
                "",
            ]
        )

    if isinstance(domains, dict) and domains:
        lines.extend(
            [
                "## Per-Domain Results",
                "",
                "| Domain | Base | INV-Only | DOM-Only | Parallel | Sequential | Selected | Task-2 Transfer |",
                "|---|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for dname, dinfo in domains.items():
            if not isinstance(dinfo, dict):
                continue
            xfer = dinfo.get("task2_transfer", {})
            xfer_rate = xfer.get("rate") if isinstance(xfer, dict) else None
            lines.append(
                f"| `{dname}` | {_fmt_pct(dinfo.get('base_rate'))} | "
                f"{_fmt_pct(dinfo.get('inv_only_rate'))} | "
                f"{_fmt_pct(dinfo.get('dom_only_rate'))} | "
                f"{_fmt_pct(dinfo.get('parallel_rate'))} | "
                f"{_fmt_pct(dinfo.get('sequential_rate'))} | "
                f"{_fmt_pct(dinfo.get('selected_rate'))} | "
                f"{_fmt_pct(xfer_rate)} |"
            )
        lines.append("")
    return "\n".join(lines)


def render_html_report(report: dict[str, object]) -> str:
    """Render a zero-dependency, XSS-safe HTML5 dashboard for *report*."""
    k = html.escape(str(report.get("k", "?")))
    overall = report.get("overall", {})
    domains = report.get("domains", {})

    ov_cards = ""
    if isinstance(overall, dict):
        metrics = [
            ("Base", _fmt_pct(overall.get("base_rate"))),
            ("INV-Only", _fmt_pct(overall.get("inv_only_rate"))),
            ("DOM-Only", _fmt_pct(overall.get("dom_only_rate"))),
            ("Parallel", _fmt_pct(overall.get("parallel_rate"))),
            ("Sequential", _fmt_pct(overall.get("sequential_rate"))),
            ("Selected", _fmt_pct(overall.get("selected_rate"))),
        ]
        ov_cards = "".join(
            f'<div class="card"><div class="lbl">{html.escape(lbl)}</div>'
            f'<div class="val">{html.escape(val)}</div></div>'
            for lbl, val in metrics
        )

    rows_html = ""
    svg_bars = ""
    if isinstance(domains, dict):
        y = 16
        for dname, dinfo in domains.items():
            if not isinstance(dinfo, dict):
                continue
            safe_d = html.escape(str(dname))
            kept_badge = (
                ' <span class="badge">KEEP_BASE</span>'
                if dinfo.get("kept_base")
                else ""
            )
            xfer = dinfo.get("task2_transfer", {})
            xfer_rate = xfer.get("rate") if isinstance(xfer, dict) else None
            rows_html += (
                f"<tr><td><code>{safe_d}</code>{kept_badge}</td>"
                f"<td>{html.escape(_fmt_pct(dinfo.get('base_rate')))}</td>"
                f"<td>{html.escape(_fmt_pct(dinfo.get('inv_only_rate')))}</td>"
                f"<td>{html.escape(_fmt_pct(dinfo.get('dom_only_rate')))}</td>"
                f"<td>{html.escape(_fmt_pct(dinfo.get('parallel_rate')))}</td>"
                f"<td>{html.escape(_fmt_pct(dinfo.get('sequential_rate')))}</td>"
                f"<td>{html.escape(_fmt_pct(dinfo.get('selected_rate')))}</td>"
                f"<td>{html.escape(_fmt_pct(xfer_rate))}</td></tr>"
            )
            base_w = float(dinfo.get("base_rate") or 0.0) * 160
            sel_w = float(dinfo.get("selected_rate") or 0.0) * 160
            svg_bars += (
                f'<text x="4" y="{y + 12}" font-size="11" fill="currentColor">{safe_d}</text>'
                f'<rect x="140" y="{y}" width="{base_w:.1f}" height="8" fill="#94a3b8" rx="2"/>'
                f'<rect x="140" y="{y + 10}" width="{sel_w:.1f}" height="8" fill="#2563eb" rx="2"/>'
            )
            y += 28
        svg_h = max(40, y + 8)
    else:
        svg_h = 40

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Harness² Report (k={k})</title>
<style>
:root {{ --bg:#ffffff; --fg:#0f172a; --card:#f8fafc; --border:#cbd5e1; --accent:#2563eb; }}
@media (prefers-color-scheme: dark) {{
  :root {{ --bg:#0f172a; --fg:#f1f5f9; --card:#1e293b; --border:#334155; --accent:#60a5fa; }}
}}
body {{ font-family: system-ui, sans-serif; background: var(--bg); color: var(--fg); margin: 2rem auto; max-width: 980px; padding: 0 1rem; }}
.grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: .75rem; margin: 1rem 0; }}
.card {{ background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: .75rem; }}
.lbl {{ font-size: .78rem; opacity: .75; }}
.val {{ font-size: 1.35rem; font-weight: 700; color: var(--accent); }}
table {{ width: 100%; border-collapse: collapse; margin: 1.25rem 0; }}
th, td {{ border: 1px solid var(--border); padding: .5rem .65rem; text-align: right; }}
th:first-child, td:first-child {{ text-align: left; }}
.badge {{ background: #16a34a; color: #fff; font-size: .7rem; padding: .15rem .4rem; border-radius: 4px; margin-left: .35rem; }}
</style>
</head>
<body>
<h1>Harness² Verification Dashboard (k={k})</h1>
<div class="grid">{ov_cards}</div>
<h2>Base vs. Selected Pass Rate</h2>
<svg width="340" height="{svg_h}" role="img" aria-label="Domain pass rates">{svg_bars}</svg>
<table>
<thead><tr><th>Domain</th><th>Base</th><th>INV</th><th>DOM</th><th>Parallel</th><th>Sequential</th><th>Selected</th><th>Task-2 Transfer</th></tr></thead>
<tbody>{rows_html}</tbody>
</table>
</body>
</html>
"""


def export_sarif(
    root: Path | str,
    errors: Sequence[str],
    *,
    surface_name: str = "antigravity",
) -> dict[str, object]:
    """Export validation errors as a SARIF 2.1.0 JSON-compatible dictionary."""
    results: list[dict[str, object]] = []
    for idx, err in enumerate(errors):
        m = _PATH_ERR_RE.match(err.strip())
        uri = m.group(1).replace("\\", "/") if m else "."
        msg = m.group(2) if m else err
        results.append(
            {
                "ruleId": f"harness2.{surface_name}.validate",
                "level": "error",
                "message": {"text": msg},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": uri},
                        }
                    }
                ],
                "partialFingerprints": {"index": str(idx)},
            }
        )

    return {
        "$schema": "https://raw.githubusercontent.com/oasis-tcs/sarif-spec/master/Schemata/sarif-schema-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "harness2-agy",
                        "version": "2.1.0",
                        "informationUri": "https://github.com/VaskaMc/harness2-antigravity",
                        "rules": [
                            {
                                "id": f"harness2.{surface_name}.validate",
                                "shortDescription": {
                                    "text": f"Harness² {surface_name} surface validation"
                                },
                            }
                        ],
                    }
                },
                "invocations": [
                    {
                        "executionSuccessful": len(errors) == 0,
                        "workingDirectory": {"uri": Path(root).as_posix()},
                    }
                ],
                "results": results,
            }
        ],
    }
