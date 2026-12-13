"""Context materialization and anti-leak / anti-grader-verdict guards."""

from __future__ import annotations

import fnmatch
import json
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from .spec import BenchSpec, RunView
from .tree import Tree

GRADER_VERDICT_MARKERS: tuple[str, ...] = (
    "deterministic_eval_summary",
    "deterministic_eval_result",
    "judge_scope_and_deterministic_status",
    "Judge findings on the rendered result",
    '"passed_count"',
    '"pass_rate"',
    '"test_pass_rate"',
    "benchmark_score",
    "evaluation_result",
    "expected_answer",
    "ground_truth",
)

_VERDICT_LINE_RE = re.compile(
    r"^(?:GRADER_)?(?:PASS|FAIL|SCORE)\s*[:=]\s*\S+",
    re.IGNORECASE | re.MULTILINE,
)


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._-")
    if not cleaned or cleaned in (".", ".."):
        return "item"
    return cleaned


def _safe_dest(base: Path, rel: str) -> Path:
    base_res = base.resolve()
    dest = (base_res / rel).resolve()
    if not dest.is_relative_to(base_res):
        raise ValueError(f"Path escapes context root: {rel!r}")
    return dest


def assert_no_leaks(
    text: str,
    forbidden: Iterable[str] = (),
    *,
    canaries: Sequence[str] = (),
) -> None:
    """Raise ValueError if *text* contains forbidden leak terms or canary tokens."""
    lowered = text.lower()
    for term in forbidden:
        if term and term.lower() in lowered:
            raise ValueError(f"Context leak detected: forbidden term {term!r}")
    for canary in canaries:
        if canary and canary in text:
            raise ValueError(f"Canary token leak detected: {canary!r}")


def assert_no_grader_verdicts(
    text: str,
    *,
    canaries: Sequence[str] = (),
) -> None:
    """Raise ValueError if *text* contains structured grader verdict markers or canaries."""
    lowered = text.lower()
    for marker in GRADER_VERDICT_MARKERS:
        if marker.lower() in lowered:
            raise ValueError(f"Grader verdict marker detected: {marker!r}")
    if _VERDICT_LINE_RE.search(text):
        raise ValueError("Grader verdict line pattern detected in text")
    for canary in canaries:
        if canary and canary in text:
            raise ValueError(f"Canary token leak detected: {canary!r}")


def assert_tree_has_no_grader_verdicts(
    tree: Tree,
    *,
    canaries: Sequence[str] = (),
) -> None:
    """Validate that no file path or content in *tree* contains grader verdicts."""
    for path, content in sorted(tree.items()):
        assert_no_grader_verdicts(path, canaries=canaries)
        assert_no_grader_verdicts(content, canaries=canaries)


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
    canaries: Sequence[str] = (),
    source_dir: Path | str | None = None,
    leak_globs: Sequence[str] = (),
) -> ContextTree:
    """Materialize sanitized harness, run, note, and source artifacts under *root*."""
    base = Path(root)
    base.mkdir(parents=True, exist_ok=True)
    files: dict[str, str] = {}

    if tree:
        assert_tree_has_no_grader_verdicts(tree, canaries=canaries)
        for rel, content in sorted(tree.items()):
            assert_no_leaks(content, forbidden, canaries=canaries)
            ctx_rel = f"harness/{rel}"
            dest = _safe_dest(base, ctx_rel)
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
            "exit_code": rv.exit_code,
            "tool_calls": rv.tool_calls,
            "tokens": rv.tokens,
            "cost_usd": rv.cost_usd,
            "latency_s": rv.latency_s,
            "artifacts": rv.artifacts,
        }
        serialized = json.dumps(payload, indent=2, sort_keys=True)
        assert_no_leaks(serialized, forbidden, canaries=canaries)
        assert_no_grader_verdicts(serialized, canaries=canaries)
        safe_tid = _safe_filename(rv.task_id)
        ctx_rel = f"runs/{idx:03d}_{safe_tid}.json"
        dest = _safe_dest(base, ctx_rel)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(serialized, encoding="utf-8")
        files[ctx_rel] = serialized

    if notes:
        for name, content in sorted(notes.items()):
            assert_no_leaks(content, forbidden, canaries=canaries)
            assert_no_grader_verdicts(content, canaries=canaries)
            safe_name = _safe_filename(name)
            ctx_rel = f"notes/{safe_name}"
            dest = _safe_dest(base, ctx_rel)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")
            files[ctx_rel] = content

    if source_dir is not None:
        src_base = Path(source_dir)
        if src_base.exists():
            for p in sorted(src_base.rglob("*")):
                if not p.is_file():
                    continue
                rel = p.relative_to(src_base).as_posix()
                if any(fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(p.name, pat) for pat in leak_globs):
                    continue
                try:
                    content = p.read_text(encoding="utf-8")
                except (UnicodeDecodeError, OSError):
                    continue
                assert_no_leaks(content, forbidden, canaries=canaries)
                assert_no_grader_verdicts(content, canaries=canaries)
                ctx_rel = f"source/{rel}"
                dest = _safe_dest(base, ctx_rel)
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
    assert_no_grader_verdicts(text, canaries=spec.canary_tokens)
    return text
