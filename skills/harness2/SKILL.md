---
name: harness2
description: >-
  Run two-level recursive agent harnessing (2-axis Propose–Probe–Compose, Parallel and Sequential
  modes, A..Z + KEEP_BASE Blind Selection, Experience Reflection, and Domain-Stratified Library
  persistence) for an Antigravity plugin or .agents/ workspace. Use when asked to "run harness2",
  "optimize harness", "propose-probe-compose", or "/harness2".
---

# Harness² — Recursive Agent Harnessing (v2.2.0)

Harness² optimizes an agent's workspace harness (`.agents/` or plugin bundle) without peeking at held-out grader verdicts. It operates on two recursive levels:
1. **Task-Level Recursion**: Given a task and `k` candidate slots, run 2-axis **Propose–Probe–Compose** under a strict budget (`R = 4k` rollouts, `P = 3k` proposer sessions).
2. **Harnessing-Level Recursion**: Across sequential tasks, reflect on causal `<edits>` and `<experience>` to persist reusable priors into a domain-stratified Experience Library (`EXPERIENCE.md` + `INDEX.md` + `meta.json`).

## Live Workspace Optimization (`harness2-agy run`)

Run end-to-end optimization against an isolated temporary snapshot of any workspace using `WorkspaceCommandAdapter` + `StdlibHttpProposer` (`gemini`, `openai`, `anthropic`, or `custom`) + `CachingProposer`:
```powershell
harness2-agy run --workspace . --test-cmd "pytest -q" --domain workspace --mode parallel --k 2 --provider gemini --model gemini-2.5-pro --dry-run
```
- **API keys**: `--api-key-env` defaults to `GEMINI_API_KEY` (pass `--api-key-env OPENAI_API_KEY` for OpenAI or `--api-key-env ANTHROPIC_API_KEY` for Anthropic).
- **`--dry-run` vs `--apply`**: `--dry-run` validates and probes on an isolated temp snapshot without modifying the workspace; `--apply` writes the winning harness diff back to `--workspace`.

## Scaffolding & Cross-Surface Conversion

- **Initialize a new plugin/workspace (`harness2-agy init`)**:
  ```powershell
  harness2-agy init my-harness --name my-harness --surface antigravity
  ```
- **Convert between OpenCode, Codex, and Antigravity (`harness2-agy convert` / `harness2_convert`)**:
  ```powershell
  harness2-agy convert ./opencode-ws --from opencode --to antigravity --output ./agy-plugin --name my-plugin
  ```

## Turn-Driven Session & MCP Engine (12 Tools, 4 Resources)

Drive native Antigravity subagents through the disk-backed session state machine (`harness2-agy session`) or the `harness2-engine` MCP server:
- **12 MCP Tools**: `harness2_validate`, `harness2_autotrigger`, `harness2_diff`, `harness2_diversity`, `harness2_convert`, `harness2_library_query`, `harness2_library_add`, `harness2_library_feedback`, `harness2_session_init`, `harness2_session_next`, `harness2_session_submit`, `harness2_session_status`.
- **4 MCP Resources**: `harness2://surface/antigravity`, `harness2://surface/opencode`, `harness2://surface/codex`, `harness2://protocol/overview`.

```powershell
harness2-agy session init --workspace . --domain <domain> --mission "<mission>" --k 2 --mode parallel
harness2-agy session next --run-dir .harness2/runs/<run_id>
harness2-agy session submit --run-dir .harness2/runs/<run_id> --step-id <id> --tree-dir <dir>
harness2-agy session status --run-dir .harness2/runs/<run_id>
```

## Workflow

1. **Query Domain Priors**: Use `harness2_library_query` or `harness2-agy library query "<domain or task>" --root .harness2/library`.
2. **Propose (`k` INV + `k` DOM) & Probe**: Spawn `harness2-inv-editor` and `harness2-dom-editor` (`P` increments) and probe all `2k` candidates in an answer-free sandbox.
3. **Compose (`k` finals) & Probe**: Invoke `harness2-composer` and probe each composed candidate (`R = 4k`, `P = 3k`).
4. **Blind Selection (`A..Z` + `KEEP_BASE`)**: Invoke `harness2-selector` with SHA-1 anonymized tags (`CHOICE: <TAG>` or `CHOICE: KEEP_BASE`).
5. **Reflect & Persist**: Persist causal `<experience>` via `harness2_library_add` and record verification via `harness2_library_feedback`.
6. **Validate**: Run `harness2-agy validate . --surface antigravity` (or `--sarif`).
