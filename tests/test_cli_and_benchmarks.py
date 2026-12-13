"""Tests for `harness2-agy` CLI subcommands and 5-domain v2.0.0 benchmark suite."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from harness2_agy.benchmarks import run_benchmark_suite, run_demo

REPO_ROOT = Path(__file__).resolve().parent.parent


def _run_cli(*args: str, cwd: Path = REPO_ROOT) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "harness2_agy.cli", *args],
        text=True,
        encoding="utf-8",
        capture_output=True,
        cwd=str(cwd),
        timeout=60,
        check=False,
    )


def test_benchmark_suite_5_domains_factorized_lift_and_transfer(tmp_path: Path) -> None:
    report = run_benchmark_suite(tmp_path / "bench_out", k=2, modes=("parallel", "sequential"))
    assert report["k"] == 2
    assert report["expected_R"] == 8
    assert report["expected_P"] == 6

    overall = report["overall"]
    assert overall["base_pass_rate"] == round(1 / 6, 4)  # 1 of 6 domains (regression_guard) passes at Base
    assert overall["inv_only_pass_rate"] < 1.0
    assert overall["dom_only_pass_rate"] < 1.0
    assert overall["selected_pass_rate"] == 1.0
    assert overall["keep_base_rate"] == 1.0
    assert overall["library_entries"] == 6

    by_domain = {d["domain"]: d for d in report["domains"]}
    assert set(by_domain) == {
        "accounting",
        "devops_forensics",
        "software_qa",
        "security_hygiene",
        "regression_guard",
        "code_algorithms",
    }

    for dom_name in ("accounting", "devops_forensics", "software_qa", "security_hygiene", "code_algorithms"):
        d = by_domain[dom_name]
        assert d["base_pass_rate"] == 0.0
        assert d["inv_only_pass_rate"] == 0.0
        assert d["dom_only_pass_rate"] == 0.0
        assert d["modes"]["parallel"]["pass_rate"] == 1.0
        assert d["modes"]["sequential"]["pass_rate"] == 1.0
        assert d["modes"]["parallel"]["R"] == 8
        assert d["modes"]["parallel"]["P"] == 6
        assert d["modes"]["parallel"]["diversity"]["unique_trees"] >= 2
        assert d["library_transfer"]["verbatim_task1_on_task2"] == 0.0
        assert d["library_transfer"]["task2_pass_rate"] == 1.0

    rg = by_domain["regression_guard"]
    assert rg["base_pass_rate"] == 1.0
    assert rg["kept_base"] is True
    assert rg["selected_pass_rate"] == 1.0

    assert (tmp_path / "bench_out" / "report.json").is_file()
    assert (tmp_path / "bench_out" / "report.md").is_file()
    assert (tmp_path / "bench_out" / "report.html").is_file()


def test_run_demo(tmp_path: Path) -> None:
    report = run_demo(tmp_path / "demo_out", k=2)
    assert report["overall"]["selected_pass_rate"] == 1.0
    assert (tmp_path / "demo_out" / "report.json").is_file()


def test_cli_validate_doctor_and_autotrigger(tmp_path: Path) -> None:
    # Missing path error
    res_missing = _run_cli("validate", str(tmp_path / "does_not_exist"), "--json")
    assert res_missing.returncode == 1
    assert "does not exist" in res_missing.stdout

    # Validate repo root
    res_val = _run_cli("validate", str(REPO_ROOT), "--surface", "antigravity", "--json")
    assert res_val.returncode == 0
    payload = json.loads(res_val.stdout)
    assert payload["valid"] is True
    assert payload["census"]["surface"] == "antigravity"

    # Doctor on repo root (checks logo, hook_guard.py, mcp_config.json)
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
    bench_dir = tmp_path / "cli_bench"
    res_bench = _run_cli("bench", "--output", str(bench_dir), "--k", "2", "--modes", "parallel", "sequential")
    assert res_bench.returncode == 0
    assert (bench_dir / "report.md").is_file()

    lib_dir = bench_dir / "library"
    res_list = _run_cli("library", "list", "--root", str(lib_dir), "--json")
    assert res_list.returncode == 0
    entries = json.loads(res_list.stdout)
    assert len(entries) == 6

    # Both positional query_text and --task flag work; negative --top-k rejected
    res_query = _run_cli("library", "query", "--task", "signed ledger credit", "--root", str(lib_dir), "--json")
    assert res_query.returncode == 0
    hits = json.loads(res_query.stdout)
    assert len(hits) >= 1

    res_neg = _run_cli("library", "query", "ledger", "--root", str(lib_dir), "--top-k", "-1")
    assert res_neg.returncode == 1

    first_id = hits[0]["id"]
    res_show = _run_cli("library", "show", first_id, "--root", str(lib_dir), "--json")
    assert res_show.returncode == 0
    shown = json.loads(res_show.stdout)
    assert shown["meta"]["id"] == first_id
    assert "experience_md" in shown

    res_fb = _run_cli("library", "feedback", first_id, "--root", str(lib_dir), "--verified")
    assert res_fb.returncode == 0
    fb_meta = json.loads(res_fb.stdout)
    assert fb_meta["verified_count"] == 1

    html_out = bench_dir / "custom.html"
    res_rep = _run_cli("report", "--input", str(bench_dir / "report.json"), "--html", str(html_out))
    assert res_rep.returncode == 0
    assert html_out.is_file() and "<svg" in html_out.read_text(encoding="utf-8")
