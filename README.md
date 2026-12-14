<p align="center">
  <img src="assets/banner.svg" alt="Harness² (Google Harness 2) — Recursive Agent Harnessing Plugin and Stdio MCP Server for Google Antigravity" width="100%" />
</p>

<p align="center">
  <a href="https://vaskamc.github.io/harness2-antigravity/"><img src="https://img.shields.io/badge/Docs-GitHub_Pages-4285F4?style=flat-square&logo=googlechrome&logoColor=white" alt="Documentation Website" /></a>
  <a href="https://github.com/VaskaMc/harness2-antigravity/actions/workflows/ci.yml"><img src="https://img.shields.io/badge/CI-passing-brightgreen?style=flat-square" alt="CI Status" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache_2.0-blue.svg?style=flat-square" alt="License: Apache 2.0" /></a>
  <a href="https://arxiv.org/abs/2610.14224"><img src="https://img.shields.io/badge/arXiv-2610.14224-b31b1b.svg?style=flat-square" alt="arXiv:2610.14224" /></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.11+" /></a>
  <img src="https://img.shields.io/badge/Dependencies-Zero_(stdlib_only)-success?style=flat-square" alt="Zero Dependencies" />
  <a href="https://github.com/VaskaMc/harness2-antigravity/releases/tag/v2.2.0"><img src="https://img.shields.io/badge/Release-v2.2.0-informational?style=flat-square" alt="Release v2.2.0" /></a>
</p>

# Harness² for Google Antigravity (Google Harness 2)

**Google Harness 2 (Harness² / Harness Squared)** for **Google Antigravity** — a zero-dependency, pure-stdlib Python 3.11+ engine, 12-tool stdio MCP server (`harness2-engine`), and native Antigravity plugin implementing **recursive agent harnessing** (`Propose–Probe–Compose` + BM25 **Experience Library**) from [*Harness²: Recursive Agent Harnessing for an Open World* (arXiv:2610.14224)](https://arxiv.org/abs/2610.14224).

> **Documentation**: Browse the full landing page & guides at **[vaskamc.github.io/harness2-antigravity](https://vaskamc.github.io/harness2-antigravity/)**.
>
> **Community Attribution**: This repository is an independent, community-maintained Apache-2.0 implementation and Antigravity-native adaptation of Google Research's [`google-research/harness2`](https://github.com/google-research/harness2) methodology. It is not an official Google or Google Research product. See [NOTICE](NOTICE) for details.

---

## Why Harness² in Antigravity?

Most coding agents optimize *within* a fixed prompt and tool configuration. **Harness²** treats the agent harness itself (`rules/AGENTS.md`, `skills/`, `agents/`, `scripts/`, `hooks.json`) as a versioned, evolvable **`Tree`** (a normalized `dict[str, str]` mapping relative paths to file contents) and applies **two-level recursion**:

1. **Harness-Level Recursion (Within-Task, 2-Axis Propose–Probe–Compose)**:
   For a given task, Harness² runs $k$ parallel or sequential rounds using a sanitized **`ContextTree`** (an isolated workspace directory with `MISSION.md`, `harness/`, and `runs/` stripped of oracle leaks):
   - **Propose**: Splits proposals across **Invariant (`inv`)** (validation, safety, edge-case guards) and **Domain (`dom`)** (domain workflows, scripts, BM25 Experience Library priors).
   - **Probe**: Runs all $2k$ candidate trees in isolated environments (`python -I` subprocess sandbox with `scrub_env()` in the verification suite) to gather observable **`RunView`** evidence (factual `stdout`, `stderr`, `exit_code`, and `artifacts` without grader verdicts).
   - **Compose & Select**: Synthesizes $k$ composed trees, probes all $k$ finals, and picks the winner via **anonymized blind selection** (`A..Z` tags + `CHOICE: KEEP_BASE` regression resistance) while tracking **`diversity`** (`unique_trees` and `mean_jaccard_distance` across candidates) under exact compute accounting (**`R = 4k`** rollouts, **`P = 3k`** proposer sessions).
2. **Harnessing-Level Recursion (Cross-Task)**:
   After selection, **Experience Reflection** performs causal attribution between the base and winning harness, distilling generalized `<experience>` entries into a domain-stratified **Experience Library** (`.harness2/library`) indexed with pure-stdlib BM25 for prior-guided transfer on future tasks.

```mermaid
flowchart LR
    Base["Base Harness Tree"] --> LibQuery["BM25 Query: Experience Library"]
    LibQuery --> Inv["Propose: Invariant Axis (k)"]
    LibQuery --> Dom["Propose: Domain Axis (k)"]
    Inv --> Probe2k["Probe 2k Candidates (Isolated Sandbox)"]
    Dom --> Probe2k
    Probe2k --> Compose["Compose Candidate Trees (k)"]
    Compose --> ProbeK["Probe k Composed Finals"]
    ProbeK --> Select["Blind Selection (A..Z / KEEP_BASE)"]
    Select --> Winner["Winning Harness Tree"]
    Winner --> Reflect["Causal Reflection (<experience>)"]
    Reflect --> LibStore["Experience Library (EXPERIENCE.md / INDEX.md)"]
    LibStore -. "Prior-Guided Transfer" .-> LibQuery
```

---

## Antigravity Integration (Plugin + MCP + Session State Machine)

Every Harness² primitive maps directly onto native Antigravity primitives:

| # | Antigravity File | Harness² Role | Details |
| --- | --- | --- | --- |
| 1 | `rules/AGENTS.md` | Always-on invariants & triggers | Capped at `24,000` bytes (`ANTIGRAVITY_SURFACE.always_on_max`); holds core discipline & verbatim skill triggers |
| 2 | `skills/harness2/SKILL.md` | `/harness2` orchestrator | Drives 2-axis Propose–Probe–Compose, `session` state machine, blind selection, and Library persistence |
| 3 | `skills/harness2-audit/SKILL.md` | `/harness2-audit` validator | Audits any Antigravity plugin or `.agents/` workspace via `validate` & `autotrigger` |
| 4 | `skills/harness2-library/SKILL.md` | `/harness2-library` memory | Queries and reuses BM25-ranked `EXPERIENCE.md` entries |
| 5 | `skills/harness2-benchmark/SKILL.md` | `/harness2-benchmark` runner | Executes the 6-domain subprocess-sandboxed smoke & verification suite (`report.json`, `report.md`, `report.html`) |
| 6 | `agents/*.md` | Specialized subagents | `harness2-inv-editor`, `harness2-dom-editor`, `harness2-composer`, `harness2-selector` |
| 7 | `mcp_config.json` & `scripts/*.py` | MCP server & runtime guards | `harness2-engine` stdio MCP server (12 tools + 4 resources) + `hook_guard.py` protojson hook |
| 8 | `hooks.json` & `plugin.json` | Lifecycle & plugin manifest | Canonical `"harness2-guard"` (`SessionStart`, `PreInvocation`, `PostToolUse`) + strict 10-key `plugin.json` |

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

### 3. Run the Zero-Credential Smoke & Verification Suite

```bash
# Quick deterministic demo (k=2)
harness2-agy demo --output demo_out --k 2

# Full 6-domain factorized verification suite (parallel & sequential modes + HTML dashboard)
harness2-agy bench --output bench_out --k 2 --modes parallel sequential

# Live workspace optimization using WorkspaceCommandAdapter + Gemini/OpenAI/Anthropic StdlibHttpProposer
harness2-agy run --workspace . --test-cmd "pytest -q" --provider gemini --model gemini-2.5-pro --k 2 --dry-run

# Scaffold a new valid plugin or convert between Antigravity, OpenCode, and Codex
harness2-agy init my-harness --name my-harness --surface antigravity
harness2-agy convert my-harness --from antigravity --to codex --output my-harness-codex
```

---

## Smoke & Verification Suite Results (v2.2.0)

`harness2-agy bench` evaluates **6 zero-credential, subprocess-sandboxed, factorized domains** (meaning each task splits into independent **Invariant** and **Domain** defects so neither axis alone passes—only **Compose** reaches `100%`) with 2 tasks each:

Measured with `harness2-agy bench --output .tmp_bench --k 2` (`k = 2`, `R = 4k = 8`, `P = 3k = 6`, `aux_sessions = 0`, `unique = 4`, `mean_jaccard_distance = 0.6333`, `library_entries = 6`):

| Domain | Base | INV-Only | DOM-Only | Parallel (`k=2`) | Sequential (`k=2`) | Selected (`KEEP_BASE`) | Budget (`R` / `P`) | Task-2 Transfer (`verbatim_task1=0.0%`) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `accounting` | `0.0%` | `0.0%` | `0.0%` | `100.0%` | `100.0%` | `100.0%` (`A`) | `8` / `6` | `100.0%` (`query_hits=1`) |
| `devops_forensics` | `0.0%` | `0.0%` | `0.0%` | `100.0%` | `100.0%` | `100.0%` (`A`) | `8` / `6` | `100.0%` (`query_hits=1`) |
| `software_qa` | `0.0%` | `0.0%` | `0.0%` | `100.0%` | `100.0%` | `100.0%` (`A`) | `8` / `6` | `100.0%` (`query_hits=1`) |
| `security_hygiene` | `0.0%` | `0.0%` | `0.0%` | `100.0%` | `100.0%` | `100.0%` (`A`) | `8` / `6` | `100.0%` (`query_hits=1`) |
| `regression_guard` (`KEEP_BASE`) | `100.0%` | `0.0%` | `0.0%` | `0.0%` | `0.0%` | `100.0%` (`KEEP_BASE`) | `8` / `6` | `100.0%` (`query_hits=1`) |
| `code_algorithms` (`interval-merger`) | `0.0%` | `0.0%` | `0.0%` | `100.0%` | `100.0%` | `100.0%` (`A`) | `8` / `6` | `100.0%` (`query_hits=1`) |
| **Overall** | **`16.7%`** | **`0.0%`** | **`0.0%`** | **`83.3%`** | **`83.3%`** | **`100.0%` (`KEEP_BASE` guard `100.0%`)** | **`8` / `6`** | **`100.0%` (`6` library entries)** |

See [docs/BENCHMARKS.md](docs/BENCHMARKS.md) for domain details and how to author custom `TaskAdapter` suites.

---

## CLI Reference

| Command | Description |
| --- | --- |
| `harness2-agy init <dir> [--name <name>] [--surface antigravity\|opencode\|codex] [--force]` | Scaffold a minimal, immediately valid starter harness |
| `harness2-agy convert <src> --from <surf> --to <surf> --output <dst> [--name <name>] [--json]` | Convert a harness across `antigravity`, `opencode`, and `codex` surfaces |
| `harness2-agy validate <path> [--surface antigravity\|opencode\|codex] [--json] [--sarif]` | Validate a plugin or harness tree (JSON or SARIF 2.1.0 output) |
| `harness2-agy autotrigger <path> [--surface antigravity\|opencode\|codex] [--dry-run]` | Check or append verbatim skill trigger lines within the surface byte cap |
| `harness2-agy run --workspace <dir> --test-cmd <cmd> [--provider custom\|gemini\|openai\|anthropic] ...` | Optimize a live workspace harness using `WorkspaceCommandAdapter` + `StdlibHttpProposer` |
| `harness2-agy demo --output <dir> [--k 2]` | Run a deterministic zero-credential Harness² demo |
| `harness2-agy bench --output <dir> [--k 2] [--modes parallel sequential]` | Run the 6-domain sandboxed smoke & verification suite (`report.json`, `report.md`, `report.html`) |
| `harness2-agy report --input <report.json> --html <out.html>` | Render a self-contained HTML dashboard from a benchmark `report.json` |
| `harness2-agy library {list,query,show,feedback} --root <dir> ...` | Inspect, BM25-query (`"..."` or `--task`), display, or record verification feedback on Library entries |
| `harness2-agy session {init,next,submit,status} ...` | Drive the disk-backed atomic turn-driven Harness² session state machine |
| `harness2-agy mcp` | Start the pure-stdlib UTF-8 stdio JSON-RPC 2.0 MCP server (`harness2-engine`, 12 tools + 4 resources) |
| `harness2-agy doctor [--plugin-dir .]` | Verify Antigravity plugin layout, `plugin.json`, `logo`, `hooks.json`, `hook_guard.py`, and `mcp_config.json` |

---

## Documentation

- [Architecture Deep Dive](docs/ARCHITECTURE.md) — `SurfaceSpec`, `(tree, surface)` validation, `_io` stale-lock safety, `migrate.py`/`scaffold.py`, `StdlibHttpProposer`, and `report.py`
- [Antigravity Plugin Guide](docs/ANTIGRAVITY_GUIDE.md) — Installation in `~/.gemini/config/plugins/harness2`, 12 MCP tools + 4 resources, `init`/`convert`/`session`/`run` CLI, and canonical `hooks.json` protojson
- [Smoke & Verification Suite + Custom Adapters](docs/BENCHMARKS.md) — 6 factorized domains, subprocess sandbox, HTML/SARIF reporting, and writing custom `TaskAdapter` suites
- [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md)

---

## Frequently Asked Questions (FAQ)

### What is Google Harness 2 (Harness²)?
**Harness²** (Google Research, `arXiv:2610.14224`) is a recursive agent harnessing framework that optimizes the environment around a frozen LLM—prompts, rules, skills, subagents, scripts, and lifecycle hooks—rather than retraining model weights.

### Can Google Antigravity use Harness²?
Yes. `harness2-antigravity` maps every Harness² component natively to Google Antigravity (`rules/AGENTS.md`, `skills/*/SKILL.md`, `agents/*.md`, `scripts/*.py`, `hooks.json`, and `mcp_config.json`), exposing 12 MCP tools and 4 resources via `harness2-engine` plus a turn-driven `harness2-agy session` workflow.

### How do I migrate an OpenCode or Codex Harness² setup to Antigravity?
Run `harness2-agy convert <src_dir> --from opencode --to antigravity --output <dst_dir>` (or `--from codex`), or call the `harness2_convert` MCP tool. It translates always-on rules, skills, `.md`/`.toml` subagents, scripts, and `.codex/hooks.json` into validated Antigravity plugin format.

### Does `harness2-antigravity` require external dependencies or paid API keys?
No. The core engine, CLI, MCP server, and 6-domain sandboxed verification suite (`harness2-agy demo` / `bench`) run purely on the Python 3.11+ standard library with zero third-party packages and zero credentials. When you want live LLM optimization via `harness2-agy run`, built-in `StdlibHttpProposer` adapters support Gemini, OpenAI, Anthropic, and custom REST endpoints.

---

## Citation

If you build on Harness² or use `harness2-antigravity` in your research, please cite the original paper (and see [CITATION.cff](CITATION.cff)):

```bibtex
@article{xu2026harness2,
  title   = {Harness$^2$: Recursive Agent Harnessing for an Open World},
  author  = {Xu, Ruiyao and Chen, Yanfei and CuiZhu, Zhongying and Dalvi Mishra, Bhavana and Ming, Yifei and Yu, Han and Han, Rujun and Lee, Chen-Yu and Pfister, Tomas},
  journal = {arXiv preprint arXiv:2610.14224},
  year    = {2026},
  url     = {https://arxiv.org/abs/2610.14224}
}
```

---

## License

Licensed under the [Apache License, Version 2.0](LICENSE). See [NOTICE](NOTICE) for upstream attribution and community disclaimer.
