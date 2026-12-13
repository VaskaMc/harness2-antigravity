"""Tests for ContextTree materialization, anti-leak, and anti-grader-verdict guards."""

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


def test_bench_prompts_rejects_forbidden_terms() -> None:
    for term in ("benchmark", "evaluation", "grader", "rubric", "score"):
        with pytest.raises(ValueError, match="forbidden term"):
            BenchPrompts(
                work=f"Improve the {term} output.",
                inv_levers="Keep rules lean.",
                dom_levers="Check edge cases.",
                yardstick="Verify totals.",
            )

        with pytest.raises(ValueError, match="forbidden term"):
            BenchPrompts(
                work="Clean work",
                inv_levers="Clean levers",
                dom_levers="Clean dom",
                yardstick="Clean yardstick",
                selection_checks=f"Check {term} carefully",
            )


def test_context_tree_build_and_layout(tmp_path: Path) -> None:
    runs = [
        RunView(
            task_id="acct-1",
            prompt="Summarize ledger.csv",
            output='{"net": 100.0}',
            trace="ran scripts/summarize.py",
            error="",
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
    )
    assert isinstance(ctx, ContextTree)
    assert ctx.layout == [
        "harness/rules/AGENTS.md",
        "notes/obs.md",
        "runs/000_acct-1.json",
    ]
    payload = json.loads((ctx.root / "runs/000_acct-1.json").read_text(encoding="utf-8"))
    assert payload["task_id"] == "acct-1"
    assert "passed" not in payload


def test_assert_no_leaks_and_grader_verdict_markers(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Context leak detected"):
        assert_no_leaks("secret_token_xyz leaked here", forbidden=["secret_token_xyz"])

    with pytest.raises(ValueError, match="Context leak detected"):
        build(
            tmp_path / "leak_ctx",
            notes={"bad.md": "Contains SECRET_ANSWER_42"},
            forbidden=["secret_answer_42"],
        )

    for marker in GRADER_VERDICT_MARKERS:
        with pytest.raises(ValueError, match="Grader verdict"):
            assert_no_grader_verdicts(f"Note: {marker} was observed")

    with pytest.raises(ValueError, match="Grader verdict"):
        assert_tree_has_no_grader_verdicts({"rules/AGENTS.md": "grader says fail"})

    with pytest.raises(ValueError, match="Grader verdict"):
        build(
            tmp_path / "verdict_ctx",
            runs=[RunView(task_id="t1", prompt="p", output="PASS: all good")],
        )


def test_mission_builds_clean_brief() -> None:
    spec = BenchSpec(name="acct", domain="accounting", prompts=_clean_prompts())
    text = mission(spec, extra="Focus on signed amounts.")
    assert "Domain: accounting (acct)" in text
    assert "Focus on signed amounts." in text
    assert_no_grader_verdicts(text)
