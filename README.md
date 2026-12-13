<p align="center">
  <img src="assets/banner.svg" alt="Harness² for Google Antigravity" width="100%" />
</p>

<p align="center">
  <a href="https://github.com/VaskaMc/harness2-antigravity/actions/workflows/ci.yml"><img src="https://img.shields.io/badge/CI-passing-brightgreen?style=flat-square" alt="CI Status" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache_2.0-blue.svg?style=flat-square" alt="License: Apache 2.0" /></a>
  <a href="https://arxiv.org/abs/2610.14224"><img src="https://img.shields.io/badge/arXiv-2610.14224-b31b1b.svg?style=flat-square" alt="arXiv:2610.14224" /></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.11+" /></a>
  <img src="https://img.shields.io/badge/Dependencies-Zero_(stdlib_only)-success?style=flat-square" alt="Zero Dependencies" />
</p>

# Harness² for Google Antigravity

**Recursive Agent Harnessing** — a pure-stdlib Python 3.11+ engine and native Google Antigravity plugin implementing the **Harness²** methodology from [*Harnessing Agents at Scale: Recursive Agent Harnessing* (arXiv:2610.14224)](https://arxiv.org/abs/2610.14224).

> **Community Attribution**: This repository is an independent, community-maintained Apache-2.0 implementation and Antigravity-native adaptation of Google Research's [`google-research/harness2`](https://github.com/google-research/harness2) methodology. It is not an official Google or Google Research product. See [NOTICE](NOTICE) for details.

---

## Why Harness² in Antigravity?

Most coding agents optimize *within* a fixed prompt and tool configuration. **Harness²** treats the agent harness itself (`rules/AGENTS.md`, `skills/`, `agents/`, `scripts/`, `hooks.json`) as a versioned, evolvable `Tree` and applies **two-level recursion**:

1. **Harness-Level Recursion (Within-Task)**: For a given task, Harness² runs $k$ rounds of **Propose–Probe–Compose**—splitting proposals across **Invariants** (verification rules, edge-case guards) and **Domain** (domain workflows, scripts), probing candidates in isolated workspaces, composing the strongest edits, and choosing a winner via **anonymized blind selection** (`R = 4k` rollouts, `P = 3k` proposer sessions).
2. **Harnessing-Level Recursion (Cross-Task)**: After selection, **Experience Reflection** performs causal attribution between the base and winning harness, distilling generalized `<experience>` rules into a domain-stratified **Experience Library** (`.harness2/library`) that bootstraps future tasks.

```mermaid
flowchart LR
    Base["Base Harness Tree"] --> LibQuery["Query Experience Library"]
    LibQuery --> Inv["Propose: Invariant Axis"]
    LibQuery --> Dom["Propose: Domain Axis"]
    Inv --> Probe["Probe Rollouts (Isolated RunView)"]
    Dom --> Probe
    Probe --> Compose["Compose Candidate Tree"]
    Compose --> Select["Anonymized Blind Selection (A, B, ...)"]
    Select --> Winner["Winning Harness Tree"]
    Winner --> Reflect["Causal Reflection (<experience>)"]
    Reflect --> LibStore["Experience Library (EXPERIENCE.md / INDEX.md)"]
    LibStore -. "Cross-Task Transfer" .-> LibQuery
```

---

## Antigravity 8-Component Mapping

Every Harness² primitive maps cleanly onto native Antigravity plugin primitives:

| # | Antigravity File | Harness² Role | Details |
| --- | --- | --- | --- |
| 1 | `rules/AGENTS.md` | Always-on invariants & triggers | Capped at `24,000` bytes (`ANTIGRAVITY_SURFACE.always_on_max`); holds core discipline & verbatim skill triggers |
| 2 | `skills/harness2/SKILL.md` | `/harness2` orchestrator | Runs Propose–Probe–Compose, blind selection, and Experience Library persistence |
| 3 | `skills/harness2-audit/SKILL.md` | `/harness2-audit` validator | Audits any Antigravity plugin or `.agents/` workspace via `validate` & `autotrigger` |
| 4 | `skills/harness2-library/SKILL.md` | `/harness2-library` memory | Queries and reuses domain-stratified `EXPERIENCE.md` entries |
| 5 | `skills/harness2-benchmark/SKILL.md` | `/harness2-benchmark` runner | Executes `demo` / `bench` and interprets `R=4k`, `P=3k`, diversity, and transfer |
| 6 | `agents/*.md` | Specialized subagents | `harness2-inv-editor`, `harness2-dom-editor`, `harness2-composer`, `harness2-selector` |
| 7 | `scripts/*.py` | Deterministic runtime guards | `hook_guard.py` (< 50 ms protojson hook) and syntax-checked helper scripts |
| 8 | `hooks.json` & `plugin.json` | Lifecycle & plugin manifest | Root `hooks.json` (`SessionStart`, `PostToolUse`) + strict 10-key `plugin.json` |

---

## Quickstart

### 1. Install the Package & Plugin

```bash
git clone https://github.com/VaskaMc/harness2-antigravity.git
cd harness2-antigravity
python -m pip install -e ".[dev]"
```

To install as an Antigravity plugin, clone or link into `~/.gemini/config/plugins/harness2` (see [docs/ANTIGRAVITY_GUIDE.md](docs/ANTIGRAVITY_GUIDE.md)).

### 2. Validate & Run Doctor

```bash
harness2-agy validate .
harness2-agy doctor --plugin-dir .
```

### 3. Run the Zero-Credential Demo & Benchmark Suite

```bash
# Quick deterministic demo (k=2)
harness2-agy demo --output demo_out --k 2

# Full 3-domain benchmark suite (parallel & sequential modes)
harness2-agy bench --output bench_out --k 2 --modes parallel sequential
```

---

## Benchmark Results

`harness2-agy bench` evaluates three zero-credential domains (`accounting`, `devops_forensics`, `software_qa`) with 2 sequential tasks each, verifying `R = 4k`, `P = 3k`, candidate diversity, and cross-task Experience Library transfer:

Measured with `harness2-agy bench --output .tmp_bench --k 2` (`k = 2`, `R = 4k = 8`, `P = 3k = 6`, `library_entries = 3`):

| Domain | Tasks | Base Pass Rate | Parallel (`k=2`) | Sequential (`k=2`) | Budget (`R` / `P`) | Diversity (Parallel) | Task-2 Transfer |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `accounting` | 2 | `0.0%` | `100.0%` | `100.0%` | `8` / `6` | `unique_trees=2`, `mean_jaccard=0.6` | `100.0%` (`query_hits=1`) |
| `devops_forensics` | 2 | `0.0%` | `100.0%` | `100.0%` | `8` / `6` | `unique_trees=2`, `mean_jaccard=0.6` | `100.0%` (`query_hits=1`) |
| `software_qa` | 2 | `0.0%` | `100.0%` | `100.0%` | `8` / `6` | `unique_trees=2`, `mean_jaccard=0.6` | `100.0%` (`query_hits=1`) |
| **Overall** | **6** | **`0.0%`** | **`100.0%`** | **`100.0%`** | **`8` / `6`** | **`unique_trees=2`, `mean_jaccard=0.6`** | **`100.0%` (`3` library entries)** |

See [docs/BENCHMARKS.md](docs/BENCHMARKS.md) for domain details and how to author custom `TaskAdapter` benchmarks.

---

## CLI Reference

| Command | Description |
| --- | --- |
| `harness2-agy validate <path> [--surface antigravity\|opencode\|codex] [--json]` | Validate a plugin or harness tree against surface rules, byte caps, frontmatter, hooks, and manifest |
| `harness2-agy autotrigger <path> [--dry-run]` | Check or verify verbatim skill trigger lines in `rules/AGENTS.md` |
| `harness2-agy demo --output <dir> [--k 2]` | Run a deterministic zero-credential Harness² demo |
| `harness2-agy bench --output <dir> [--k 2] [--modes parallel sequential]` | Run the 3-domain benchmark suite and emit `report.json` + `report.md` |
| `harness2-agy library {list,query,show} --root <dir> ...` | Inspect, query, or display domain-stratified Experience Library entries |
| `harness2-agy doctor [--plugin-dir .]` | Verify Antigravity plugin layout, `plugin.json`, `hooks.json`, and `hook_guard.py` health |

---

## Documentation

- [Architecture Deep Dive](docs/ARCHITECTURE.md) — `SurfaceSpec`, `Tree` validation, `R=4k`/`P=3k` budget identity, anti-leak tripwires, and Experience Library transfer
- [Antigravity Plugin Guide](docs/ANTIGRAVITY_GUIDE.md) — Installation in `~/.gemini/config/plugins/harness2`, slash skills, and `hooks.json` camelCase protojson
- [Benchmarks & Custom Adapters](docs/BENCHMARKS.md) — Built-in domains and writing custom `TaskAdapter` benchmarks
- [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md)

---

## Citation

If you build on Harness² or use `harness2-antigravity` in your research, please cite the original paper:

```bibtex
@article{xu2026harness2,
  title={Harnessing Agents at Scale: Recursive Agent Harnessing},
  author={Xu, ... and Google Research},
  journal={arXiv preprint arXiv:2610.14224},
  year={2026},
  url={https://arxiv.org/abs/2610.14224}
}
```

---

## License

Licensed under the [Apache License, Version 2.0](LICENSE). See [NOTICE](NOTICE) for upstream attribution and community disclaimer.
