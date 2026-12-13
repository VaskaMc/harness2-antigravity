"""Target surface specifications for harness2_agy."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SurfaceSpec:
    """Immutable specification of a target agentic harness surface."""

    name: str
    always_on: tuple[str, ...]
    always_on_max: int | None
    always_on_cap_reason: str
    skill_dir: str
    skill_name_rule: str
    trigger_hint: str
    autotrigger_file: str
    trigger_line: str
    subagent_dir: str
    subagent_pattern: str
    subagent_requires_mode: bool
    plugin_dir: str
    hooks_file: str
    hooks_schema: str
    hook_events: frozenset[str]
    manifest_file: str
    compile_skill_scripts: bool
    reject_empty_always_on: bool
    stubs: tuple[str, ...] = ()


ANTIGRAVITY_SURFACE = SurfaceSpec(
    name="antigravity",
    always_on=("rules/AGENTS.md",),
    always_on_max=24_000,
    always_on_cap_reason="Antigravity enforces a 24,000-byte cap across always-on rule files.",
    skill_dir="skills",
    skill_name_rule="must_match",
    trigger_hint="Every skill must be listed verbatim in rules/AGENTS.md.",
    autotrigger_file="rules/AGENTS.md",
    trigger_line="- When <situation>, load the `{name}` skill.",
    subagent_dir="agents",
    subagent_pattern=r"agents/([a-z0-9][a-z0-9_\-]*)\.md",
    subagent_requires_mode=False,
    plugin_dir="",
    hooks_file="hooks.json",
    hooks_schema="antigravity",
    hook_events=frozenset(
        {
            "SessionStart",
            "PreToolUse",
            "PostToolUse",
            "PreInvocation",
            "PostInvocation",
            "Stop",
        }
    ),
    manifest_file="plugin.json",
    compile_skill_scripts=True,
    reject_empty_always_on=True,
    stubs=(),
)

OPENCODE_SURFACE = SurfaceSpec(
    name="opencode",
    always_on=("AGENTS.md",),
    always_on_max=None,
    always_on_cap_reason="",
    skill_dir=".opencode/skills",
    skill_name_rule="must_match",
    trigger_hint="Every skill should be referenced in AGENTS.md.",
    autotrigger_file="AGENTS.md",
    trigger_line="- When <situation>, load the `{name}` skill.",
    subagent_dir=".opencode/agents",
    subagent_pattern=r"\.opencode/agents/([a-z0-9][a-z0-9_\-]*)\.md",
    subagent_requires_mode=True,
    plugin_dir="",
    hooks_file="",
    hooks_schema="none",
    hook_events=frozenset(),
    manifest_file="",
    compile_skill_scripts=True,
    reject_empty_always_on=True,
    stubs=(),
)

CODEX_SURFACE = SurfaceSpec(
    name="codex",
    always_on=("AGENTS.md",),
    always_on_max=32_768,
    always_on_cap_reason="Codex enforces a 32,768-byte cap on AGENTS.md.",
    skill_dir=".agents/skills",
    skill_name_rule="must_match",
    trigger_hint="Every skill should be referenced in AGENTS.md.",
    autotrigger_file="AGENTS.md",
    trigger_line="- When <situation>, use `${name}`.",
    subagent_dir=".codex/agents",
    subagent_pattern=r"\.codex/agents/([a-z0-9][a-z0-9_\-]*)\.toml",
    subagent_requires_mode=False,
    plugin_dir="",
    hooks_file=".codex/hooks.json",
    hooks_schema="codex",
    hook_events=frozenset(
        {
            "SessionStart",
            "PreToolUse",
            "PostToolUse",
            "UserPromptSubmit",
            "Stop",
        }
    ),
    manifest_file="",
    compile_skill_scripts=True,
    reject_empty_always_on=True,
    stubs=(),
)

SURFACES: dict[str, SurfaceSpec] = {
    ANTIGRAVITY_SURFACE.name: ANTIGRAVITY_SURFACE,
    OPENCODE_SURFACE.name: OPENCODE_SURFACE,
    CODEX_SURFACE.name: CODEX_SURFACE,
}


def get_surface(name: str) -> SurfaceSpec:
    """Return the SurfaceSpec for *name*, raising ValueError if unknown."""
    key = name.strip().lower()
    if key not in SURFACES:
        raise ValueError(f"Unknown surface {name!r}; expected one of {sorted(SURFACES)}")
    return SURFACES[key]
