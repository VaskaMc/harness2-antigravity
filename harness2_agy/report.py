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


def _extract_modes(report: dict[str, object]) -> list[str]:
    raw_modes = report.get("modes")
    if isinstance(raw_modes, (list, tuple)) and raw_modes:
        return [str(m) for m in raw_modes]
    overall = report.get("overall")
    if isinstance(overall, dict):
        mpr = overall.get("mode_pass_rates")
        if isinstance(mpr, dict) and mpr:
            return [str(k) for k in mpr]
    return ["parallel", "sequential"]


def _normalize_domains(report: dict[str, object]) -> list[tuple[str, dict[str, object]]]:
    raw = report.get("domains")
    if isinstance(raw, dict):
        return [(str(k), v) for k, v in raw.items() if isinstance(v, dict)]
    if isinstance(raw, list):
        out: list[tuple[str, dict[str, object]]] = []
        for item in raw:
            if isinstance(item, dict):
                name = str(item.get("domain") or item.get("name") or "domain")
                out.append((name, item))
        return out
    return []


def _get_rate(container: dict[str, object], *keys: str) -> object:
    for k in keys:
        if k in container and container[k] is not None:
            return container[k]
    return None


def _get_mode_rate(dinfo: dict[str, object], mode: str) -> object:
    modes_dict = dinfo.get("modes")
    if isinstance(modes_dict, dict) and mode in modes_dict:
        mval = modes_dict[mode]
        if isinstance(mval, dict):
            return _get_rate(mval, "pass_rate", "rate")
        return mval
    return _get_rate(dinfo, f"{mode}_rate", f"{mode}_pass_rate")


def _get_overall_mode_rate(overall: dict[str, object], mode: str) -> object:
    mpr = overall.get("mode_pass_rates")
    if isinstance(mpr, dict) and mode in mpr:
        return mpr[mode]
    return _get_rate(overall, f"{mode}_rate", f"{mode}_pass_rate")


def _get_transfer_rate(dinfo: dict[str, object]) -> object:
    xfer = dinfo.get("task2_transfer")
    if isinstance(xfer, dict):
        return _get_rate(xfer, "pass_rate", "rate", "prior_guided_rate")
    lib_xfer = dinfo.get("library_transfer")
    if isinstance(lib_xfer, dict):
        return _get_rate(lib_xfer, "task2_pass_rate", "pass_rate", "rate")
    return None


def render_markdown_report(report: dict[str, object]) -> str:
    """Render a canonical or flat benchmark/verification *report* as Markdown."""
    k = report.get("k", "?")
    overall = report.get("overall", {})
    modes = _extract_modes(report)
    domains = _normalize_domains(report)

    lines = [f"# Harness² Verification Report (k={k})", ""]
    if isinstance(overall, dict) and overall:
        lines.append("## Overall Summary")
        lines.append("")
        lines.append(f"- **Base**: {_fmt_pct(_get_rate(overall, 'base_pass_rate', 'base_rate'))}")
        if "inv_only_pass_rate" in overall or "inv_only_rate" in overall or "inv_pass_rate" in overall:
            lines.append(
                f"- **INV-Only**: {_fmt_pct(_get_rate(overall, 'inv_only_pass_rate', 'inv_only_rate', 'inv_pass_rate'))}"
            )
        if "dom_only_pass_rate" in overall or "dom_only_rate" in overall or "dom_pass_rate" in overall:
            lines.append(
                f"- **DOM-Only**: {_fmt_pct(_get_rate(overall, 'dom_only_pass_rate', 'dom_only_rate', 'dom_pass_rate'))}"
            )
        for m in modes:
            lines.append(f"- **{m.capitalize()}**: {_fmt_pct(_get_overall_mode_rate(overall, m))}")
        sel = _get_rate(overall, "selected_pass_rate", "selected_rate")
        if sel is not None:
            lines.append(f"- **Selected (with KEEP_BASE)**: {_fmt_pct(sel)}")
        lines.append(f"- **Library Entries**: {overall.get('library_entries', 0)}")
        lines.append("")

    if domains:
        mode_headers = " | ".join(m.capitalize() for m in modes)
        mode_align = " | ".join("---:" for _ in modes)
        lines.extend(
            [
                "## Per-Domain Results",
                "",
                f"| Domain | Base | INV-Only | DOM-Only | {mode_headers} | Selected | Task-2 Transfer |",
                f"|---|---:|---:|---:|{mode_align}|---:|---:|",
            ]
        )
        for dname, dinfo in domains:
            base_r = _fmt_pct(_get_rate(dinfo, "base_pass_rate", "base_rate"))
            inv_r = _fmt_pct(_get_rate(dinfo, "inv_only_pass_rate", "inv_only_rate", "inv_pass_rate"))
            dom_r = _fmt_pct(_get_rate(dinfo, "dom_only_pass_rate", "dom_only_rate", "dom_pass_rate"))
            mode_cols = " | ".join(_fmt_pct(_get_mode_rate(dinfo, m)) for m in modes)
            sel_r = _fmt_pct(_get_rate(dinfo, "selected_pass_rate", "selected_rate"))
            xfer_r = _fmt_pct(_get_transfer_rate(dinfo))
            lines.append(
                f"| `{dname}` | {base_r} | {inv_r} | {dom_r} | {mode_cols} | {sel_r} | {xfer_r} |"
            )
        lines.append("")
    return "\n".join(lines)


def render_html_report(report: dict[str, object]) -> str:
    """Render a zero-dependency, XSS-safe HTML5 dashboard for *report*."""
    k = html.escape(str(report.get("k", "?")))
    overall = report.get("overall", {})
    modes = _extract_modes(report)
    domains = _normalize_domains(report)

    ov_cards = ""
    if isinstance(overall, dict):
        metrics: list[tuple[str, str]] = [
            ("Base", _fmt_pct(_get_rate(overall, "base_pass_rate", "base_rate"))),
        ]
        for m in modes:
            metrics.append((m.capitalize(), _fmt_pct(_get_overall_mode_rate(overall, m))))
        sel = _get_rate(overall, "selected_pass_rate", "selected_rate")
        if sel is not None:
            metrics.append(("Selected", _fmt_pct(sel)))
        ov_cards = "".join(
            f'<div class="card"><div class="lbl">{html.escape(lbl)}</div>'
            f'<div class="val">{html.escape(val)}</div></div>'
            for lbl, val in metrics
        )

    mode_ths = "".join(f"<th>{html.escape(m.capitalize())}</th>" for m in modes)
    rows_html = ""
    svg_bars = ""
    y = 16
    for dname, dinfo in domains:
        safe_d = html.escape(dname)
        kept = bool(
            dinfo.get("kept_base")
            or (
                isinstance(dinfo.get("selection"), dict)
                and dinfo["selection"].get("kept_base")
            )
        )
        kept_badge = ' <span class="badge">KEEP_BASE</span>' if kept else ""
        base_val = _get_rate(dinfo, "base_pass_rate", "base_rate")
        inv_val = _get_rate(dinfo, "inv_only_pass_rate", "inv_only_rate", "inv_pass_rate")
        dom_val = _get_rate(dinfo, "dom_only_pass_rate", "dom_only_rate", "dom_pass_rate")
        sel_val = _get_rate(dinfo, "selected_pass_rate", "selected_rate")
        xfer_val = _get_transfer_rate(dinfo)
        mode_tds = "".join(
            f"<td>{html.escape(_fmt_pct(_get_mode_rate(dinfo, m)))}</td>" for m in modes
        )
        rows_html += (
            f"<tr><td><code>{safe_d}</code>{kept_badge}</td>"
            f"<td>{html.escape(_fmt_pct(base_val))}</td>"
            f"<td>{html.escape(_fmt_pct(inv_val))}</td>"
            f"<td>{html.escape(_fmt_pct(dom_val))}</td>"
            f"{mode_tds}"
            f"<td>{html.escape(_fmt_pct(sel_val))}</td>"
            f"<td>{html.escape(_fmt_pct(xfer_val))}</td></tr>"
        )
        base_w = float(base_val or 0.0) * 160 if isinstance(base_val, (int, float)) else 0.0
        comp_val = sel_val if isinstance(sel_val, (int, float)) else _get_mode_rate(dinfo, modes[0])
        sel_w = float(comp_val or 0.0) * 160 if isinstance(comp_val, (int, float)) else 0.0
        svg_bars += (
            f'<text x="4" y="{y + 12}" font-size="11" fill="currentColor">{safe_d}</text>'
            f'<rect x="140" y="{y}" width="{base_w:.1f}" height="8" fill="#94a3b8" rx="2"/>'
            f'<rect x="140" y="{y + 10}" width="{sel_w:.1f}" height="8" fill="#2563eb" rx="2"/>'
        )
        y += 28
    svg_h = max(40, y + 8)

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
<thead><tr><th>Domain</th><th>Base</th><th>INV</th><th>DOM</th>{mode_ths}<th>Selected</th><th>Task-2 Transfer</th></tr></thead>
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
    from . import __version__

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
                        "version": __version__,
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
