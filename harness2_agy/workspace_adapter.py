"""Isolated workspace command adapter and harness application helpers."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path

from .proposers import scrub_env
from .spec import RunView
from .surface import ANTIGRAVITY_SURFACE, SurfaceSpec
from .tree import Tree, diff_summary, read_tree, validate, write_tree

_BASE_IGNORE_PATTERNS = (
    ".git",
    ".venv",
    "__pycache__",
    ".harness2",
    "node_modules",
    ".pytest_cache",
    ".ruff_cache",
    "dist",
    "build",
    ".mypy_cache",
    ".tox",
    "*.egg-info",
)


class WorkspaceCommandAdapter:
    """TaskAdapter that snapshots *workspace* into a temp dir and runs *test_cmd*."""

    def __init__(
        self,
        workspace: Path | str,
        test_cmd: str | Sequence[str],
        *,
        domain: str = "workspace",
        surface: SurfaceSpec = ANTIGRAVITY_SURFACE,
        timeout: float = 60.0,
        extra_ignore: Sequence[str] = (),
    ) -> None:
        self.workspace = Path(workspace)
        self.test_cmd = (
            shlex.split(test_cmd, posix=(os.name != "nt"))
            if isinstance(test_cmd, str)
            else list(test_cmd)
        )
        self.domain = domain
        self.surface = surface
        self.timeout = timeout
        self.extra_ignore = tuple(extra_ignore)

    def run(self, task: object, tree: Tree, *, seed: int = 0) -> RunView:
        """Overlay *tree* onto an isolated snapshot of *workspace* and execute *test_cmd*."""
        task_id = (
            str(task.get("task_id", f"ws-{seed}"))
            if isinstance(task, dict)
            else f"ws-{seed}"
        )
        prompt_str = (
            str(task.get("prompt", self.domain))
            if isinstance(task, dict)
            else str(task)
        )
        ignore_fn = shutil.ignore_patterns(*_BASE_IGNORE_PATTERNS, *self.extra_ignore)
        t0 = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="harness2_ws_") as tmp:
            tmp_root = Path(tmp) / "ws"
            if self.workspace.exists():
                shutil.copytree(self.workspace, tmp_root, ignore=ignore_fn)
            else:
                tmp_root.mkdir(parents=True, exist_ok=True)
            write_tree(tree, tmp_root, self.surface)

            try:
                proc = subprocess.run(
                    self.test_cmd,
                    cwd=tmp_root,
                    env=scrub_env(),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=self.timeout,
                    check=False,
                )
                elapsed = time.monotonic() - t0
                err = proc.stderr.strip() if proc.returncode != 0 else ""
                return RunView(
                    task_id=task_id,
                    prompt=prompt_str,
                    output=proc.stdout,
                    trace=proc.stderr,
                    error=err,
                    exit_code=proc.returncode,
                    latency_s=elapsed,
                )
            except subprocess.TimeoutExpired as exc:
                elapsed = time.monotonic() - t0
                out = exc.stdout if isinstance(exc.stdout, str) else ""
                return RunView(
                    task_id=task_id,
                    prompt=prompt_str,
                    output=out,
                    trace="",
                    error=f"Command timed out after {self.timeout}s",
                    exit_code=124,
                    latency_s=elapsed,
                )


def apply_harness(
    workspace: Path | str,
    tree: Tree,
    *,
    surface: SurfaceSpec = ANTIGRAVITY_SURFACE,
) -> dict[str, object]:
    """Validate and write *tree* to *workspace*, returning a diff summary."""
    ws = Path(workspace)
    before = read_tree(ws, surface)
    validate(tree, surface)
    written = write_tree(tree, ws, surface)
    return {
        "surface": surface.name,
        "written": [str(p) for p in written],
        "diff_summary": diff_summary(before, tree),
    }
