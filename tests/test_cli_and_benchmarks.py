"""Tests for `harness2-agy` CLI subcommands and benchmark pass-rate lift."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from harness2_agy.benchmarks import run_benchmark_suite, run_demo
from harness2_agy.library import Library

REPO_ROOT = Path(__file__).resolve().parent.parent


def _run_cli(*args: str, cwd: Path = REPO_ROOT) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "harness2_agy.cli", *args],
        text=True,
        capture_output=True,
        cwd=str(cwd),
        timeout=30,
    )


def test_benchmark_suite_lift_and_reports(tmp_path: Path) -> None:
    report = run_benchmark_suite(tmp_path / "bench_out", k=2, modes=("parallel", "sequential"))
    assert report["k"] == 2
    assert report["expected_R"] == 8
    assert report["expected_P"] == 6

    overall = report["overall"]
    assert overall["base_pass_rate"] == 0.0
    assert overall["mode_pass_rates"]["parallel"] == 1.0
    assert overall["mode_pass_rates"]["sequential"] == 1.0
    assert overall["library_entries"] == 3

    assert len(report["domains"]) == 3
    for dom in report["domains"]:
        assert dom["base_pass_rate"] < dom["modes"]["parallel"]["pass_rate"]
        assert dom["base_pass_rate"] < dom["modes"]["sequential"]["pass_rate"]
        assert dom["modes"]["parallel"]["R"] == 8
        assert dom["modes"]["parallel"]["P"] == 6
        assert dom["modes"]["parallel"]["diversity"]["unique_trees"] == 2
        assert dom["library_transfer"]["query_hits"] >= 1
        assert dom["library_transfer"]["task2_pass_rate"] == 1.0

    assert (tmp_path / "bench_out" / "report.json").exists()
    assert (tmp_path / "bench_out" / "report.md").exists()


def test_run_demo(tmp_path: Path) -> None:
    report = run_demo(tmp_path / "demo_out", k=2)
    assert report["overall"]["mode_pass_rates"]["parallel"] == 1.0
    assert (tmp_path / "demo_out" / "report.json").exists()


def test_cli_validate_doctor_and_autotrigger(tmp_path: Path) -> None:
    # Validate repo root
    res_val = _run_cli("validate", str(REPO_ROOT), "--surface", "antigravity", "--json")
    assert res_val.returncode == 0
    payload = json.loads(res_val.stdout)
    assert payload["valid"] is True
    assert payload["census"]["surface"] == "antigravity"

    # Doctor on repo root
    res_doc = _run_cli("doctor", "--plugin-dir", str(REPO_ROOT))
    assert res_doc.returncode == 0
    assert "Doctor OK" in res_doc.stdout

    # Autotrigger dry-run and write
    work = tmp_path / "ws"
    (work / "rules").mkdir(parents=True)
    (work / "skills" / "my-skill").mkdir(parents=True)
    (work / "rules" / "AGENTS.md").write_text("# Rules\n", encoding="utf-8")
    (work / "skills" / "my-skill" / "SKILL.md").write_text(
        "---\nname: my-skill\ndescription: Demo.\n---\n", encoding="utf-8"
    )

    res_dry = _run_cli("autotrigger", str(work), "--dry-run")
    assert res_dry.returncode == 0
    assert "my-skill" in res_dry.stdout

    res_apply = _run_cli("autotrigger", str(work))
    assert res_apply.returncode == 0
    assert "my-skill" in (work / "rules" / "AGENTS.md").read_text(encoding="utf-8")


def test_cli_demo_bench_and_library(tmp_path: Path) -> None:
    demo_dir = tmp_path / "cli_demo"
    res_demo = _run_cli("demo", "--output", str(demo_dir), "--k", "2")
    assert res_demo.returncode == 0
    assert (demo_dir / "report.json").exists()

    bench_dir = tmp_path / "cli_bench"
    res_bench = _run_cli("bench", "--output", str(bench_dir), "--k", "2", "--modes", "parallel", "sequential")
    assert res_bench.returncode == 0
    assert (bench_dir / "report.md").exists()

    lib_dir = bench_dir / "library"
    res_list = _run_cli("library", "list", "--root", str(lib_dir), "--json")
    assert res_list.returncode == 0
    entries = json.loads(res_list.stdout)
    assert len(entries) == 3

    res_query = _run_cli("library", "query", "signed ledger credit", "--root", str(lib_dir), "--json")
    assert res_query.returncode == 0
    hits = json.loads(res_query.stdout)
    assert len(hits) >= 1

    first_id = hits[0]["id"]
    res_show = _run_cli("library", "show", first_id, "--root", str(lib_dir), "--json")
    assert res_show.returncode == 0
    shown = json.loads(res_show.stdout)
    assert shown["meta"]["id"] == first_id
