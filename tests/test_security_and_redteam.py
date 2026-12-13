"""Security & red-team tests: traversal, canary leaks, sandbox env scrubbing, timeouts."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from harness2_agy.benchmarks import _exec_script_sandboxed
from harness2_agy.context import build
from harness2_agy.library import Library
from harness2_agy.proposers import scrub_env
from harness2_agy.spec import RunView
from harness2_agy.surface import ANTIGRAVITY_SURFACE
from harness2_agy.tree import check_manifest


def test_library_path_traversal_blocked(tmp_path: Path) -> None:
    lib = Library(tmp_path / "lib")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("keep", encoding="utf-8")

    for bad_id in ("../outside", "..\\outside", "accounting/../../outside"):
        with pytest.raises(ValueError):
            lib.context_dir(bad_id)
        with pytest.raises(ValueError):
            lib.forget(bad_id)

    assert (outside / "secret.txt").is_file()


def test_context_build_traversal_and_canary_tripwire(tmp_path: Path) -> None:
    canary = "CANARY_SECRET_XYZ_987"
    with pytest.raises(ValueError, match="Canary token leak"):
        build(
            tmp_path / "ctx_canary",
            runs=[RunView(task_id="t1", prompt="p", output=f"leaked {canary}")],
            canaries=(canary,),
        )

    # Path traversal in task_id or note name must still stay inside context root
    ctx = build(
        tmp_path / "ctx_safe",
        runs=[RunView(task_id="../../evil", prompt="p", output="ok")],
        notes={"../../evil.md": "note"},
    )
    for rel in ctx.layout:
        assert (ctx.root / rel).resolve().is_relative_to(ctx.root.resolve())


def test_scrub_env_and_sandbox_secret_isolation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "super-secret-gemini-key")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "aws-secret-value")
    monkeypatch.setenv("MY_AUTH_TOKEN", "bearer-secret")

    cleaned = scrub_env()
    assert "GEMINI_API_KEY" not in cleaned
    assert "AWS_SECRET_ACCESS_KEY" not in cleaned
    assert "MY_AUTH_TOKEN" not in cleaned
    assert os.environ["GEMINI_API_KEY"] == "super-secret-gemini-key"

    # Verify sandboxed subprocess cannot read secret env vars
    tree = {
        "scripts/env_probe.py": (
            "import os\n"
            "def probe(payload):\n"
            "    return {\n"
            "        'has_gemini': 'GEMINI_API_KEY' in os.environ,\n"
            "        'has_aws': 'AWS_SECRET_ACCESS_KEY' in os.environ,\n"
            "        'has_auth': 'MY_AUTH_TOKEN' in os.environ,\n"
            "    }\n"
        )
    }
    res = _exec_script_sandboxed(tree, "scripts/env_probe.py", "probe", {})
    assert res == {"has_gemini": False, "has_aws": False, "has_auth": False}


def test_sandbox_infinite_loop_timeout_kill() -> None:
    tree = {
        "scripts/hang.py": (
            "def hang(payload):\n"
            "    while True:\n"
            "        pass\n"
        )
    }
    with pytest.raises(subprocess.TimeoutExpired):
        _exec_script_sandboxed(tree, "scripts/hang.py", "hang", {}, timeout=0.4)


def test_windows_backslash_and_drive_logo_traversal_rejected() -> None:
    for bad_logo in ("assets\\logo.svg", "C:\\assets\\logo.svg", "../logo.svg", "http://x/logo.svg"):
        tree = {
            "plugin.json": json.dumps(
                {"name": "demo", "description": "Demo", "logo": bad_logo}
            )
        }
        errs = check_manifest(tree, ANTIGRAVITY_SURFACE)
        assert errs, f"Expected manifest error for logo {bad_logo!r}"
