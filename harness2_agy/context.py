"""Context materialization and anti-leak / anti-grader-verdict guards."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from .spec import BenchSpec, RunView
from .tree import Tree

GRADER_VERDICT_MARKERS: tuple[str, ...] = (
    "grader",
    "rubric",
    "benchmark_score",
    "evaluation_result",
    "expected_answer",
    "ground_truth",
    "verdict:",
    "score=",
    "pass/fail",
)

_VERDICT_LINE_RE = re.compile(
    r"(?:^|\b)(?:PASS|FAIL)\s*[:=]\s*|\b(?:grader|rubric|ground_truth|expected_answer|benchmark_score)\b",
    re.IGNORECASE,
)


def assert_no_leaks(text: str, forbidden: Iterable[str] = ()) -> None:
    """Raise ValueError if *text* contains any forbidden leak strings."""
    lowered = text.lower()
    for term in forbidden:
        if term and term.lower() in lowered:
            raise ValueError(f"Context leak detected: forbidden term {term!r}")


def assert_no_grader_verdicts(text: str) -> None:
    """Raise ValueError if *text* contains grader verdict or rubric markers."""
    lowered = text.lower()
    for marker in GRADER_VERDICT_MARKERS:
        if marker.lower() in lowered:
            raise ValueError(f"Grader verdict marker detected: {marker!r}")
    if _VERDICT_LINE_RE.search(text):
        raise ValueError("Grader verdict pattern detected in text")


def assert_tree_has_no_grader_verdicts(tree: Tree) -> None:
    """Validate that no file path or content in *tree* contains grader verdicts."""
    for path, content in sorted(tree.items()):
        assert_no_grader_verdicts(path)
        assert_no_grader_verdicts(content)


@dataclass(frozen=True)
class ContextTree:
    """Materialized context directory and its relative file map."""

    root: Path
    files: dict[str, str]

    @property
    def layout(self) -> list[str]:
        """Return sorted relative file paths in the context tree."""
        return sorted(self.files)


def build(
    root: Path | str,
    *,
    tree: Tree | None = None,
    runs: Iterable[RunView] = (),
    notes: dict[str, str] | None = None,
    forbidden: Iterable[str] = (),
) -> ContextTree:
    """Materialize sanitized harness, run, and note artifacts under *root*."""
    base = Path(root)
    base.mkdir(parents=True, exist_ok=True)
    files: dict[str, str] = {}

    if tree:
        assert_tree_has_no_grader_verdicts(tree)
        for rel, content in sorted(tree.items()):
            assert_no_leaks(content, forbidden)
            ctx_rel = f"harness/{rel}"
            dest = base / ctx_rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")
            files[ctx_rel] = content

    for idx, rv in enumerate(runs):
        payload = {
            "task_id": rv.task_id,
            "prompt": rv.prompt,
            "output": rv.output,
            "trace": rv.trace,
            "error": rv.error,
            "tool_calls": rv.tool_calls,
            "tokens": rv.tokens,
            "latency_s": rv.latency_s,
        }
        serialized = json.dumps(payload, indent=2, sort_keys=True)
        assert_no_leaks(serialized, forbidden)
        assert_no_grader_verdicts(serialized)
        ctx_rel = f"runs/{idx:03d}_{rv.task_id}.json"
        dest = base / ctx_rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(serialized, encoding="utf-8")
        files[ctx_rel] = serialized

    if notes:
        for name, content in sorted(notes.items()):
            assert_no_leaks(content, forbidden)
            assert_no_grader_verdicts(content)
            ctx_rel = f"notes/{name}"
            dest = base / ctx_rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")
            files[ctx_rel] = content

    return ContextTree(root=base, files=files)


def mission(spec: BenchSpec, *, extra: str = "") -> str:
    """Build a sanitized mission brief from *spec.prompts*."""
    parts = [
        f"Domain: {spec.domain} ({spec.name})",
        f"Work:\n{spec.prompts.work}",
        f"Invariant Levers:\n{spec.prompts.inv_levers}",
        f"Domain Levers:\n{spec.prompts.dom_levers}",
        f"Yardstick:\n{spec.prompts.yardstick}",
    ]
    if spec.prompts.domain_guidance:
        parts.append(f"Domain Guidance:\n{spec.prompts.domain_guidance}")
    if extra:
        parts.append(extra)
    text = "\n\n".join(parts)
    assert_no_grader_verdicts(text)
    return text
