"""Tests for ContextTree materialization, anti-leak, and anti-grader-verdict guards (v2.0.0)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from harness2_agy.context import (
    GRADER_VERDICT_MARKERS,
    ContextTree,
    assert_no_grader_verdicts,
    assert_no_leaks,
    assert_tree_has_no_grader_verdicts,
    build,
    mission,
)
from harness2_agy.spec import BenchPrompts, BenchSpec, RunView


def _clean_prompts() -> BenchPrompts:
    return BenchPrompts(
        work="Reconcile signed ledger transactions.",
        inv_levers="Keep rules concise and add deterministic validation scripts.",
        dom_levers="Parse signed amounts and verify debit/credit balance.",
        yardstick="All posted transactions balance to zero net discrepancy.",
        domain_guidance="Handle negative credits as valid entries.",
        selection_checks="Prefer general, minimal, answer-free harnesses.",
    )


def test_bench_prompts_word_boundary_and_self_hosting_safety() -> None:
    # Word-boundary regex rejects exact forbidden words
    for term in ("benchmark", "evaluation", "grader", "rubric", "score"):
        with pytest.raises(ValueError, match="forbidden term"):
            BenchPrompts(
                work=f"Improve the {term} output.",
                inv_levers="Keep rules lean.",
                dom_levers="Check edge cases.",
                yardstick="Verify totals.",
            )

    # Substrings like 'scorecard' or 'underscored' must NOT false-trigger word-boundary check
    p = BenchPrompts(
        work="Preserve underscored_keys in JSON.",
        inv_levers="Keep rules lean.",
        dom_levers="Check edge cases.",
        yardstick="Verify totals.",
    )
    assert "underscored_keys" in p.work

    # Bare 'grader' in self-hosting docs does NOT false-trigger assert_no_grader_verdicts
    assert_no_grader_verdicts("Never expose grader verdicts in context.")


def test_context_tree_build_leak_globs_and_sanitization(tmp_path: Path) -> None:
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    (src_dir / "app.py").write_text("print('ok')\n", encoding="utf-8")
    (src_dir / "expected_answers.json").write_text('{"secret": 42}', encoding="utf-8")

    runs = [
        RunView(
            task_id="../../acct/1",
            prompt="Summarize ledger.csv",
            output='{"net": 100.0}',
            trace="ran scripts/summarize.py",
            error="",
            passed=True,
            tool_calls=2,
            tokens=120,
            latency_s=0.15,
        )
    ]
    ctx = build(
        tmp_path / "ctx",
        tree={"rules/AGENTS.md": "# Rules\nAlways verify totals.\n"},
        runs=runs,
        notes={"obs.md": "Credits were omitted when filtering > 0."},
        source_dir=src_dir,
        leak_globs=("*expected*",),
    )
    assert isinstance(ctx, ContextTree)
    assert "source/app.py" in ctx.layout
    assert "source/expected_answers.json" not in ctx.layout

    run_files = [p for p in ctx.layout if p.startswith("runs/")]
    assert len(run_files) == 1
    payload = json.loads((ctx.root / run_files[0]).read_text(encoding="utf-8"))
    assert "passed" not in payload
    assert payload["task_id"] == "../../acct/1"


def test_assert_no_leaks_canaries_and_verdict_markers(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Context leak detected"):
        assert_no_leaks("secret_token_xyz leaked here", forbidden=["secret_token_xyz"])

    with pytest.raises(ValueError, match="Canary token leak"):
        build(
            tmp_path / "canary_ctx",
            notes={"bad.md": "Contains CANARY_9988"},
            canaries=("CANARY_9988",),
        )

    for marker in GRADER_VERDICT_MARKERS:
        with pytest.raises(ValueError, match="Grader verdict"):
            assert_no_grader_verdicts(f"Note: {marker} was observed")

    with pytest.raises(ValueError, match="Grader verdict"):
        assert_tree_has_no_grader_verdicts({"rules/AGENTS.md": "deterministic_eval_summary: 1.0"})

    with pytest.raises(ValueError, match="Grader verdict"):
        assert_no_grader_verdicts("PASS: all good")

    with pytest.raises(ValueError, match="Grader verdict"):
        build(
            tmp_path / "verdict_ctx",
            runs=[RunView(task_id="t1", prompt="p", output="deterministic_eval_summary: 1.0")],
        )


def test_mission_builds_clean_brief() -> None:
    spec = BenchSpec(name="acct", domain="accounting", prompts=_clean_prompts())
    text = mission(spec, extra="Focus on signed amounts.")
    assert "Domain: accounting (acct)" in text
    assert "Focus on signed amounts." in text
    assert_no_grader_verdicts(text)
