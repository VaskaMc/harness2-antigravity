"""Antigravity lifecycle hook guard for the Harness² plugin.

Handles SessionStart and PostToolUse events via camelCase protojson on stdin/stdout.
Always fails open, emits valid JSON on stdout, never prints stray text, and exits 0.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse


def _to_path(raw: str) -> Path | None:
    if not raw or not isinstance(raw, str):
        return None
    if raw.startswith("file://"):
        parsed = urlparse(raw)
        path_str = unquote(parsed.path)
        # Strip leading slash on Windows drive paths like /C:/Users/...
        if len(path_str) >= 3 and path_str[0] == "/" and path_str[2] == ":":
            path_str = path_str[1:]
        return Path(path_str)
    return Path(raw)


def _has_harness2_library(payload: dict) -> bool:
    candidates: list[str] = []
    ws_paths = payload.get("workspacePaths")
    if isinstance(ws_paths, list):
        candidates.extend(p for p in ws_paths if isinstance(p, str))
    cwd = payload.get("cwd")
    if isinstance(cwd, str):
        candidates.append(cwd)

    for raw in candidates:
        p = _to_path(raw)
        if p is not None and (p / ".harness2" / "library").is_dir():
            return True
    return False


def _post_tool_hygiene(payload: dict) -> None:
    """Fast, non-blocking hygiene check on written/edited files."""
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
    if target is None or not target.is_file():
        return
    # Fast size/parse sanity check; non-blocking by design.
    if target.suffix == ".json" and target.stat().st_size <= 262144:
        json.loads(target.read_text(encoding="utf-8"))


def main() -> int:
    try:
        raw_stdin = sys.stdin.read()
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
                                    "Use /harness2-library to query priors and re-verify workspace facts."
                                )
                            }
                        }
                    ]
                }
                sys.stdout.write(json.dumps(out))
                return 0
        elif event == "PostToolUse":
            _post_tool_hygiene(payload)
    except Exception:  # noqa: BLE001, S110 — hooks must fail open without crashing tool loop
        pass

    sys.stdout.write("{}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
