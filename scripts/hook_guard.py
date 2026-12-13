"""Antigravity lifecycle hook guard for the Harness² plugin (v2.0.0).

Handles SessionStart, PreInvocation, and PostToolUse events via UTF-8 camelCase
protojson on stdin/stdout. Always fails open, emits valid JSON on stdout, never
prints stray text, and exits 0.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse

_ALWAYS_ON_MAX_BYTES = 24_000

_VERDICT_PATTERNS = (
    re.compile("deterministic_" + "eval_summary"),
    re.compile("deterministic_" + "eval_result"),
    re.compile("judge_scope_" + "and_deterministic_status"),
    re.compile("Judge findings " + "on the rendered result"),
    re.compile(r'"(?:' + "passed_" + "count|" + "pass_" + "rate|" + "test_pass_" + r'rate)"'),
    re.compile(r"^(?:GRADER_)?(?:PASS|FAIL|SCORE)\s*[:=]\s*\S+", re.MULTILINE),
)

_HARNESS_FILENAMES = {
    "plugin.json",
    "hooks.json",
    "mcp_config.json",
    "AGENTS.md",
    "SKILL.md",
}


def _to_path(raw: str) -> Path | None:
    """Convert a filesystem path or file:// URI (including Windows 2-slash & UNC) to Path."""
    if not raw or not isinstance(raw, str):
        return None
    if raw.startswith("file://"):
        parsed = urlparse(raw)
        netloc = unquote(parsed.netloc or "")
        path_str = unquote(parsed.path or "")
        # Handle file://C:/Users/... (drive letter parsed as netloc)
        if netloc and len(netloc) == 2 and netloc[1] == ":":
            return Path(f"{netloc}{path_str}")
        # Handle UNC path file://server/share/path
        if netloc and netloc.lower() != "localhost":
            win_path = path_str.replace("/", "\\")
            return Path(f"\\\\{netloc}{win_path}")
        # Handle file:///C:/Users/...
        if len(path_str) >= 3 and path_str[0] == "/" and path_str[2] == ":":
            path_str = path_str[1:]
        return Path(path_str)
    return Path(raw)


def _workspace_roots(payload: dict) -> list[Path]:
    roots: list[Path] = []
    ws_paths = payload.get("workspacePaths")
    if isinstance(ws_paths, list):
        for raw in ws_paths:
            p = _to_path(raw)
            if p is not None:
                roots.append(p)
    cwd = payload.get("cwd")
    if isinstance(cwd, str):
        p = _to_path(cwd)
        if p is not None and p not in roots:
            roots.append(p)
    return roots


def _has_harness2_library(payload: dict) -> bool:
    for root in _workspace_roots(payload):
        lib = root / ".harness2" / "library"
        if (lib / "INDEX.md").is_file() or (lib / "index.json").is_file() or lib.is_dir():
            return True
    return False


def _is_harness_file(target: Path) -> bool:
    if target.name in _HARNESS_FILENAMES:
        return True
    parts = [p.lower() for p in target.parts]
    if "agents" in parts and target.suffix == ".md":
        return True
    return "scripts" in parts and target.suffix == ".py"


def _check_file_hygiene(target: Path) -> list[str]:
    findings: list[str] = []
    if not target.is_file():
        return findings
    try:
        raw_bytes = target.read_bytes()
    except OSError:
        return findings

    if target.name == "AGENTS.md" and len(raw_bytes) > _ALWAYS_ON_MAX_BYTES:
        findings.append(f"{target.name} exceeds 24KB always-on cap ({len(raw_bytes)}B)")

    text = raw_bytes.decode("utf-8", errors="replace")

    if target.suffix == ".json":
        try:
            json.loads(text)
        except json.JSONDecodeError as exc:
            findings.append(f"{target.name} invalid JSON: {exc.msg}")
    elif target.suffix == ".py":
        try:
            compile(text, str(target), "exec")
        except SyntaxError as exc:
            findings.append(f"{target.name} syntax error at line {exc.lineno}: {exc.msg}")

    for pat in _VERDICT_PATTERNS:
        if pat.search(text):
            findings.append(f"{target.name} contains grader verdict marker ({pat.pattern})")
            break

    return findings


def _pending_file(payload: dict) -> Path | None:
    roots = _workspace_roots(payload)
    if not roots:
        return None
    return roots[0] / ".harness2" / "pending_hygiene.json"


def _handle_post_tool_use(payload: dict) -> None:
    tool_call = payload.get("toolCall")
    if not isinstance(tool_call, dict):
        return
    args = tool_call.get("args")
    if not isinstance(args, dict):
        return
    raw_path = args.get("Path") or args.get("TargetFile") or args.get("path")
    if not isinstance(raw_path, str) or not raw_path:
        return
    target = _to_path(raw_path)
    if target is None or not _is_harness_file(target):
        return

    findings = _check_file_hygiene(target)
    if not findings:
        return

    pending = _pending_file(payload)
    if pending is None:
        return
    pending.parent.mkdir(parents=True, exist_ok=True)
    existing: list[str] = []
    if pending.is_file():
        try:
            loaded = json.loads(pending.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                existing = [str(x) for x in loaded]
        except Exception:  # noqa: BLE001 — ignore corrupt pending state
            existing = []
    merged = existing + [f for f in findings if f not in existing]
    pending.write_text(json.dumps(merged), encoding="utf-8")


def _handle_pre_invocation(payload: dict) -> dict | None:
    pending = _pending_file(payload)
    inv_num = payload.get("invocationNum", 0)
    has_pending = pending is not None and pending.is_file()
    if inv_num != 0 and not has_pending:
        return None
    if not has_pending or pending is None:
        return None

    try:
        loaded = json.loads(pending.read_text(encoding="utf-8"))
        pending.unlink(missing_ok=True)
    except Exception:  # noqa: BLE001 — fail open if pending file unreadable
        return None

    if not isinstance(loaded, list) or not loaded:
        return None
    summary = "; ".join(str(x) for x in loaded[:3])
    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": f"Harness² hygiene warning: {summary}"
                }
            }
        ]
    }


def main() -> int:
    try:
        raw_stdin = sys.stdin.buffer.read().decode("utf-8", errors="replace")
        if not raw_stdin.strip():
            sys.stdout.write("{}")
            return 0
        payload = json.loads(raw_stdin)
        if not isinstance(payload, dict):
            sys.stdout.write("{}")
            return 0
    except Exception:  # noqa: BLE001 — hooks must fail open on malformed stdin
        sys.stdout.write("{}")
        return 0

    event = payload.get("hookEventName", "")
    try:
        if event == "SessionStart":
            if _has_harness2_library(payload):
                out = {
                    "injectSteps": [
                        {
                            "systemMessage": {
                                "systemMessage": (
                                    "Harness² Experience Library detected (.harness2/library). "
                                    "Query priors via /harness2-library and re-verify workspace facts."
                                )
                            }
                        }
                    ]
                }
                sys.stdout.write(json.dumps(out))
                return 0
        elif event == "PreInvocation":
            out = _handle_pre_invocation(payload)
            if out is not None:
                sys.stdout.write(json.dumps(out))
                return 0
        elif event == "PostToolUse":
            _handle_post_tool_use(payload)
    except Exception:  # noqa: BLE001, S110 — hooks must fail open without crashing tool loop
        pass

    sys.stdout.write("{}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
