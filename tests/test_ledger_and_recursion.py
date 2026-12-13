"""Tests for thread-safe Ledger (R=4k, P=3k, aux_sessions, caps) and 2-axis recursion."""

from __future__ import annotations

import pytest

from harness2_agy.ledger import BudgetError, Ledger, expected_rollouts, expected_sessions
from harness2_agy.recursion import run_mode, run_parallel, run_sequential
from harness2_agy.spec import BenchPrompts, BenchSpec, ProposerReply, RunView
from harness2_agy.tree import Tree


def _make_spec() -> BenchSpec:
    return BenchSpec(
        name="dummy",
        domain="accounting",
        prompts=BenchPrompts(
            work="Summarize signed transactions.",
            inv_levers="Keep rules concise.",
            dom_levers="Include negative credits.",
            yardstick="Exact net sum.",
        ),
        tasks=({"task_id": "t1"}, {"task_id": "t2"}),
    )


class _DummyAdapter:
    def run(self, task: object, tree: Tree, *, seed: int = 0) -> RunView:
        tid = task["task_id"] if isinstance(task, dict) else str(task)
        return RunView(task_id=tid, prompt="run", output="ok")


class _ValidProposer:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def __call__(
        self, prompt: str, *, stage: str = "", context_dir: object = None
    ) -> ProposerReply:
        self.calls.append(stage)
        return ProposerReply(
            tree={
                "rules/AGENTS.md": (
                    "# Rules\n- When reconciling, load the `reconcile` skill.\n"
                ),
                "skills/reconcile/SKILL.md": (
                    "---\nname: reconcile\ndescription: Reconcile transactions.\n---\n"
                    f"Stage: {stage}\n"
                ),
            },
            input_tokens=10,
            output_tokens=20,
            cost_usd=0.001,
        )


def test_ledger_budget_identity_aux_sessions_and_caps() -> None:
    for k in (1, 2, 3):
        assert expected_rollouts(k) == 4 * k
        assert expected_sessions(k) == 3 * k

    with pytest.raises(ValueError, match="k must be >= 1"):
        Ledger(k=0)

    dup_r = Ledger(k=1)
    dup_r.rollout("r0")
    dup_r.rollout("r0")
    with pytest.raises(BudgetError, match="Duplicate rollout labels"):
        dup_r.assert_identity()

    dup_s = Ledger(k=1)
    for i in range(4):
        dup_s.rollout(f"r{i}")
    dup_s.session("s0")
    dup_s.session("s0")
    with pytest.raises(BudgetError, match="Duplicate session labels"):
        dup_s.assert_identity()

    # Aux sessions (repair/select/reflect) do not inflate P
    ok_ledger = Ledger(k=1)
    for i in range(4):
        ok_ledger.rollout(f"r{i}", tokens=10, cost_usd=0.001)
    for i in range(3):
        ok_ledger.session(f"p{i}", kind="propose", input_tokens=10, output_tokens=5, cost_usd=0.001)
    ok_ledger.session("rep0", kind="repair", input_tokens=5, output_tokens=5, cost_usd=0.001)
    ok_ledger.assert_identity()
    assert ok_ledger.R == 4
    assert ok_ledger.P == 3
    assert ok_ledger.aux_sessions == 1
    assert ok_ledger.total_sessions == 4

    # Hard USD/token caps
    capped = Ledger(k=1, max_usd=0.005)
    with pytest.raises(BudgetError, match="USD budget exceeded"):
        capped.rollout("r0", cost_usd=0.01)


@pytest.mark.parametrize("k", [1, 2, 3])
@pytest.mark.parametrize("mode", ["parallel", "sequential"])
def test_parallel_and_sequential_exact_budget(k: int, mode: str) -> None:
    spec = _make_spec()
    seed = {"rules/AGENTS.md": "# Seed\n"}
    proposer = _ValidProposer()
    res = run_mode(mode, spec, seed, proposer, _DummyAdapter(), k=k)
    assert res.mode == mode
    assert res.k == k
    assert res.ledger.R == 4 * k
    assert res.ledger.P == 3 * k
    assert len(res.finals) == k
    assert len(res.final_runs) == k
    assert any(st.axis == "inv" for st in res.stages)
    assert any(st.axis == "dom" for st in res.stages)


def test_retry_then_recover_and_retry_exhausted_fallback() -> None:
    spec = _make_spec()
    seed = {"rules/AGENTS.md": "# Seed Base\n"}

    class _RecoveringProposer:
        def __init__(self) -> None:
            self.retry_prompts: list[str] = []

        def __call__(
            self, prompt: str, *, stage: str = "", context_dir: object = None
        ) -> ProposerReply:
            if stage.startswith("repair-"):
                self.retry_prompts.append(prompt)
                return ProposerReply(tree={"rules/AGENTS.md": "# Recovered\n"})
            if "compose" in stage or "agg" in stage:
                return ProposerReply(tree={"rules/AGENTS.md": "   "})
            return ProposerReply(tree={"rules/AGENTS.md": "# Draft\n"})

    rec_prop = _RecoveringProposer()
    res_rec = run_sequential(spec, seed, rec_prop, _DummyAdapter(), k=1)
    assert rec_prop.retry_prompts, "Expected repair prompt after validation failure"
    assert "must be non-empty" in rec_prop.retry_prompts[0]
    assert res_rec.tree["rules/AGENTS.md"] == "# Recovered\n"
    assert res_rec.ledger.aux_sessions >= 1

    class _AlwaysInvalidProposer:
        def __call__(
            self, prompt: str, *, stage: str = "", context_dir: object = None
        ) -> ProposerReply:
            return ProposerReply(tree={"rules/AGENTS.md": ""})

    res_fb = run_parallel(spec, seed, _AlwaysInvalidProposer(), _DummyAdapter(), k=1)
    assert res_fb.tree == seed
    assert any(st.fallback_used for st in res_fb.stages)
