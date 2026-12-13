"""Parallel and sequential recursive harness-improvement loops."""

from __future__ import annotations

from dataclasses import dataclass, field

from . import prompts
from .context import assert_tree_has_no_grader_verdicts
from .ledger import Ledger
from .spec import BenchSpec, ProposerProtocol, ProposerReply, RunView, TaskAdapter
from .tree import Tree, always_on_bytes, autotrigger, validate


@dataclass(frozen=True)
class Stage:
    """Record of a single recursion stage or branch."""

    index: int
    name: str
    tree: Tree
    runs: list[RunView] = field(default_factory=list)
    candidates: list[Tree] = field(default_factory=list)
    validation_error: str = ""
    fallback_used: bool = False


@dataclass(frozen=True)
class ModeResult:
    """Result of running a recursion mode ('parallel' or 'sequential')."""

    mode: str
    k: int
    tree: Tree
    stages: list[Stage]
    ledger: Ledger


def _pick_task(spec: BenchSpec, idx: int) -> object:
    if spec.tasks:
        return spec.tasks[idx % len(spec.tasks)]
    return {"task_id": f"task-{idx}"}


def _run_rollouts(
    spec: BenchSpec,
    tree: Tree,
    adapter: TaskAdapter,
    ledger: Ledger,
    *,
    prefix: str,
    count: int = 4,
    base_seed: int = 0,
) -> list[RunView]:
    runs: list[RunView] = []
    for j in range(count):
        task = _pick_task(spec, base_seed + j)
        rv = adapter.run(task, tree, seed=base_seed + j)
        ledger.rollout(f"{prefix}:r{j}", note=rv.task_id)
        runs.append(rv)
    return runs


def _validate_with_retry(
    spec: BenchSpec,
    candidate: Tree,
    fallback_tree: Tree,
    proposer: ProposerProtocol,
    runs: list[RunView],
    round_idx: int,
) -> tuple[Tree, str, bool, ProposerReply | None]:
    """Validate *candidate*, retrying once with verbatim error before falling back."""
    try:
        cand = autotrigger(candidate, spec.surface)
        assert_tree_has_no_grader_verdicts(cand)
        validate(cand, spec.surface)
        return cand, "", False, None
    except ValueError as first_err:
        err_msg = str(first_err)
        retry_prompt = prompts.compose_round(
            spec,
            round_idx=round_idx,
            tree=candidate,
            runs=runs,
            validation_error=err_msg,
        )
        retry_reply = proposer(retry_prompt, stage=f"retry-{round_idx}")
        try:
            retried = autotrigger(retry_reply.tree, spec.surface)
            assert_tree_has_no_grader_verdicts(retried)
            validate(retried, spec.surface)
            return retried, "", False, retry_reply
        except ValueError as second_err:
            return dict(fallback_tree), f"{err_msg} | retry failed: {second_err}", True, retry_reply


def run_parallel(
    spec: BenchSpec,
    seed_tree: Tree,
    proposer: ProposerProtocol,
    adapter: TaskAdapter,
    *,
    k: int = 1,
    ledger: Ledger | None = None,
) -> ModeResult:
    """Run *k* parallel branches (4k rollouts, 3k sessions) and synthesize."""
    if k < 1:
        raise ValueError(f"k must be >= 1, got {k}")
    active_ledger = ledger if ledger is not None else Ledger(k=k)
    current = dict(seed_tree)
    stages: list[Stage] = []
    branch_trees: list[Tree] = []
    all_runs: list[RunView] = []

    for b in range(k):
        runs = _run_rollouts(
            spec,
            current,
            adapter,
            active_ledger,
            prefix=f"parallel:b{b}",
            count=4,
            base_seed=b * 4,
        )
        all_runs.extend(runs)

        p1 = prompts.propose(spec, tree=current, runs=runs, stage=f"parallel-propose-{b}")
        r1 = proposer(p1, stage=f"parallel-propose-{b}")
        active_ledger.session(
            f"parallel:b{b}:propose",
            input_tokens=r1.input_tokens,
            output_tokens=r1.output_tokens,
            cost_usd=r1.cost_usd,
        )

        p2 = prompts.compose_round(spec, round_idx=b, tree=r1.tree, runs=runs)
        r2 = proposer(p2, stage=f"parallel-compose-{b}")
        active_ledger.session(
            f"parallel:b{b}:compose",
            input_tokens=r2.input_tokens,
            output_tokens=r2.output_tokens,
            cost_usd=r2.cost_usd,
        )

        valid_tree, err_msg, fb_used, _ = _validate_with_retry(
            spec, r2.tree, current, proposer, runs, b
        )
        active_ledger.record_always_on_delta(
            f"parallel:b{b}",
            always_on_bytes(valid_tree, spec.surface) - always_on_bytes(current, spec.surface),
        )
        branch_trees.append(valid_tree)
        stages.append(
            Stage(
                index=b,
                name=f"parallel-branch-{b}",
                tree=valid_tree,
                runs=runs,
                candidates=[r1.tree, r2.tree],
                validation_error=err_msg,
                fallback_used=fb_used,
            )
        )

    final_tree = current
    for b in range(k):
        agg_prompt = prompts.aggregate(
            spec,
            candidates=branch_trees,
            runs=all_runs,
            extra=f"Aggregation pass {b + 1}/{k}.",
        )
        agg_reply = proposer(agg_prompt, stage=f"parallel-agg-{b}")
        active_ledger.session(
            f"parallel:agg:{b}",
            input_tokens=agg_reply.input_tokens,
            output_tokens=agg_reply.output_tokens,
            cost_usd=agg_reply.cost_usd,
        )
        valid_agg, _, fb_used, _ = _validate_with_retry(
            spec, agg_reply.tree, final_tree, proposer, all_runs, k + b
        )
        if not fb_used:
            final_tree = valid_agg

    active_ledger.assert_identity()
    return ModeResult(mode="parallel", k=k, tree=final_tree, stages=stages, ledger=active_ledger)


def run_sequential(
    spec: BenchSpec,
    seed_tree: Tree,
    proposer: ProposerProtocol,
    adapter: TaskAdapter,
    *,
    k: int = 1,
    ledger: Ledger | None = None,
) -> ModeResult:
    """Run *k* sequential improvement rounds (4k rollouts, 3k sessions)."""
    if k < 1:
        raise ValueError(f"k must be >= 1, got {k}")
    active_ledger = ledger if ledger is not None else Ledger(k=k)
    current = dict(seed_tree)
    stages: list[Stage] = []

    for r in range(k):
        runs = _run_rollouts(
            spec,
            current,
            adapter,
            active_ledger,
            prefix=f"seq:r{r}",
            count=4,
            base_seed=r * 4,
        )

        p1 = prompts.propose(spec, tree=current, runs=runs, stage=f"seq-propose-{r}")
        r1 = proposer(p1, stage=f"seq-propose-{r}")
        active_ledger.session(
            f"seq:r{r}:propose",
            input_tokens=r1.input_tokens,
            output_tokens=r1.output_tokens,
            cost_usd=r1.cost_usd,
        )

        p2 = prompts.compose_round(spec, round_idx=r, tree=r1.tree, runs=runs)
        r2 = proposer(p2, stage=f"seq-compose-{r}")
        active_ledger.session(
            f"seq:r{r}:compose",
            input_tokens=r2.input_tokens,
            output_tokens=r2.output_tokens,
            cost_usd=r2.cost_usd,
        )

        p3 = prompts.aggregate(
            spec,
            candidates=[current, r1.tree, r2.tree],
            runs=runs,
            extra=f"Sequential synthesis round {r}.",
        )
        r3 = proposer(p3, stage=f"seq-synth-{r}")
        active_ledger.session(
            f"seq:r{r}:synth",
            input_tokens=r3.input_tokens,
            output_tokens=r3.output_tokens,
            cost_usd=r3.cost_usd,
        )

        next_tree, err_msg, fb_used, _ = _validate_with_retry(
            spec, r3.tree, current, proposer, runs, r
        )
        active_ledger.record_always_on_delta(
            f"seq:r{r}",
            always_on_bytes(next_tree, spec.surface) - always_on_bytes(current, spec.surface),
        )
        current = next_tree
        stages.append(
            Stage(
                index=r,
                name=f"sequential-round-{r}",
                tree=current,
                runs=runs,
                candidates=[r1.tree, r2.tree, r3.tree],
                validation_error=err_msg,
                fallback_used=fb_used,
            )
        )

    active_ledger.assert_identity()
    return ModeResult(mode="sequential", k=k, tree=current, stages=stages, ledger=active_ledger)


def run_mode(
    mode: str,
    spec: BenchSpec,
    seed_tree: Tree,
    proposer: ProposerProtocol,
    adapter: TaskAdapter,
    *,
    k: int = 1,
    ledger: Ledger | None = None,
) -> ModeResult:
    """Dispatch to *run_parallel* or *run_sequential* based on *mode*."""
    normalized = mode.strip().lower()
    if normalized == "parallel":
        return run_parallel(spec, seed_tree, proposer, adapter, k=k, ledger=ledger)
    if normalized == "sequential":
        return run_sequential(spec, seed_tree, proposer, adapter, k=k, ledger=ledger)
    raise ValueError(f"Unknown recursion mode {mode!r}; expected 'parallel' or 'sequential'")
