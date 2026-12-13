"""Tests for blind selection, experience reflection, and Experience Library."""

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


def test_parse_choice_and_experience_guards() -> None:
    assert parse_choice("CHOICE: B\nCleaner rules.", ["A", "B", "C"]) == "B"
    assert parse_choice("I pick C because it is minimal.", ["A", "B", "C"]) == "C"

    with pytest.raises(ValueError):
        parse_choice("NO_ENTRY", ["A", "B"])
    with pytest.raises(ValueError):
        parse_choice("Both A and B look confounded", ["A", "B"])
    with pytest.raises(ValueError):
        parse_choice("CHOICE: Z", ["A", "B"])

    exp = parse_experience("Always include negative credits.\nConfidence: high")
    assert exp["confidence"] == "high"
    assert "negative credits" in exp["summary"]

    with pytest.raises(ValueError, match="Grader verdict"):
        parse_experience("The grader rubric gave score=1.0")
    with pytest.raises(ValueError, match="empty"):
        parse_experience("   ")


def test_select_final_and_reflect_experience() -> None:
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

    class _StubProposer:
        def __call__(self, prompt: str, *, stage: str = "") -> ProposerReply:
            if stage == "select":
                return ProposerReply(tree={}, raw_text="CHOICE: A\nBest.", rationale="Best.")
            return ProposerReply(
                tree={},
                raw_text="Distilled lesson on signed entries.\nConfidence: high",
            )

    cands = [{"rules/AGENTS.md": "c0"}, {"rules/AGENTS.md": "c1"}]
    sel = select_final(spec, cands, _StubProposer(), seed="s1")
    assert sel.tag == "A"
    assert sel.tree == cands[sel.index]

    exp = reflect_experience(spec, cands[0], cands[1], _StubProposer())
    assert exp["confidence"] == "high"


def test_library_crud_rebuild_retain_and_query(tmp_path: Path) -> None:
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
        experience={"summary": "Include negative credit amounts in ledger totals.", "confidence": "high"},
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
    assert len(lib.entries()) == 3
    assert len(lib.entries("accounting")) == 2
    assert lib.tree_of(str(m1["id"])) == t1

    # Query with confidence weighting & min_confidence filter
    hits = lib.query("reconcile negative credit ledger", top_k=2, min_confidence="medium", domain="accounting")
    assert len(hits) == 1
    assert hits[0]["id"] == m1["id"]

    # Rebuild index from disk meta.json files
    lib.index_path.unlink()
    assert lib.entries() == []
    rebuilt = lib.rebuild_index()
    assert len(rebuilt) == 3

    # Retain and forget
    removed = lib.retain("accounting", keep_ids=[str(m1["id"])])
    assert removed == [str(m2["id"])]
    assert len(lib.entries("accounting")) == 1

    assert lib.forget(str(m1["id"])) is True
    assert lib.forget("nonexistent") is False
