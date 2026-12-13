"""Tests for Antigravity hooks (scripts/hook_guard.py) and repo dogfood validation."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from harness2_agy.surface import ANTIGRAVITY_SURFACE
from harness2_agy.tree import read_tree, validate

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOK_SCRIPT = REPO_ROOT / "scripts" / "hook_guard.py"


def _run_hook(payload: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(HOOK_SCRIPT)],
        input=payload,
        text=True,
        capture_output=True,
        cwd=str(cwd),
        timeout=10,
        check=False,
    )


def test_hook_guard_session_start_without_and_with_library(tmp_path: Path) -> None:
    payload = json.dumps({"hookEventName": "SessionStart", "workspacePaths": [str(tmp_path)], "cwd": str(tmp_path)})

    # Without .harness2/library -> empty JSON object {}
    res_empty = _run_hook(payload, tmp_path)
    assert res_empty.returncode == 0
    assert json.loads(res_empty.stdout) == {}

    # With .harness2/library -> injectSteps systemMessage
    (tmp_path / ".harness2" / "library").mkdir(parents=True)
    res_lib = _run_hook(payload, tmp_path)
    assert res_lib.returncode == 0
    data = json.loads(res_lib.stdout)
    assert "injectSteps" in data
    assert isinstance(data["injectSteps"], list) and len(data["injectSteps"]) >= 1
    msg = data["injectSteps"][0]["systemMessage"]["systemMessage"]
    assert ".harness2/library" in msg


def test_hook_guard_post_tool_use_and_malformed_stdin_fail_open(tmp_path: Path) -> None:
    post_payload = json.dumps(
        {
            "hookEventName": "PostToolUse",
            "toolName": "write_file",
            "toolInput": {"Path": str(tmp_path / "rules" / "AGENTS.md")},
        }
    )
    res_post = _run_hook(post_payload, tmp_path)
    assert res_post.returncode == 0
    assert isinstance(json.loads(res_post.stdout), dict)

    # Malformed stdin must fail-open with exit 0 and valid JSON {}
    res_bad = _run_hook("{not valid json", tmp_path)
    assert res_bad.returncode == 0
    assert json.loads(res_bad.stdout) == {}


def test_dogfood_validate_repo_root() -> None:
    tree = read_tree(REPO_ROOT, ANTIGRAVITY_SURFACE)
    census = validate(tree, ANTIGRAVITY_SURFACE)
    assert census["surface"] == "antigravity"
    assert census["has_manifest"] is True
    assert census["has_hooks"] is True
    assert set(census["skills"]) == {
        "harness2",
        "harness2-audit",
        "harness2-benchmark",
        "harness2-library",
    }
    assert set(census["subagents"]) == {
        "harness2-composer",
        "harness2-dom-editor",
        "harness2-inv-editor",
        "harness2-selector",
    }
