"""Tests for SurfaceSpec and Tree validation/manipulation (v2.0.0)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from harness2_agy.surface import (
    ANTIGRAVITY_SURFACE,
    CODEX_SURFACE,
    OPENCODE_SURFACE,
    SURFACES,
    get_surface,
)
from harness2_agy.tree import (
    RESERVED_SCRIPTS,
    always_on_bytes,
    autotrigger,
    check_hooks,
    check_manifest,
    diff_summary,
    diversity,
    is_allowed,
    normalize_rel,
    read_tree,
    skill_names,
    subagent_names,
    validate,
    write_tree,
)


def _valid_agy_tree() -> dict[str, str]:
    return {
        "rules/AGENTS.md": "# Rules\n- When reconciling, load the `reconcile` skill.\n",
        "skills/reconcile/SKILL.md": (
            "---\nname: reconcile\ndescription: >-\n  Reconcile signed ledgers\n  deterministically.\n---\n# Body\n"
        ),
        "agents/checker.md": (
            "---\nname: checker\ndescription: Checks outputs.\n---\n# Checker\n"
        ),
    }


def test_all_three_surfaces_registered() -> None:
    assert set(SURFACES.keys()) == {"antigravity", "opencode", "codex"}
    assert get_surface("antigravity") is ANTIGRAVITY_SURFACE
    assert get_surface("OpenCode") is OPENCODE_SURFACE
    assert get_surface("CODEX") is CODEX_SURFACE
    with pytest.raises(ValueError, match="Unknown surface"):
        get_surface("unknown")


def test_path_traversal_and_reserved_scripts_blocked() -> None:
    for bad in ("../etc/passwd", "skills/../../secret.txt", "/abs/path.md", "C:\\win\\file.md", ""):
        with pytest.raises(ValueError):
            normalize_rel(bad)
        assert not is_allowed(bad, ANTIGRAVITY_SURFACE)

    for reserved in RESERVED_SCRIPTS:
        assert not is_allowed(f"scripts/{reserved}", ANTIGRAVITY_SURFACE)
        assert not is_allowed(f"skills/demo/scripts/{reserved}", ANTIGRAVITY_SURFACE)

    assert normalize_rel("./rules\\AGENTS.md") == "rules/AGENTS.md"
    assert is_allowed("rules/AGENTS.md", ANTIGRAVITY_SURFACE)
    assert is_allowed("skills/foo/SKILL.md", ANTIGRAVITY_SURFACE)
    assert is_allowed("agents/bar.md", ANTIGRAVITY_SURFACE)


def test_read_and_write_tree_roundtrip(tmp_path: Path) -> None:
    tree = _valid_agy_tree()
    written = write_tree(tree, tmp_path, ANTIGRAVITY_SURFACE)
    assert len(written) == len(tree)
    loaded = read_tree(tmp_path, ANTIGRAVITY_SURFACE)
    assert loaded == tree


def test_always_on_byte_cap_and_empty_rejection() -> None:
    empty_tree = {"rules/AGENTS.md": "   \n"}
    with pytest.raises(ValueError, match="non-empty"):
        validate(empty_tree, ANTIGRAVITY_SURFACE)

    oversized = {"rules/AGENTS.md": "x" * 24_001}
    assert always_on_bytes(oversized, ANTIGRAVITY_SURFACE) == 24_001
    with pytest.raises(ValueError, match="exceeds cap 24000"):
        validate(oversized, ANTIGRAVITY_SURFACE)

    at_cap = {"rules/AGENTS.md": "x" * 24_000}
    census = validate(at_cap, ANTIGRAVITY_SURFACE)
    assert census["always_on_bytes"] == 24_000


def test_skill_frontmatter_token_boundary_and_autotrigger() -> None:
    # Missing frontmatter
    t1 = {
        "rules/AGENTS.md": "Use `demo`.\n",
        "skills/demo/SKILL.md": "# No frontmatter\n",
    }
    with pytest.raises(ValueError, match="missing YAML frontmatter"):
        validate(t1, ANTIGRAVITY_SURFACE)

    # Empty folded block scalar must be rejected
    t_empty_scalar = {
        "rules/AGENTS.md": "Use `demo`.\n",
        "skills/demo/SKILL.md": "---\nname: demo\ndescription: >-\n---\n",
    }
    with pytest.raises(ValueError, match="Empty block scalar|missing 'description'"):
        validate(t_empty_scalar, ANTIGRAVITY_SURFACE)

    # Token-boundary: 'harness2-audit' must NOT satisfy trigger for 'harness2'
    t_boundary = {
        "rules/AGENTS.md": "- Load `harness2-audit`.\n",
        "skills/harness2/SKILL.md": "---\nname: harness2\ndescription: Core.\n---\n",
        "skills/harness2-audit/SKILL.md": "---\nname: harness2-audit\ndescription: Audit.\n---\n",
    }
    with pytest.raises(ValueError, match="missing verbatim trigger for skill 'harness2'"):
        validate(t_boundary, ANTIGRAVITY_SURFACE)

    fixed = autotrigger(t_boundary, ANTIGRAVITY_SURFACE)
    census = validate(fixed, ANTIGRAVITY_SURFACE)
    assert census["skills"] == ["harness2", "harness2-audit"]


def test_subagent_name_must_match_stem_on_antigravity() -> None:
    bad = {
        "rules/AGENTS.md": "# Rules\n",
        "agents/checker.md": "---\nname: wrong-name\ndescription: Mismatched.\n---\n",
    }
    with pytest.raises(ValueError, match="!= stem"):
        validate(bad, ANTIGRAVITY_SURFACE)


def test_opencode_and_codex_surfaces() -> None:
    oc_tree = {
        "AGENTS.md": "- When needed, load the `helper` skill.\n",
        ".opencode/skills/helper/SKILL.md": "---\nname: helper\ndescription: Helps.\n---\n",
        ".opencode/agents/worker.md": "---\nname: worker\ndescription: Works.\n---\n",
    }
    with pytest.raises(ValueError, match="missing 'mode'"):
        validate(oc_tree, OPENCODE_SURFACE)

    oc_tree[".opencode/agents/worker.md"] = (
        "---\nname: worker\ndescription: Works.\nmode: subagent\n---\n"
    )
    oc_census = validate(oc_tree, OPENCODE_SURFACE)
    assert oc_census["surface"] == "opencode"
    assert oc_census["subagents"] == ["worker"]

    codex_tree = {
        "AGENTS.md": "- When needed, use `$helper`.\n",
        ".agents/skills/helper/SKILL.md": "---\nname: helper\ndescription: Helps.\n---\n",
        ".codex/agents/worker.toml": "name = 'worker'\n",
        ".codex/hooks.json": json.dumps({"hooks": {"SessionStart": [{"command": "echo ok"}]}}),
    }
    codex_census = validate(codex_tree, CODEX_SURFACE)
    assert codex_census["surface"] == "codex"
    assert codex_census["has_hooks"] is True


def test_python_compile_and_script_refs_with_flags_and_reserved() -> None:
    bad_py = _valid_agy_tree()
    bad_py["scripts/broken.py"] = "def f(:\n  pass\n"
    with pytest.raises(ValueError, match="syntax error"):
        validate(bad_py, ANTIGRAVITY_SURFACE)

    missing_ref = _valid_agy_tree()
    missing_ref["skills/reconcile/SKILL.md"] += "\nRun `python3 -u scripts\\nonexistent.py`.\n"
    with pytest.raises(ValueError, match="missing python script"):
        validate(missing_ref, ANTIGRAVITY_SURFACE)

    # RESERVED_SCRIPTS are exempt from tree presence check
    reserved_ref = _valid_agy_tree()
    reserved_ref["skills/reconcile/SKILL.md"] += "\nRun `python scripts/read_doc.py`.\n"
    assert validate(reserved_ref, ANTIGRAVITY_SURFACE)["surface"] == "antigravity"


def test_canonical_antigravity_and_codex_hooks_validation() -> None:
    good_agy = {
        "hooks.json": json.dumps(
            {
                "harness2-guard": {
                    "SessionStart": [{"type": "command", "command": "python scripts/hook_guard.py"}],
                    "PostToolUse": [
                        {
                            "matcher": "write_file|edit_file",
                            "hooks": [{"type": "command", "command": "python scripts/hook_guard.py", "timeout": 5}],
                        }
                    ],
                }
            }
        )
    }
    assert check_hooks(good_agy, ANTIGRAVITY_SURFACE) == []

    bad_agy = {"hooks.json": json.dumps({"bad": {"UnknownEvent": []}})}
    errs = check_hooks(bad_agy, ANTIGRAVITY_SURFACE)
    assert any("unsupported key" in e for e in errs)

    bad_codex = {".codex/hooks.json": json.dumps({"SessionStart": []})}
    codex_errs = check_hooks(bad_codex, CODEX_SURFACE)
    assert any("top-level 'hooks' object" in e for e in codex_errs)


def test_strict_plugin_manifest_validation() -> None:
    good = {
        "plugin.json": json.dumps(
            {
                "name": "harness2",
                "displayName": "Harness2",
                "version": "2.0.0",
                "description": "Recursive agent harnessing.",
                "logo": "assets/logo.svg",
                "suggestedPrompts": ["Run audit", "Run bench"],
            }
        )
    }
    assert check_manifest(good, ANTIGRAVITY_SURFACE) == []

    bad = {
        "plugin.json": json.dumps(
            {
                "name": "harness2",
                "description": "Desc",
                "license": "Apache-2.0",
                "logo": "assets\\..\\logo.txt",
                "suggestedPrompts": ["1", "2", "3", "4"],
            }
        )
    }
    errs = check_manifest(bad, ANTIGRAVITY_SURFACE)
    assert any("unsupported keys" in e for e in errs)
    assert any("relative POSIX path" in e for e in errs)
    assert any("at most 3 strings" in e for e in errs)


def test_diff_summary_and_diversity() -> None:
    t1 = _valid_agy_tree()
    t2 = dict(t1)
    t2["rules/AGENTS.md"] += "- Extra rule\n"
    t2["scripts/helper.py"] = "print('hi')\n"
    summary = diff_summary(t1, t2)
    assert "Added: scripts/helper.py" in summary
    assert "Modified: rules/AGENTS.md" in summary
    assert diff_summary(t1, t1) == "No changes."

    div = diversity([t1, t2], ANTIGRAVITY_SURFACE)
    assert div["count"] == 2
    assert div["unique_trees"] == 2
    assert float(div["mean_jaccard_distance"]) > 0.0
    assert skill_names(t1, ANTIGRAVITY_SURFACE) == ["reconcile"]
    assert subagent_names(t1, ANTIGRAVITY_SURFACE) == ["checker"]
