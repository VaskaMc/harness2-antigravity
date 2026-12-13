# Changelog

All notable changes to `harness2-antigravity` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-12-13

### Added
- **Pure-Stdlib Python Package (`harness2_agy`)**:
  - `SurfaceSpec` definitions for Antigravity (`ANTIGRAVITY_SURFACE` with 24 KB `rules/AGENTS.md` cap), OpenCode (`OPENCODE_SURFACE`), and Codex (`CODEX_SURFACE`).
  - `Tree` validation, path-traversal protection, skill/subagent frontmatter checks, Python script `compile()` verification, strict `plugin.json` manifest validation, and `hooks.json` schema validation.
  - Two-level recursion engine (`run_parallel`, `run_sequential`, `run_mode`) implementing **Propose–Probe–Compose** with `R = 4k` rollouts and `P = 3k` proposer sessions enforced by `Ledger.assert_identity()`.
  - Anti-leak tripwires (`BenchPrompts` keyword guard, `ContextTree` `leak_globs`, `GRADER_VERDICT_MARKERS`).
  - Deterministic anonymized blind selection (`assign_ids`, `select_final`) and causal Experience Library (`Library.add`, `query`, `forget`, `retain`, `rebuild_index`).
  - Zero-credential benchmark suite across 3 domains (`accounting`, `devops_forensics`, `software_qa`) with `DeterministicProposer`, `run_demo`, and `run_benchmark_suite`.
  - `harness2-agy` CLI (`validate`, `autotrigger`, `demo`, `bench`, `library`, `doctor`).
- **Native Antigravity Plugin Bundle (`harness2`)**:
  - `plugin.json` manifest, `assets/logo.svg`, and `assets/banner.svg`.
  - `rules/AGENTS.md` always-on discipline and skill trigger lines.
  - 4 skills: `harness2`, `harness2-audit`, `harness2-library`, `harness2-benchmark`.
  - 4 specialized subagents: `harness2-inv-editor`, `harness2-dom-editor`, `harness2-composer`, `harness2-selector`.
  - Root `hooks.json` and `scripts/hook_guard.py` emitting Antigravity camelCase protojson for `SessionStart` and `PostToolUse`.
- **Documentation & CI**:
  - `README.md`, `docs/ARCHITECTURE.md`, `docs/ANTIGRAVITY_GUIDE.md`, `docs/BENCHMARKS.md`, `LICENSE`, `NOTICE`, `CONTRIBUTING.md`, `SECURITY.md`, and cross-platform GitHub Actions CI.
