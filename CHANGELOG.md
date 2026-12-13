# Changelog

All notable changes to `harness2-antigravity` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.0.0] - 2026-12-13

### Added
- **True 2-Axis Propose–Probe–Compose Engine (`recursion.py`, `prompts.py`)**:
  - Factorized **Invariant (`inv`)** and **Domain (`dom`)** proposal axes with **2k** candidate probes and **k** composed final probes (`R = 4k`, `P = 3k` exact budget identity; `threading.Lock()` + `max_usd`/`max_tokens` caps in `Ledger`).
  - `proposers.py`: `scrub_env()`, `CachingProposer`, `SubprocessProposer`, and `StdlibHttpProposer`.
- **Native Antigravity MCP Server & Session State Machine**:
  - `harness2_agy/mcp_server.py` + `mcp_config.json`: Pure-stdlib UTF-8 stdio JSON-RPC 2.0 MCP server (`harness2-engine`) exposing 7 tools (`harness2_validate`, `harness2_autotrigger`, `harness2_diff`, `harness2_diversity`, `harness2_library_query`, `harness2_library_add`, `harness2_session_status`).
  - `harness2_agy/session.py` + `harness2-agy session {init,next,submit,status}`: Disk-backed atomic turn-driven session state machine bridging Antigravity subagents into `Ledger`, `ContextTree`, `validate`, `assign_ids`, and `Library`.
- **Subprocess-Sandboxed Smoke & Verification Suite (`benchmarks.py`)**:
  - Replaced in-process `exec()` with `_exec_script_sandboxed` (`python -I`, `scrub_env()`, timeout) and strict probe/oracle separation (`adapter.run()` vs `adapter.grade()`).
  - Expanded to **5 factorized domains** (`accounting`, `devops_forensics`, `software_qa`, `security_hygiene`, and adversarial `regression_guard` for `KEEP_BASE` verification) + true prior-guided Task-2 transfer.
- **Upgraded Experience Library (`library.py`)**:
  - Pure-stdlib BM25 retrieval with stopwords, lockfile + atomic `os.replace()` index updates, `EXPERIENCE.md` + `INDEX.md` + `meta.json` storage, and `record_feedback(entry_id, verified=...)`.

### Fixed & Hardened
- Canonical Antigravity `hooks.json` schema (`"harness2-guard"` wrapper with `SessionStart`, `PreInvocation`, `PostToolUse`) and `scripts/hook_guard.py` (UTF-8 stdin, Windows `file://C:/` + UNC path handling, `.harness2/pending_hygiene.json` deferral).
- Multiline YAML (`>`, `>-`, `|+`, etc.) frontmatter parsing, token-boundary skill trigger matching, `RESERVED_SCRIPTS` exemption, Windows backslash script-ref normalization, and `logo` traversal blocking in `tree.py`.
- Word-boundary `BenchPrompts` guard, `BenchSpec.canary_tokens`, and non-false-positive `GRADER_VERDICT_MARKERS` in `context.py`.
- Strict `parse_choice` (`CHOICE: <TAG>`, fenced `choice` block, or standalone single-line tag + `KEEP_BASE`) in `selection.py`.

## [1.0.0] - 2026-12-13

### Added
- Initial pure-stdlib `harness2_agy` package, Antigravity plugin bundle (`plugin.json`, `rules/AGENTS.md`, 4 skills, 4 subagents, `hooks.json`, `scripts/hook_guard.py`), 3-domain deterministic benchmark suite, CLI, and documentation.
