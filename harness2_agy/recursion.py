"""Two-axis Propose-Probe-Compose parallel and sequential recursion loops."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from . import context, prompts
from .context import assert_tree_has_no_grader_verdicts
from .ledger import Ledger
from .library import Library
from .spec import BenchSpec, ProposerProtocol, ProposerReply, RunView, TaskAdapter
from .tree import Tree, always_on_bytes, autotrigger, validate


@dataclass(frozen=True)
class Stage:
    """Record of a single recursion stage, axis proposal, or composition."""

    index: int
    name: str
    tree: Tree
    axis: str = ""
    runs: list[RunView] = field(default_factory=list)
    probe_runs: list[RunView] = field(default_factory=list)
    candidates: list[Tree] = field(default_factory=list)
    validation_error: str = ""
    fallback_used: bool = False
    repair_attempts: int = 0


@dataclass(frozen=True)
class ModeResult:
    """Result of running a recursion mode ('parallel' or 'sequential')."""

    mode: str
    k: int
    tree: Tree
    stages: list[Stage]
    ledger: Ledger
    finals: list[Tree] = field(default_factory=list)
    final_runs: list[list[RunView]] = field(default_factory=list)


def _pick_task(spec: BenchSpec, idx: int) -> object:
    if spec.tasks:
        return spec.tasks[idx % len(spec.tasks)]
    return {"task_id": f"task-{idx}"}


def _validate_with_retry(
    spec: BenchSpec,
    candidate: Tree,
    fallback_tree: Tree,
    proposer: ProposerProtocol,
    runs: list[RunView],
    round_idx: int,
    ledger: Ledger,
    repair_label: str,
    context_dir: Path | None = None,
) -> tuple[Tree, str, bool, int]:
    """Validate *candidate*, retrying once with verbatim error (recorded as 'repair')."""
    try:
        cand = autotrigger(candidate, spec.surface)
        assert_tree_has_no_grader_verdicts(cand, canaries=spec.canary_tokens)
        validate(cand, spec.surface)
        return cand, "", False, 0
    except ValueError as first_err:
        err_msg = str(first_err)
        retry_prompt = prompts.compose_round(
            spec,
            round_idx=round_idx,
            tree=candidate,
            runs=runs,
            base_tree=fallback_tree,
            validation_error=err_msg,
        )
        retry_reply: ProposerReply = proposer(
            retry_prompt, stage=f"repair-{round_idx}", context_dir=context_dir
        )
        ledger.session(
            repair_label,
            kind="repair",
            input_tokens=retry_reply.input_tokens,
            output_tokens=retry_reply.output_tokens,
            cost_usd=retry_reply.cost_usd,
        )
        try:
            retried = autotrigger(retry_reply.tree, spec.surface)
            assert_tree_has_no_grader_verdicts(retried, canaries=spec.canary_tokens)
            validate(retried, spec.surface)
            return retried, "", False, 1
        except ValueError as second_err:
            return (
                dict(fallback_tree),
                f"{err_msg} | retry failed: {second_err}",
                True,
                1,
            )


def _build_ctx(
    work_dir: Path | str | None,
    subdir: str,
    spec: BenchSpec,
    tree: Tree,
    runs: list[RunView],
) -> Path | None:
    if work_dir is None:
        return None
    ctx = context.build(
        Path(work_dir) / subdir,
        tree=tree,
        runs=runs,
        canaries=spec.canary_tokens,
        leak_globs=spec.leak_globs,
    )
    return ctx.root


def _probe_many(
    items: list[tuple[str, object, Tree, int]],
    adapter: TaskAdapter,
    ledger: Ledger,
    max_workers: int,
) -> list[RunView]:
    """Probe (label, task, tree, seed) items, recording ledger in canonical order."""
    if max_workers > 1 and len(items) > 1:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futs = [
                pool.submit(adapter.run, task, tree, seed=seed)
                for _, task, tree, seed in items
            ]
            results = [f.result() for f in futs]
    else:
        results = [
            adapter.run(task, tree, seed=seed)
            for _, task, tree, seed in items
        ]

    for (label, _, _, _), rv in zip(items, results, strict=True):
        ledger.rollout(label, tokens=rv.tokens, cost_usd=rv.cost_usd, note=rv.task_id)
    return results


def run_parallel(
    spec: BenchSpec,
    seed_tree: Tree,
    proposer: ProposerProtocol,
    adapter: TaskAdapter,
    *,
    k: int = 1,
    ledger: Ledger | None = None,
    library: Library | None = None,
    work_dir: Path | str | None = None,
    max_workers: int = 1,
) -> ModeResult:
    """Run 2-axis Propose-Probe-Compose in parallel (R=4k rollouts, P=3k sessions)."""
    if k < 1:
        raise ValueError(f"k must be >= 1, got {k}")
    active_ledger = ledger if ledger is not None else Ledger(k=k)
    current = dict(seed_tree)
    stages: list[Stage] = []

    base_items = [
        (f"parallel:base:{i}", _pick_task(spec, i), current, i)
        for i in range(k)
    ]
    base_runs = _probe_many(base_items, adapter, active_ledger, max_workers)

    priors: list[dict[str, object]] = []
    if library is not None:
        priors = library.query(spec.prompts.work, top_k=3, domain=spec.domain)

    axis_candidates: list[tuple[str, int, Tree, list[RunView]]] = []
    probe_items: list[tuple[str, object, Tree, int]] = []
    probe_meta: list[tuple[str, int, Tree, str, bool, int]] = []

    for i in range(k):
        for axis in ("inv", "dom"):
            ctx_dir = _build_ctx(work_dir, f"parallel_{axis}_{i}", spec, current, base_runs)
            prompt = prompts.propose(
                spec,
                tree=current,
                runs=base_runs,
                axis=axis,
                stage=f"parallel-{axis}-{i}",
                library_priors=priors if axis == "dom" else (),
            )
            reply = proposer(prompt, stage=f"parallel-{axis}-{i}", context_dir=ctx_dir)
            active_ledger.session(
                f"parallel:{axis}:{i}",
                kind="propose",
                input_tokens=reply.input_tokens,
                output_tokens=reply.output_tokens,
                cost_usd=reply.cost_usd,
            )
            valid_tree, err_msg, fb_used, repairs = _validate_with_retry(
                spec,
                reply.tree,
                current,
                proposer,
                base_runs,
                i,
                active_ledger,
                f"parallel:{axis}:{i}:repair",
                context_dir=ctx_dir,
            )
            active_ledger.record_always_on_delta(
                f"parallel:{axis}:{i}",
                always_on_bytes(valid_tree, spec.surface)
                - always_on_bytes(current, spec.surface),
            )
            probe_items.append(
                (f"parallel:probe:{axis}:{i}", _pick_task(spec, i), valid_tree, 100 + i)
            )
            probe_meta.append((axis, i, valid_tree, err_msg, fb_used, repairs))

    probed = _probe_many(probe_items, adapter, active_ledger, max_workers)
    for (axis, i, valid_tree, err_msg, fb_used, repairs), prv in zip(
        probe_meta, probed, strict=True
    ):
        axis_candidates.append((axis, i, valid_tree, [prv]))
        stages.append(
            Stage(
                index=len(stages),
                name=f"parallel-{axis}-{i}",
                axis=axis,
                tree=valid_tree,
                runs=base_runs,
                probe_runs=[prv],
                candidates=[valid_tree],
                validation_error=err_msg,
                fallback_used=fb_used,
                repair_attempts=repairs,
            )
        )

    cand_trees = [c[2] for c in axis_candidates]
    cand_runs = [c[3] for c in axis_candidates]

    finals: list[Tree] = []
    final_probe_items: list[tuple[str, object, Tree, int]] = []
    final_meta: list[tuple[int, Tree, str, bool, int]] = []

    for i in range(k):
        ctx_dir = _build_ctx(work_dir, f"parallel_compose_{i}", spec, current, base_runs)
        agg_prompt = prompts.aggregate(
            spec,
            candidates=cand_trees,
            runs=base_runs,
            candidate_runs=cand_runs,
            base_tree=current,
            extra=f"Compose/Aggregate pass {i + 1}/{k}.",
        )
        agg_reply = proposer(
            agg_prompt, stage=f"parallel-compose-{i}", context_dir=ctx_dir
        )
        active_ledger.session(
            f"parallel:compose:{i}",
            kind="propose",
            input_tokens=agg_reply.input_tokens,
            output_tokens=agg_reply.output_tokens,
            cost_usd=agg_reply.cost_usd,
        )
        valid_final, err_msg, fb_used, repairs = _validate_with_retry(
            spec,
            agg_reply.tree,
            current,
            proposer,
            base_runs,
            k + i,
            active_ledger,
            f"parallel:compose:{i}:repair",
            context_dir=ctx_dir,
        )
        finals.append(valid_final)
        final_probe_items.append(
            (f"parallel:final:{i}", _pick_task(spec, i), valid_final, 200 + i)
        )
        final_meta.append((i, valid_final, err_msg, fb_used, repairs))

    final_probed = _probe_many(final_probe_items, adapter, active_ledger, max_workers)
    final_runs: list[list[RunView]] = []
    for (i, valid_final, err_msg, fb_used, repairs), frv in zip(
        final_meta, final_probed, strict=True
    ):
        final_runs.append([frv])
        stages.append(
            Stage(
                index=len(stages),
                name=f"parallel-compose-{i}",
                axis="compose",
                tree=valid_final,
                runs=base_runs,
                probe_runs=[frv],
                candidates=cand_trees,
                validation_error=err_msg,
                fallback_used=fb_used,
                repair_attempts=repairs,
            )
        )

    active_ledger.assert_identity()
    best_tree = finals[0] if finals else current
    return ModeResult(
        mode="parallel",
        k=k,
        tree=best_tree,
        stages=stages,
        ledger=active_ledger,
        finals=finals,
        final_runs=final_runs,
    )


def run_sequential(
    spec: BenchSpec,
    seed_tree: Tree,
    proposer: ProposerProtocol,
    adapter: TaskAdapter,
    *,
    k: int = 1,
    ledger: Ledger | None = None,
    library: Library | None = None,
    work_dir: Path | str | None = None,
) -> ModeResult:
    """Run 2-axis Propose-Probe-Compose sequentially (R=4k rollouts, P=3k sessions)."""
    if k < 1:
        raise ValueError(f"k must be >= 1, got {k}")
    active_ledger = ledger if ledger is not None else Ledger(k=k)
    current = dict(seed_tree)
    stages: list[Stage] = []
    finals: list[Tree] = []
    final_runs: list[list[RunView]] = []

    priors: list[dict[str, object]] = []
    if library is not None:
        priors = library.query(spec.prompts.work, top_k=3, domain=spec.domain)

    for t in range(k):
        task = _pick_task(spec, t)
        base_rv = adapter.run(task, current, seed=t)
        active_ledger.rollout(
            f"seq:r{t}:base",
            tokens=base_rv.tokens,
            cost_usd=base_rv.cost_usd,
            note=base_rv.task_id,
        )
        base_runs = [base_rv]

        # INV axis
        ctx_inv = _build_ctx(work_dir, f"seq_{t}_inv", spec, current, base_runs)
        p_inv = prompts.propose(
            spec, tree=current, runs=base_runs, axis="inv", stage=f"seq-inv-{t}"
        )
        r_inv = proposer(p_inv, stage=f"seq-inv-{t}", context_dir=ctx_inv)
        active_ledger.session(
            f"seq:r{t}:inv",
            kind="propose",
            input_tokens=r_inv.input_tokens,
            output_tokens=r_inv.output_tokens,
            cost_usd=r_inv.cost_usd,
        )
        t_inv, err_inv, fb_inv, rep_inv = _validate_with_retry(
            spec,
            r_inv.tree,
            current,
            proposer,
            base_runs,
            t,
            active_ledger,
            f"seq:r{t}:inv:repair",
            context_dir=ctx_inv,
        )
        prv_inv = adapter.run(task, t_inv, seed=100 + t)
        active_ledger.rollout(
            f"seq:r{t}:inv",
            tokens=prv_inv.tokens,
            cost_usd=prv_inv.cost_usd,
            note=prv_inv.task_id,
        )
        stages.append(
            Stage(
                index=len(stages),
                name=f"seq-inv-{t}",
                axis="inv",
                tree=t_inv,
                runs=base_runs,
                probe_runs=[prv_inv],
                candidates=[t_inv],
                validation_error=err_inv,
                fallback_used=fb_inv,
                repair_attempts=rep_inv,
            )
        )

        # DOM axis
        ctx_dom = _build_ctx(work_dir, f"seq_{t}_dom", spec, current, base_runs)
        p_dom = prompts.propose(
            spec,
            tree=current,
            runs=base_runs,
            axis="dom",
            stage=f"seq-dom-{t}",
            library_priors=priors,
        )
        r_dom = proposer(p_dom, stage=f"seq-dom-{t}", context_dir=ctx_dom)
        active_ledger.session(
            f"seq:r{t}:dom",
            kind="propose",
            input_tokens=r_dom.input_tokens,
            output_tokens=r_dom.output_tokens,
            cost_usd=r_dom.cost_usd,
        )
        t_dom, err_dom, fb_dom, rep_dom = _validate_with_retry(
            spec,
            r_dom.tree,
            current,
            proposer,
            base_runs,
            t,
            active_ledger,
            f"seq:r{t}:dom:repair",
            context_dir=ctx_dom,
        )
        prv_dom = adapter.run(task, t_dom, seed=200 + t)
        active_ledger.rollout(
            f"seq:r{t}:dom",
            tokens=prv_dom.tokens,
            cost_usd=prv_dom.cost_usd,
            note=prv_dom.task_id,
        )
        stages.append(
            Stage(
                index=len(stages),
                name=f"seq-dom-{t}",
                axis="dom",
                tree=t_dom,
                runs=base_runs,
                probe_runs=[prv_dom],
                candidates=[t_dom],
                validation_error=err_dom,
                fallback_used=fb_dom,
                repair_attempts=rep_dom,
            )
        )

        # COMPOSE checkpoint
        ctx_comp = _build_ctx(work_dir, f"seq_{t}_compose", spec, current, base_runs)
        p_comp = prompts.aggregate(
            spec,
            candidates=[t_inv, t_dom],
            runs=base_runs,
            candidate_runs=[[prv_inv], [prv_dom]],
            base_tree=current,
            extra=f"Sequential compose checkpoint {t}.",
        )
        r_comp = proposer(p_comp, stage=f"seq-compose-{t}", context_dir=ctx_comp)
        active_ledger.session(
            f"seq:r{t}:compose",
            kind="propose",
            input_tokens=r_comp.input_tokens,
            output_tokens=r_comp.output_tokens,
            cost_usd=r_comp.cost_usd,
        )
        c_t, err_comp, fb_comp, rep_comp = _validate_with_retry(
            spec,
            r_comp.tree,
            current,
            proposer,
            base_runs,
            t,
            active_ledger,
            f"seq:r{t}:compose:repair",
            context_dir=ctx_comp,
        )
        prv_final = adapter.run(task, c_t, seed=300 + t)
        active_ledger.rollout(
            f"seq:r{t}:final",
            tokens=prv_final.tokens,
            cost_usd=prv_final.cost_usd,
            note=prv_final.task_id,
        )
        active_ledger.record_always_on_delta(
            f"seq:r{t}",
            always_on_bytes(c_t, spec.surface) - always_on_bytes(current, spec.surface),
        )
        current = c_t
        finals.append(c_t)
        final_runs.append([prv_final])
        stages.append(
            Stage(
                index=len(stages),
                name=f"seq-compose-{t}",
                axis="compose",
                tree=c_t,
                runs=base_runs,
                probe_runs=[prv_final],
                candidates=[t_inv, t_dom],
                validation_error=err_comp,
                fallback_used=fb_comp,
                repair_attempts=rep_comp,
            )
        )

    active_ledger.assert_identity()
    return ModeResult(
        mode="sequential",
        k=k,
        tree=current,
        stages=stages,
        ledger=active_ledger,
        finals=finals,
        final_runs=final_runs,
    )


def run_mode(
    mode: str,
    spec: BenchSpec,
    seed_tree: Tree,
    proposer: ProposerProtocol,
    adapter: TaskAdapter,
    *,
    k: int = 1,
    ledger: Ledger | None = None,
    library: Library | None = None,
    work_dir: Path | str | None = None,
    max_workers: int = 1,
) -> ModeResult:
    """Dispatch to *run_parallel* ('parallel'/'agg') or *run_sequential* ('sequential'/'seq')."""
    normalized = mode.strip().lower()
    if normalized in ("parallel", "agg"):
        return run_parallel(
            spec,
            seed_tree,
            proposer,
            adapter,
            k=k,
            ledger=ledger,
            library=library,
            work_dir=work_dir,
            max_workers=max_workers,
        )
    if normalized in ("sequential", "seq"):
        return run_sequential(
            spec,
            seed_tree,
            proposer,
            adapter,
            k=k,
            ledger=ledger,
            library=library,
            work_dir=work_dir,
        )
    raise ValueError(
        f"Unknown recursion mode {mode!r}; expected 'parallel'/'agg' or 'sequential'/'seq'"
    )
