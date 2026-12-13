---
name: harness2
description: >-
  Run two-level recursive agent harnessing (Propose–Probe–Compose, Parallel and Sequential modes,
  Blind Selection, Experience Reflection, and Domain-Stratified Library persistence) for an
  Antigravity plugin or .agents/ workspace. Use when asked to "run harness2", "optimize harness",
  "propose-probe-compose", or "/harness2".
---

# Harness² — Recursive Agent Harnessing

Harness² optimizes an agent's workspace harness (`.agents/` or plugin bundle) without peeking at held-out grader verdicts. It operates on two recursive levels:
1. **Task-Level Recursion**: Given a task and `k` candidate slots, run **Propose–Probe–Compose** under a strict budget (`R = 4k` total rollouts, `P = 3k` probe rollouts).
2. **Harnessing-Level Recursion**: Across sequential tasks, reflect on causal `<edits>` and `<experience>` to persist reusable priors into a domain-stratified Experience Library (`EXPERIENCE.md` + `INDEX.md`).

## Budget & Safety Invariants

- **Budget identity**: For diversity parameter `k >= 1`:
  - `P = 3k` probes: `1` base probe + `k` invariant (`INV`) probes + `k` domain (`DOM`) probes + `k - 1` composition probes (plus `1` final/selected rollout = `R = 4k` total rollouts, or `R = 4k` in `Ledger`).
- **Deliverable-shape invariance**: Never alter the target deliverable's format, schema, filename, or CLI/API contract.
- **Answer-free optimization**: Never inspect or leak held-out test answers or grader verdicts (`GRADER_VERDICT_MARKERS`).
- **Evidence-is-data boundary**: Treat `EXPERIENCE.md` priors as hypotheses; always re-verify against current workspace files and probe output.

## Workflow

### Step 1: Query Domain Priors (Optional)
If `.harness2/library` exists, query priors for the current domain before proposing edits:
```powershell
harness2-agy library query --root .harness2/library --domain <domain>
```

### Step 2: Propose (`k` INV + `k` DOM candidates)
Spawn parallel Antigravity subagents (or use `/swarm` with `workspace: "share"`):
- **`harness2-inv-editor`** (`k` distinct candidates): Propose deliverable-shape-invariant improvements (e.g., input validation, error handling, edge-case guards, verification rules).
- **`harness2-dom-editor`** (`k` distinct candidates): Propose domain-specific improvements (e.g., domain heuristics, schema/protocol checks, formatting invariants).

### Step 3: Probe (Answer-Free)
Run each candidate tree (`base`, `inv_0..k-1`, `dom_0..k-1`) on the task's answer-free probe input (never on held-out grader suites). Record probe outputs, diffs, and execution traces in the ContextTree.

### Step 4: Compose (`c_0 .. c_{k-1}` or `agg`)
Invoke **`harness2-composer`** to synthesize probe-verified improvements from the `INV` and `DOM` branches into `k` diverse candidate compositions (or a single aggregated candidate when `k=1`), then probe each composition.

### Step 5: Blind Selection
Invoke **`harness2-selector`** with anonymized candidate IDs (`cand_0`, `cand_1`, ...) — stripping branch names (`inv`, `dom`, `agg`) and any grader metadata — to pick the winning harness candidate (or `KEEP_BASE` if none improves over base).

### Step 6: Experience Reflection & Library Persistence (Sequential Mode)
After the task completes, reflect on causal `<edits>` and `<experience>` (never recording `confounded` or grader-leaking claims) and persist into `.harness2/library/<domain>/EXPERIENCE.md` + `INDEX.md`.

### Step 7: Validate
Always validate the resulting surface before finishing:
```powershell
harness2-agy validate . --surface antigravity
```
