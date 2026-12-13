"""Prompt templates and Antigravity surface guidance for harness2_agy."""

from __future__ import annotations

from collections.abc import Sequence

from .context import assert_no_grader_verdicts, mission
from .spec import BenchSpec, RunView
from .surface import ANTIGRAVITY_SURFACE, SurfaceSpec
from .tree import Tree, always_on_bytes, diff_summary, skill_names, subagent_names

VERSION = "harness2-antigravity-2"

ANSWER_FREE = (
    "ANSWER-FREE INVARIANT:\n"
    "Never hardcode task answers, expected outputs, or test-specific shortcuts into rules, "
    "skills, agents, or scripts. Every change must express a general workflow or invariant."
)

EVIDENCE_BOUNDARY = (
    "EVIDENCE BOUNDARY:\n"
    "Base every diagnosis and edit strictly on the observed run outputs, traces, and errors "
    "provided. Do not fabricate metrics, verdicts, or unobserved failures."
)

GENERALIZE = (
    "GENERALIZATION RULE:\n"
    "Distill recurring failure modes into concise always-on rules, modular skills with "
    "verbatim triggers, focused subagents, or deterministic Python/hook checks."
)

_SURFACE_ANTIGRAVITY = """ANTIGRAVITY SURFACE SPECIFICATION (c1..c8):
- c1 Always-on rules: `rules/AGENTS.md` (strict 24,000-byte UTF-8 cap; non-empty).
- c2 Skills: `skills/<name>/SKILL.md` with YAML frontmatter (`name` matching `<name>`, `description` non-empty) and verbatim trigger `- When <situation>, load the `<name>` skill.` in `rules/AGENTS.md`.
- c3 Subagents: `agents/<stem>.md` with YAML frontmatter (`name` matching `<stem>`, `description` non-empty).
- c4 Hooks (`hooks.json`): canonical Antigravity object `<hook-name>` -> `{enabled?: bool, SessionStart?: [Handler], PreInvocation?: [Handler], PostInvocation?: [Handler], Stop?: [Handler], PreToolUse?: [{matcher: str, hooks: [Handler]}], PostToolUse?: [{matcher: str, hooks: [Handler]}]}` where each Handler has `{type?: "command", command: str, timeout?: number}`.
- c5 Manifest (`plugin.json`): strict keys {name, description, logo, suggestedPrompts (<=3), displayName, version, author, homepage, repository, disabled}; relative POSIX `logo` ending in .png/.svg/.jpg/.jpeg/.webp.
- c6 Scripts: Python scripts (`skills/<name>/scripts/*.py` or `scripts/*.py`) must compile cleanly (`compile()`); never overwrite reserved scripts (`read_doc.py`, `pack.py`, `unpack.py`).
- c7 Context & token cost: Keep `rules/AGENTS.md` lean (well under 24,000 bytes) to minimize per-turn context overhead; offload detailed procedures into on-demand skills.
- c8 Determinism: Prefer deterministic Python validation/hook scripts over prose reminders when a check can be automated."""


def _surface_block(surface: SurfaceSpec) -> str:
    if surface.name == ANTIGRAVITY_SURFACE.name:
        return _SURFACE_ANTIGRAVITY
    return (
        f"SURFACE SPECIFICATION ({surface.name}):\n"
        f"- Always-on files: {', '.join(surface.always_on)} "
        f"(cap: {surface.always_on_max or 'none'} bytes)\n"
        f"- Skills dir: {surface.skill_dir} (trigger in {surface.autotrigger_file or 'none'})\n"
        f"- Subagents dir: {surface.subagent_dir}\n"
        f"- Hooks file: {surface.hooks_file or 'none'} (schema: {surface.hooks_schema})\n"
        f"- Manifest file: {surface.manifest_file or 'none'}"
    )


def _tree_summary(tree: Tree, surface: SurfaceSpec) -> str:
    return (
        f"Current harness: {len(tree)} files {sorted(tree.keys())}, "
        f"always_on_bytes={always_on_bytes(tree, surface)}, "
        f"skills={skill_names(tree, surface)}, "
        f"subagents={subagent_names(tree, surface)}"
    )


def _runs_block(runs: Sequence[RunView], title: str = "Observed runs") -> str:
    if not runs:
        return f"{title}: none provided."
    lines = [f"{title}:"]
    for rv in runs:
        parts = [
            f"- task={rv.task_id}",
            f"exit_code={rv.exit_code}",
            f"tool_calls={rv.tool_calls}",
            f"tokens={rv.tokens}",
            f"latency={rv.latency_s:.2f}s",
        ]
        if rv.error:
            parts.append(f"error={rv.error[:400]!r}")
        if rv.output:
            parts.append(f"output={rv.output[:400]!r}")
        if rv.trace:
            parts.append(f"trace={rv.trace[:300]!r}")
        lines.append(" | ".join(parts))
    return "\n".join(lines)


def _finalize(prompt: str, spec: BenchSpec) -> str:
    assert_no_grader_verdicts(prompt, canaries=spec.canary_tokens)
    return prompt


def propose(
    spec: BenchSpec,
    *,
    tree: Tree,
    runs: Sequence[RunView] = (),
    axis: str = "inv",
    stage: str = "propose",
    library_priors: Sequence[dict[str, object]] = (),
    extra: str = "",
) -> str:
    """Build an axis-scoped proposal prompt ('inv' or 'dom') for improving *tree*."""
    axis_norm = axis.strip().lower()
    if axis_norm == "dom":
        axis_block = f"AXIS FOCUS (dom - Domain Levers):\n{spec.prompts.dom_levers}"
        if library_priors:
            prior_lines = ["Relevant Library Priors:"]
            for prior in library_priors:
                prior_lines.append(
                    f"- {prior.get('id', '?')} ({prior.get('confidence', 'medium')}): "
                    f"{prior.get('experience', '')}"
                )
            axis_block += "\n\n" + "\n".join(prior_lines)
    else:
        axis_block = f"AXIS FOCUS (inv - Invariant Levers):\n{spec.prompts.inv_levers}"

    sections = [
        f"[{VERSION}] Stage: {stage} (axis={axis_norm})",
        mission(spec),
        axis_block,
        _surface_block(spec.surface),
        ANSWER_FREE,
        EVIDENCE_BOUNDARY,
        GENERALIZE,
        _tree_summary(tree, spec.surface),
        _runs_block(runs),
    ]
    if extra:
        sections.append(extra)
    return _finalize("\n\n".join(sections), spec)


def aggregate(
    spec: BenchSpec,
    *,
    candidates: Sequence[Tree],
    runs: Sequence[RunView] = (),
    candidate_runs: Sequence[Sequence[RunView]] = (),
    base_tree: Tree | None = None,
    extra: str = "",
) -> str:
    """Build a synthesis prompt combining *candidates*, their diffs, and probe runs."""
    cand_lines: list[str] = []
    for i, cand in enumerate(candidates):
        diff = diff_summary(base_tree, cand) if base_tree is not None else f"files={sorted(cand.keys())}"
        cand_lines.append(f"Candidate {i + 1}:\n{diff}")
        if i < len(candidate_runs) and candidate_runs[i]:
            cand_lines.append(_runs_block(candidate_runs[i], title=f"Candidate {i + 1} probe runs"))

    sections = [
        f"[{VERSION}] Stage: aggregate",
        mission(spec),
        _surface_block(spec.surface),
        ANSWER_FREE,
        EVIDENCE_BOUNDARY,
        GENERALIZE,
        _runs_block(runs, title="Base observed runs"),
        "Candidates to synthesize:\n" + "\n\n".join(cand_lines),
    ]
    if extra:
        sections.append(extra)
    return _finalize("\n\n".join(sections), spec)


def compose_round(
    spec: BenchSpec,
    *,
    round_idx: int,
    tree: Tree,
    runs: Sequence[RunView] = (),
    base_tree: Tree | None = None,
    validation_error: str = "",
    extra: str = "",
) -> str:
    """Build a round-composition prompt with tree diff and optional validation error."""
    parts = [f"Round: {round_idx}"]
    if base_tree is not None:
        parts.append("Diff vs base:\n" + diff_summary(base_tree, tree))
    if validation_error:
        parts.append(
            "PREVIOUS CANDIDATE FAILED VALIDATION (fix all errors verbatim):\n"
            + validation_error
        )
    if extra:
        parts.append(extra)
    return propose(
        spec,
        tree=tree,
        runs=runs,
        axis="inv",
        stage=f"round-{round_idx}",
        extra="\n\n".join(parts),
    )


def select(
    spec: BenchSpec,
    *,
    tagged_candidates: dict[str, Tree],
    runs: Sequence[RunView] = (),
    candidate_runs: dict[str, Sequence[RunView]] | None = None,
    base_tree: Tree | None = None,
    base_runs: Sequence[RunView] | None = None,
) -> str:
    """Build a blind selection prompt over anonymized *tagged_candidates*."""
    cand_blocks: list[str] = []
    for tag, cand in tagged_candidates.items():
        diff = diff_summary(base_tree, cand) if base_tree is not None else f"files={sorted(cand.keys())}"
        block = (
            f"Candidate {tag}: skills={skill_names(cand, spec.surface)}, "
            f"always_on_bytes={always_on_bytes(cand, spec.surface)}\n{diff}"
        )
        if candidate_runs and tag in candidate_runs:
            block += "\n" + _runs_block(candidate_runs[tag], title=f"Candidate {tag} probe runs")
        cand_blocks.append(block)

    checks = spec.prompts.selection_checks or "Choose the cleanest, most generalizable harness."
    keep_note = (
        "If no candidate improves over the base harness without regression, reply `CHOICE: KEEP_BASE`."
        if base_tree is not None
        else ""
    )
    sections = [
        f"[{VERSION}] Stage: select",
        mission(spec),
        _surface_block(spec.surface),
        EVIDENCE_BOUNDARY,
        f"Selection criteria:\n{checks}",
    ]
    if base_runs is not None or runs:
        sections.append(_runs_block(base_runs if base_runs is not None else runs, title="Base runs"))
    sections.append("Anonymized candidates:\n" + "\n\n".join(cand_blocks))
    reply_instr = "Reply with `CHOICE: <TAG>` and a concise rationale."
    if keep_note:
        reply_instr = f"{reply_instr} {keep_note}"
    sections.append(reply_instr)
    return _finalize("\n\n".join(sections), spec)


def experience(
    spec: BenchSpec,
    *,
    before: Tree,
    after: Tree,
    runs: Sequence[RunView] = (),
) -> str:
    """Build a reflection prompt to distill a reusable experience note."""
    sections = [
        f"[{VERSION}] Stage: experience",
        mission(spec),
        ANSWER_FREE,
        EVIDENCE_BOUNDARY,
        GENERALIZE,
        "Harness diff:\n" + diff_summary(before, after),
        _runs_block(runs),
        (
            "Summarize the reusable lesson using <edits> and <experience> "
            "(with cue, lesson, evidence, confidence) or NO_ENTRY if nothing generalizable was learned."
        ),
    ]
    return _finalize("\n\n".join(sections), spec)
