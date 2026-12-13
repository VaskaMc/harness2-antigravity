"""Prompt templates and Antigravity surface guidance for harness2_agy."""

from __future__ import annotations

from .context import mission
from .spec import BenchSpec, RunView
from .surface import ANTIGRAVITY_SURFACE, SurfaceSpec
from .tree import Tree, always_on_bytes, skill_names, subagent_names

VERSION = "harness2-antigravity-1"

ANSWER_FREE = (
    "ANSWER-FREE INVARIANT:\n"
    "Never hardcode task answers, expected outputs, or test-specific shortcuts into rules, "
    "skills, agents, or scripts. Every change must express a general workflow or invariant."
)

EVIDENCE_BOUNDARY = (
    "EVIDENCE BOUNDARY:\n"
    "Base every diagnosis and edit strictly on the observed run traces, errors, and harness "
    "files provided. Do not fabricate metrics, verdicts, or unobserved failures."
)

GENERALIZE = (
    "GENERALIZATION RULE:\n"
    "Distill recurring failure modes into concise always-on rules, modular skills with "
    "verbatim triggers, focused subagents, or deterministic Python/hook checks."
)

_SURFACE_ANTIGRAVITY = """ANTIGRAVITY SURFACE SPECIFICATION (c1..c8):
- c1 Always-on rules: `rules/AGENTS.md` (strict 24,000-byte UTF-8 cap; non-empty).
- c2 Skills: `skills/<name>/SKILL.md` with YAML frontmatter (`name` matching `<name>`, `description` non-empty) and verbatim trigger `- When <situation>, load the `<name>` skill.` in `rules/AGENTS.md`.
- c3 Subagents: `agents/<name>.md` with YAML frontmatter (`name`, `description`).
- c4 Hooks (`hooks.json`): protojson top-level object mapping hook-name -> `{"events": [...], "command": "..."}` where events are in {SessionStart, PreToolUse, PostToolUse, PreInvocation, PostInvocation, Stop}.
- c5 Manifest (`plugin.json`): strict keys {name, description, logo, suggestedPrompts (<=3), displayName, version, author, homepage, repository, disabled}; relative `logo` ending in .png/.svg/.jpg/.jpeg/.webp.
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
        f"Current harness: {len(tree)} files, "
        f"always_on_bytes={always_on_bytes(tree, surface)}, "
        f"skills={skill_names(tree, surface)}, "
        f"subagents={subagent_names(tree, surface)}"
    )


def _runs_summary(runs: list[RunView]) -> str:
    if not runs:
        return "Runs: none provided."
    lines = ["Observed runs:"]
    for rv in runs:
        err = f" error={rv.error!r}" if rv.error else ""
        lines.append(
            f"- {rv.task_id}: tool_calls={rv.tool_calls}, tokens={rv.tokens}, "
            f"latency={rv.latency_s:.2f}s{err}"
        )
    return "\n".join(lines)


def propose(
    spec: BenchSpec,
    *,
    tree: Tree,
    runs: list[RunView] = (),
    stage: str = "propose",
    extra: str = "",
) -> str:
    """Build a proposal prompt for improving *tree* on *spec*."""
    sections = [
        f"[{VERSION}] Stage: {stage}",
        mission(spec),
        _surface_block(spec.surface),
        ANSWER_FREE,
        EVIDENCE_BOUNDARY,
        GENERALIZE,
        _tree_summary(tree, spec.surface),
        _runs_summary(list(runs)),
    ]
    if extra:
        sections.append(extra)
    return "\n\n".join(sections)


def aggregate(
    spec: BenchSpec,
    *,
    candidates: list[Tree],
    runs: list[RunView] = (),
    extra: str = "",
) -> str:
    """Build an aggregation prompt to synthesize *candidates* into one tree."""
    cand_lines = [f"Candidate {i + 1}: {sorted(c.keys())}" for i, c in enumerate(candidates)]
    sections = [
        f"[{VERSION}] Stage: aggregate",
        mission(spec),
        _surface_block(spec.surface),
        ANSWER_FREE,
        EVIDENCE_BOUNDARY,
        GENERALIZE,
        "Candidates to synthesize:\n" + "\n".join(cand_lines),
        _runs_summary(list(runs)),
    ]
    if extra:
        sections.append(extra)
    return "\n\n".join(sections)


def compose_round(
    spec: BenchSpec,
    *,
    round_idx: int,
    tree: Tree,
    runs: list[RunView] = (),
    validation_error: str = "",
) -> str:
    """Build a round-composition prompt, optionally including verbatim validation errors."""
    extra_parts = [f"Round: {round_idx}"]
    if validation_error:
        extra_parts.append(
            "PREVIOUS CANDIDATE FAILED VALIDATION (fix all errors verbatim):\n"
            + validation_error
        )
    return propose(
        spec,
        tree=tree,
        runs=runs,
        stage=f"round-{round_idx}",
        extra="\n\n".join(extra_parts),
    )


def select(
    spec: BenchSpec,
    *,
    tagged_candidates: dict[str, Tree],
    runs: list[RunView] = (),
) -> str:
    """Build a blind selection prompt over anonymized *tagged_candidates*."""
    cand_blocks = []
    for tag, cand in tagged_candidates.items():
        cand_blocks.append(
            f"Candidate {tag}: files={sorted(cand.keys())}, "
            f"skills={skill_names(cand, spec.surface)}, "
            f"always_on_bytes={always_on_bytes(cand, spec.surface)}"
        )
    checks = spec.prompts.selection_checks or "Choose the cleanest, most generalizable harness."
    sections = [
        f"[{VERSION}] Stage: select",
        mission(spec),
        _surface_block(spec.surface),
        EVIDENCE_BOUNDARY,
        f"Selection criteria:\n{checks}",
        "Anonymized candidates:\n" + "\n".join(cand_blocks),
        _runs_summary(list(runs)),
        "Reply with `CHOICE: <TAG>` and a concise rationale.",
    ]
    return "\n\n".join(sections)


def experience(
    spec: BenchSpec,
    *,
    before: Tree,
    after: Tree,
    runs: list[RunView] = (),
) -> str:
    """Build a reflection prompt to distill a reusable experience note."""
    sections = [
        f"[{VERSION}] Stage: experience",
        mission(spec),
        ANSWER_FREE,
        EVIDENCE_BOUNDARY,
        GENERALIZE,
        f"Before files: {sorted(before.keys())}",
        f"After files: {sorted(after.keys())}",
        _runs_summary(list(runs)),
        "Summarize the reusable lesson without any grader verdicts or scores.",
    ]
    return "\n\n".join(sections)
