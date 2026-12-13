"""Tests for Antigravity hooks (scripts/hook_guard.py) and repo dogfood validation (v2.0.0)."""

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
        encoding="utf-8",
        capture_output=True,
        cwd=str(cwd),
        timeout=10,
        check=False,
    )


def test_hook_guard_session_start_without_and_with_library(tmp_path: Path) -> None:
    payload = json.dumps(
        {
            "hookEventName": "SessionStart",
            "workspacePaths": [f"file:///{tmp_path.as_posix().lstrip('/')}"],
        }
    )

    res_empty = _run_hook(payload, tmp_path)
    assert res_empty.returncode == 0
    assert json.loads(res_empty.stdout) == {}

    lib_dir = tmp_path / ".harness2" / "library"
    lib_dir.mkdir(parents=True)
    (lib_dir / "index.json").write_text("[]", encoding="utf-8")

    res_lib = _run_hook(payload, tmp_path)
    assert res_lib.returncode == 0
    data = json.loads(res_lib.stdout)
    assert "injectSteps" in data
    msg = data["injectSteps"][0]["systemMessage"]["systemMessage"]
    assert ".harness2/library" in msg


def test_hook_guard_post_tool_use_to_pre_invocation_hygiene_and_fail_open(tmp_path: Path) -> None:
    # Write a broken plugin.json and trigger PostToolUse
    bad_plugin = tmp_path / "plugin.json"
    bad_plugin.write_text("{broken json", encoding="utf-8")

    post_payload = json.dumps(
        {
            "hookEventName": "PostToolUse",
            "toolName": "write_file",
            "workspacePaths": [str(tmp_path)],
            "toolCall": {"args": {"TargetFile": str(bad_plugin)}},
        }
    )
    res_post = _run_hook(post_payload, tmp_path)
    assert res_post.returncode == 0
    assert json.loads(res_post.stdout) == {}
    pending = tmp_path / ".harness2" / "pending_hygiene.json"
    assert pending.is_file()

    # PreInvocation consumes pending_hygiene.json and emits systemMessage
    pre_payload = json.dumps(
        {
            "hookEventName": "PreInvocation",
            "invocationNum": 1,
            "workspacePaths": [str(tmp_path)],
        }
    )
    res_pre = _run_hook(pre_payload, tmp_path)
    assert res_pre.returncode == 0
    pre_data = json.loads(res_pre.stdout)
    assert "injectSteps" in pre_data
    assert not pending.exists()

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
