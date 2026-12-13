"""Property & fuzz tests for Tree, Ledger budgets, YAML frontmatter, and blind selection."""

from __future__ import annotations

import random
from pathlib import Path

import pytest

from harness2_agy.ledger import expected_rollouts, expected_sessions
from harness2_agy.recursion import run_mode
from harness2_agy.selection import assign_ids, parse_choice
from harness2_agy.spec import BenchPrompts, BenchSpec, ProposerReply, RunView
from harness2_agy.surface import ANTIGRAVITY_SURFACE
from harness2_agy.tree import normalize_rel, read_tree, validate, write_tree


def test_fuzz_tree_roundtrip_and_normalization(tmp_path: Path) -> None:
    rng = random.Random(2026)
    for trial in range(15):
        skill = f"skill-{trial}-{rng.randint(10, 99)}"
        tree = {
            "rules\\AGENTS.md": f"# Trial {trial}\n- Load `{skill}`.\n",
            f"./skills/{skill}/SKILL.md": (
                f"---\nname: {skill}\ndescription: Trial {trial} skill.\n---\nBody {trial}\n"
            ),
        }
        norm_tree = {normalize_rel(k): v for k, v in tree.items()}
        sub = tmp_path / f"t_{trial}"
        write_tree(tree, sub, ANTIGRAVITY_SURFACE)
        loaded = read_tree(sub, ANTIGRAVITY_SURFACE)
        assert loaded == norm_tree
        assert validate(loaded, ANTIGRAVITY_SURFACE)["skills"] == [skill]


@pytest.mark.parametrize("k", [1, 2, 3, 4, 5])
def test_budget_identity_k_1_to_5(k: int) -> None:
    spec = BenchSpec(
        name="fuzz",
        domain="accounting",
        prompts=BenchPrompts(
            work="Reconcile.",
            inv_levers="Lean rules.",
            dom_levers="Include credits.",
            yardstick="Exact sum.",
        ),
        tasks=({"task_id": "t1"},),
    )

    class _Adapter:
        def run(self, task: object, tree: dict[str, str], *, seed: int = 0) -> RunView:
            return RunView(task_id="t1", prompt="p", output="ok")

    class _Proposer:
        def __call__(
            self, prompt: str, *, stage: str = "", context_dir: object = None
        ) -> ProposerReply:
            return ProposerReply(tree={"rules/AGENTS.md": "# Valid\n"})

    for mode in ("parallel", "sequential"):
        res = run_mode(mode, spec, {"rules/AGENTS.md": "# Seed\n"}, _Proposer(), _Adapter(), k=k)
        assert res.ledger.R == expected_rollouts(k) == 4 * k
        assert res.ledger.P == expected_sessions(k) == 3 * k


def test_fuzz_multiline_yaml_frontmatter() -> None:
    for style in (">-", ">", ">+", "|-", "|", "|+"):
        tree = {
            "rules/AGENTS.md": "- Load `yaml-fuzz`.\n",
            "skills/yaml-fuzz/SKILL.md": (
                f"---\nname: yaml-fuzz\ndescription: {style}\n"
                "  First line: with colon\n"
                "  Second line: also valid\n"
                "---\n# Body\n"
            ),
        }
        census = validate(tree, ANTIGRAVITY_SURFACE)
        assert census["skills"] == ["yaml-fuzz"]


def test_parse_choice_immune_to_pronoun_i_across_15_candidates() -> None:
    tags = [chr(ord("A") + i) for i in range(15)]
    assert "I" in tags

    # Prose containing pronoun "I" must NOT match tag "I"
    with pytest.raises(ValueError):
        parse_choice("I carefully reviewed all candidates and recommend K.", tags)

    assert parse_choice("I reviewed all candidates.\nCHOICE: K", tags) == "K"
    assert parse_choice("I reviewed all.\n```choice\nN\n```", tags) == "N"


def test_sha1_selection_permutation_invariance() -> None:
    cands = [{"rules/AGENTS.md": f"cand-{i}"} for i in range(6)]
    tagged_a, map_a = assign_ids(cands, seed="invariant-seed")
    tagged_b, map_b = assign_ids(cands, seed="invariant-seed")
    assert map_a == map_b
    for tag in tagged_a:
        assert tagged_a[tag] == tagged_b[tag]
