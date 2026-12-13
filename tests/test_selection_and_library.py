"""Tests for blind selection (KEEP_BASE), experience reflection, and BM25 Library (v2.0.0)."""

from __future__ import annotations

from pathlib import Path

import pytest

from harness2_agy.library import Library, domain_dir, has_experience, slug
from harness2_agy.selection import (
    assign_ids,
    parse_choice,
    parse_experience,
    reflect_experience,
    select_final,
)
from harness2_agy.spec import BenchPrompts, BenchSpec, ProposerReply
from harness2_agy.tree import Tree


def test_assign_ids_deterministic_and_spreadsheet_tags() -> None:
    cands: list[Tree] = [{"rules/AGENTS.md": f"cand-{i}"} for i in range(28)]
    tagged1, map1 = assign_ids(cands, seed="seed-42")
    tagged2, map2 = assign_ids(cands, seed="seed-42")
    assert map1 == map2
    assert list(tagged1.keys()) == list(tagged2.keys())
    assert "A" in tagged1 and "Z" in tagged1 and "AA" in tagged1 and "AB" in tagged1
    assert set(map1.values()) == set(range(28))


def test_parse_choice_strict_and_keep_base() -> None:
    assert parse_choice("CHOICE: B\nCleaner rules.", ["A", "B", "C"]) == "B"
    assert parse_choice("```choice\nC\n```", ["A", "B", "C"]) == "C"
    assert parse_choice("A", ["A", "B"]) == "A"
    assert parse_choice("CHOICE: KEEP_BASE", ["A", "B"], allow_keep_base=True) == "KEEP_BASE"

    # Must NOT match pronoun "I" or prose letters in multi-line text
    with pytest.raises(ValueError):
        parse_choice("I think candidate C is best.", ["A", "B", "C", "I"])
    with pytest.raises(ValueError):
        parse_choice("NO_ENTRY", ["A", "B"])
    with pytest.raises(ValueError):
        parse_choice("CHOICE: Z", ["A", "B"])


def test_parse_experience_structured_tags_and_no_entry() -> None:
    no_ent = parse_experience("NO_ENTRY")
    assert no_ent["status"] == "no_entry"

    exp = parse_experience(
        "<edits>Updated summarize.py</edits>\n"
        "<experience>\ncue: negative credits\nlesson: Sum all signed entries.\nevidence: exit_code=0\nconfidence: high\n</experience>"
    )
    assert exp["status"] == "ok"
    assert exp["confidence"] == "high"
    assert exp["cue"] == "negative credits"
    assert "Sum all signed entries." in exp["lesson"]

    with pytest.raises(ValueError, match="Grader verdict"):
        parse_experience("deterministic_eval_summary: 1.0")
    with pytest.raises(ValueError, match="empty"):
        parse_experience("   ")


def test_select_final_keep_base_and_reflect_experience() -> None:
    spec = BenchSpec(
        name="acct",
        domain="accounting",
        prompts=BenchPrompts(
            work="Reconcile signed ledgers.",
            inv_levers="Lean rules.",
            dom_levers="Include credits.",
            yardstick="Exact net sum.",
        ),
    )

    class _KeepBaseProposer:
        def __call__(
            self, prompt: str, *, stage: str = "", context_dir: object = None
        ) -> ProposerReply:
            if stage == "select":
                return ProposerReply(tree={}, raw_text="CHOICE: KEEP_BASE", rationale="Safe.")
            return ProposerReply(
                tree={},
                raw_text="<experience>\ncue: ledger\nlesson: Keep baseline.\nconfidence: high\n</experience>",
            )

    base = {"rules/AGENTS.md": "base"}
    cands = [{"rules/AGENTS.md": "c0"}, {"rules/AGENTS.md": "c1"}]
    sel = select_final(spec, cands, _KeepBaseProposer(), base_tree=base, seed="s1")
    assert sel.kept_base is True
    assert sel.tag == "KEEP_BASE"
    assert sel.tree == base

    exp = reflect_experience(spec, cands[0], cands[1], _KeepBaseProposer())
    assert exp["confidence"] == "high"


def test_library_crud_experience_md_index_md_and_bm25(tmp_path: Path) -> None:
    assert slug("DevOps Forensics!") == "devops-forensics"
    assert domain_dir(tmp_path, "Accounting") == tmp_path / "accounting"

    lib = Library(tmp_path / "lib")
    t1 = {"rules/AGENTS.md": "# Accounting\nInclude negative credits.\n"}
    t2 = {"rules/AGENTS.md": "# Accounting\nCheck currency rounding.\n"}
    t3 = {"rules/AGENTS.md": "# DevOps\nParse multiline stack traces.\n"}

    m1 = lib.add(
        "accounting",
        "signed-credits",
        t1,
        experience={
            "cue": "negative credit ledger",
            "lesson": "Include negative credit amounts in ledger totals.",
            "confidence": "high",
        },
        confidence="high",
    )
    m2 = lib.add(
        "accounting",
        "rounding-only",
        t2,
        experience={"summary": "Round to two decimals.", "confidence": "low"},
        confidence="low",
    )
    lib.add(
        "devops_forensics",
        "stack-parser",
        t3,
        experience={"summary": "Capture ERROR and multiline stack frames.", "confidence": "medium"},
        confidence="medium",
    )

    assert has_experience(m1)
    assert (tmp_path / "lib" / "accounting" / "signed-credits" / "EXPERIENCE.md").is_file()
    assert (tmp_path / "lib" / "accounting" / "INDEX.md").is_file()

    # BM25 query with confidence filter
    hits = lib.query("reconcile negative credit ledger", top_k=2, min_confidence="medium", domain="accounting")
    assert len(hits) == 1
    assert hits[0]["id"] == m1["id"]

    # Zero-overlap query returns empty
    assert lib.query("quantum_entanglement_foobar", top_k=5) == []

    # Record feedback
    updated_meta = lib.record_feedback(str(m1["id"]), verified=True)
    assert updated_meta["verified_count"] == 1

    # Rebuild index from disk meta.json files
    lib.index_path.unlink()
    rebuilt = lib.rebuild_index()
    assert len(rebuilt) == 3

    # Retain and forget
    removed = lib.retain("accounting", keep_ids=[str(m1["id"])])
    assert removed == [str(m2["id"])]
    assert len(lib.entries("accounting")) == 1

    assert lib.forget(str(m1["id"])) is True
    assert lib.forget("nonexistent") is False
