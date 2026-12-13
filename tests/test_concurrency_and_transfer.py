"""Tests for ThreadPoolExecutor concurrency, Library locking, INVxDOM complementarity, and BM25."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from harness2_agy.benchmarks import AccountingLedgerAdapter, DeterministicProposer
from harness2_agy.library import Library
from harness2_agy.recursion import run_parallel
from harness2_agy.spec import BenchPrompts, BenchSpec


def test_parallel_threadpool_deterministic_ledger_order_vs_serial() -> None:
    adapter = AccountingLedgerAdapter()
    task1 = adapter.tasks()[0]
    spec = BenchSpec(
        name="acct",
        domain="accounting",
        prompts=BenchPrompts(
            work="Reconcile signed ledgers.",
            inv_levers="Coerce null/string amounts.",
            dom_levers="Include negative credits.",
            yardstick="Exact net sum.",
        ),
        tasks=(task1,),
    )
    seed = adapter.seed_tree()
    proposer = DeterministicProposer()

    res_serial = run_parallel(spec, seed, proposer, adapter, k=2, max_workers=1)
    res_conc = run_parallel(spec, seed, proposer, adapter, k=2, max_workers=4)

    assert res_serial.ledger.R == res_conc.ledger.R == 8
    assert res_serial.ledger.P == res_conc.ledger.P == 6
    serial_labels = [e.label for e in res_serial.ledger.entries]
    conc_labels = [e.label for e in res_conc.ledger.entries]
    assert serial_labels == conc_labels


def test_concurrent_library_add_and_query_locking(tmp_path: Path) -> None:
    lib = Library(tmp_path / "conc_lib")

    def _worker(idx: int) -> None:
        lib.add(
            "accounting",
            f"entry-{idx}",
            {"rules/AGENTS.md": f"# Rule {idx}\n"},
            experience={"cue": f"credit ledger {idx}", "lesson": f"Lesson {idx}"},
            confidence="high",
        )
        lib.query(f"credit ledger {idx}", domain="accounting", top_k=3)

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(_worker, range(8)))

    entries = lib.entries("accounting")
    assert len(entries) == 8


def test_bm25_zero_overlap_and_contradiction_decay(tmp_path: Path) -> None:
    lib = Library(tmp_path / "bm25_lib")
    m_good = lib.add(
        "accounting",
        "good",
        {"rules/AGENTS.md": "# Good\n"},
        experience={"cue": "signed credit ledger", "lesson": "Sum signed credits."},
        confidence="high",
    )
    m_bad = lib.add(
        "accounting",
        "bad",
        {"rules/AGENTS.md": "# Bad\n"},
        experience={"cue": "signed credit ledger", "lesson": "Sum signed credits."},
        confidence="high",
    )

    # Zero-overlap query must return []
    assert lib.query("completely_unrelated_xyzzy_token", domain="accounting") == []

    # Contradiction feedback decays ranking of m_bad below m_good
    lib.record_feedback(str(m_good["id"]), verified=True)
    lib.record_feedback(str(m_bad["id"]), verified=False)
    lib.record_feedback(str(m_bad["id"]), verified=False)

    hits = lib.query("signed credit ledger", domain="accounting", top_k=2)
    assert [h["id"] for h in hits] == [m_good["id"], m_bad["id"]]
