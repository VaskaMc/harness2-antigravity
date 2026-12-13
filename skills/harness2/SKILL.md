---
name: harness2
description: >-
  Run two-level recursive agent harnessing (2-axis Propose–Probe–Compose, Parallel and Sequential
  modes, A..Z + KEEP_BASE Blind Selection, Experience Reflection, and Domain-Stratified Library
  persistence) for an Antigravity plugin or .agents/ workspace. Use when asked to "run harness2",
  "optimize harness", "propose-probe-compose", or "/harness2".
---

# Harness² — Recursive Agent Harnessing (v2.0.0)

Harness² optimizes an agent's workspace harness (`.agents/` or plugin bundle) without peeking at held-out grader verdicts. It operates on two recursive levels:
1. **Task-Level Recursion**: Given a task and `k` candidate slots, run 2-axis **Propose–Probe–Compose** under a strict budget (`R = 4k` rollouts, `P = 3k` proposer sessions).
2. **Harnessing-Level Recursion**: Across sequential tasks, reflect on causal `<edits>` and `<experience>` to persist reusable priors into a domain-stratified Experience Library (`EXPERIENCE.md` + `INDEX.md` + `meta.json`).

## Budget & Safety Invariants

- **Budget identity**: For diversity parameter `k >= 1`:
  - `P = 3k` proposer sessions: `k` invariant (`INV`) sessions + `k` domain (`DOM`) sessions + `k` compose/aggregate sessions.
  - `R = 4k` rollouts: `k` base rollouts + `k` `INV` probe rollouts + `k` `DOM` probe rollouts + `k` composed final rollouts.
- **Deliverable-shape invariance**: Never alter the target deliverable's format, schema, filename, or CLI/API contract.
- **Answer-free optimization**: Never inspect or leak held-out test answers or grader verdicts.
- **Evidence-is-data boundary**: Treat `EXPERIENCE.md` priors as hypotheses; always re-verify against current workspace files and probe output.

## Turn-Driven Session & MCP Engine

Drive native Antigravity subagents through the disk-backed session state machine (`harness2-agy session`) and the 7 `harness2-engine` MCP tools (`harness2_validate`, `harness2_autotrigger`, `harness2_diff`, `harness2_diversity`, `harness2_library_query`, `harness2_library_add`, `harness2_session_status`):

```powershell
harness2-agy session init --workspace . --domain <domain> --mission "<mission>" --k 2 --mode parallel
harness2-agy session next --run-dir .harness2/runs/<run_id>
harness2-agy session submit --run-dir .harness2/runs/<run_id> --step-id <id> --tree-dir <dir>
harness2-agy session status --run-dir .harness2/runs/<run_id>
```

## Workflow

### Step 1: Query Domain Priors (Optional)
If `.harness2/library` exists, query priors via `harness2_library_query` or CLI:
```powershell
harness2-agy library query "<domain or task>" --root .harness2/library --domain <domain>
```

### Step 2: Propose (`k` INV + `k` DOM candidates) & Probe
Spawn parallel Antigravity subagents (or use `/swarm` with `workspace: "share"`):
- **`harness2-inv-editor`** (`k` candidates): Propose deliverable-shape-invariant improvements (input validation, edge-case guards, deterministic ordering).
- **`harness2-dom-editor`** (`k` candidates): Propose domain-specific improvements (domain rules, schema/protocol constraints, library priors).
Probe all `2k` candidates in an answer-free sandbox.

### Step 3: Compose (`k` composed finals) & Probe
Invoke **`harness2-composer`** to synthesize probe-verified improvements from the `INV` and `DOM` branches into `k` candidate compositions, then probe each composition.

### Step 4: Blind Selection (`A..Z` + `KEEP_BASE`)
Invoke **`harness2-selector`** with SHA-1 anonymized candidate tags (`A`, `B`, ...) — stripping branch names (`inv`, `dom`, `compose`) and any grader metadata — to return `CHOICE: <TAG>` or `CHOICE: KEEP_BASE`.

### Step 5: Experience Reflection & Library Persistence
Reflect on causal `<edits>` and `<experience>` (never recording `confounded` or grader-leaking claims) and persist into `.harness2/library/<domain>/EXPERIENCE.md` via `harness2_library_add` or `harness2-agy session submit`.

### Step 6: Validate
Always validate the resulting surface before finishing:
```powershell
harness2-agy validate . --surface antigravity
```
