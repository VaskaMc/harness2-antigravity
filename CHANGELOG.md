# Changelog

All notable changes to `harness2-antigravity` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.2.0] - 2026-12-14

### Added
- **Cross-Surface Migration & Scaffolding (`migrate.py`, `scaffold.py`)**:
  - `convert_tree()` and `convert_directory()` (`harness2-agy convert <src> --from ... --to ... --output <dst>`) migrate always-on rules, skills, subagents (`.opencode/agents/*.md`, `.codex/agents/*.toml`, `agents/*.md`), scripts, and hooks (`.codex/hooks.json` <-> canonical Antigravity `hooks.json`), then run `autotrigger()` and `validate()`.
  - `scaffold_plugin()` (`harness2-agy init <dir> --name ... --surface ...`) generates a minimal, immediately valid starter harness for `antigravity`, `opencode`, or `codex`.
- **Anthropic Messages API Provider (`proposers.py`)**:
  - `StdlibHttpProposer` now supports `provider="anthropic"` (`ANTHROPIC_API_KEY`, `x-api-key`, `anthropic-version: 2023-06-01`, `content[*].text`, and `usage.input_tokens` / `usage.output_tokens`).
- **12th MCP Tool (`harness2_convert`) & Dispatch Table (`mcp_server.py`)**:
  - Bumped `serverInfo.version` to `"2.2.0"`, refactored `_call_tool()` to `_TOOL_HANDLERS`, and added `harness2_convert`.
- **Shared Atomic I/O & Stale-Lock Recovery (`_io.py`)**:
  - Added `atomic_write_text()`, `atomic_write_json()`, and `file_lock(lock_path, timeout=10.0, stale_after=60.0)` with automatic stale-lock recovery, shared across `library.py`, `proposers.py` (`CachingProposer`), and `session.py`.

### Improved
- Unified `report.py` (`render_markdown_report`, `render_html_report`) to consume the canonical `run_benchmark_suite()` `report` dict directly with dynamic mode columns and dynamic `__version__` in `export_sarif()`.
- Parallelized independent domain execution in `run_benchmark_suite()` (`ThreadPoolExecutor`) with deterministic ordering.
- Added `dist`, `build`, `.mypy_cache`, `.tox`, `*.egg-info`, and `extra_ignore` support to `WorkspaceCommandAdapter`.

## [2.1.0] - 2026-12-13

### Added
- **Live Workspace Optimization (`harness2_agy/workspace_adapter.py` & `harness2-agy run`)**:
  - `WorkspaceCommandAdapter` snapshots a workspace into an isolated `TemporaryDirectory`, overlays candidate `Tree` changes without mutating the source repo, runs `--test-cmd` under `scrub_env()`, and returns an answer-free `RunView`.
  - `apply_harness()` applies winning `Tree` edits cleanly and returns `diff_summary`.
  - `harness2-agy run` CLI subcommand supporting `--provider custom|gemini|openai`, `--endpoint`, `--model`, `--api-key-env`, `--cache-dir`, `--dry-run`, and `--apply`.
- **Gemini & OpenAI HTTP Proposers (`harness2_agy/proposers.py`)**:
  - `StdlibHttpProposer` now supports `provider="gemini"` (`generateContent` + `x-goog-api-key` + `usageMetadata`), `provider="openai"` (`/v1/chat/completions` + `Authorization: Bearer` + `usage`), and `provider="custom"`.
  - `parse_tree_from_reply()` extracts raw/fenced JSON `{"tree": {...}}` or `<file path="...">...</file>` blocks, merges onto `base_tree`, and blocks path traversal.
- **Reports & SARIF 2.1.0 (`harness2_agy/report.py`)**:
  - `render_markdown_report()`, `render_html_report()` (zero-dependency self-contained HTML dashboard with `html.escape()`, SVG bar charts, `KEEP_BASE` badges, and light/dark CSS), and `export_sarif()` (SARIF 2.1.0).
  - `harness2-agy validate --sarif`, `harness2-agy report --input report.json --html out.html`, and `harness2-agy library feedback <entry_id> --root <dir> --verified|--contradicted`.
- **Expanded MCP Server (`11` Tools + `4` Resources) & Hardened Sessions**:
  - `mcp_server.py` (`2.1.0`) adds `harness2_library_feedback`, `harness2_session_init`, `harness2_session_next`, `harness2_session_submit`, plus `resources/list` and `resources/read` (`harness2://surface/*`, `harness2://protocol/overview`).
  - `session.py` enforces strict `run_id` validation (`[A-Za-z0-9_-]{1,64}`), cross-platform file locking on `state.json`, and `ContextTree` materialization on `next_step()`.
- **6th Factorized Coding Domain (`interval_merger` / `code_algorithms`)** and `py.typed` PEP 561 marker.

## [2.0.0] - 2026-12-13

### Added
- **True 2-Axis Propose–Probe–Compose Engine (`recursion.py`, `prompts.py`)**:
  - Factorized **Invariant (`inv`)** and **Domain (`dom`)** proposal axes with **2k** candidate probes and **k** composed final probes (`R = 4k`, `P = 3k` exact budget identity; `threading.Lock()` + `max_usd`/`max_tokens` caps in `Ledger`).
  - `proposers.py`: `scrub_env()`, `CachingProposer`, `SubprocessProposer`, and `StdlibHttpProposer`.
- **Native Antigravity MCP Server & Session State Machine**:
  - `harness2_agy/mcp_server.py` + `mcp_config.json`: Pure-stdlib UTF-8 stdio JSON-RPC 2.0 MCP server (`harness2-engine`) exposing 7 tools.
  - `harness2_agy/session.py` + `harness2-agy session {init,next,submit,status}`: Disk-backed atomic turn-driven session state machine.
- **Subprocess-Sandboxed Smoke & Verification Suite (`benchmarks.py`)**:
  - `_exec_script_sandboxed` (`python -I`, `scrub_env()`, timeout), strict probe/oracle separation, 5 factorized domains (`accounting`, `devops_forensics`, `software_qa`, `security_hygiene`, `regression_guard` `KEEP_BASE`), and prior-guided Task-2 transfer.
- **Upgraded Experience Library (`library.py`)**:
  - Pure-stdlib BM25 retrieval with stopwords, lockfile + atomic `os.replace()` index updates, `EXPERIENCE.md` + `INDEX.md` + `meta.json` storage, and `record_feedback()`.

### Fixed & Hardened
- Canonical Antigravity `hooks.json` schema (`"harness2-guard"` wrapper) and `scripts/hook_guard.py`.
- Multiline YAML frontmatter parsing, token-boundary skill triggers, `RESERVED_SCRIPTS` exemption, and `logo` traversal blocking in `tree.py`.
- Word-boundary `BenchPrompts` guard, `BenchSpec.canary_tokens`, and non-false-positive `GRADER_VERDICT_MARKERS` in `context.py`.
- Strict `parse_choice` (`CHOICE: <TAG>`, fenced `choice` block, or standalone single-line tag + `KEEP_BASE`) in `selection.py`.

## [1.0.0] - 2026-12-13

### Added
- Initial pure-stdlib `harness2_agy` package, Antigravity plugin bundle, 3-domain deterministic suite, CLI, and documentation.
