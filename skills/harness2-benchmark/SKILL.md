---
name: harness2-benchmark
description: >-
  Run zero-credential Harness² benchmarks (harness2-agy demo or bench) and interpret Base vs
  Parallel vs Sequential pass rates, R=4k, P=3k budget accounting, diversity, and cross-task
  library transfer. Use when asked to "run benchmark", "run harness2 demo", or "/harness2-benchmark".
---

# Harness² Benchmark — Demo & Evaluation Suite

Run deterministic, zero-credential benchmarks to measure how Harness² improves pass rates from **Base** -> **Parallel** -> **Sequential** (with Experience Library transfer) across three built-in domains:
1. `accounting`: Signed transaction ledger reconciliation.
2. `devops_forensics`: Service config & multiline incident log root-cause summary.
3. `software_qa`: Strict JSON API response contract verification.

## Running Benchmarks

### Quick Demo
```powershell
harness2-agy demo --output .tmp_demo --k 2
```

### Full Benchmark Suite
```powershell
harness2-agy bench --output .tmp_bench --k 2 --modes parallel sequential
```

This writes `report.json` and `report.md` in the output directory.

## Interpreting `report.md` & `report.json`

- **Base vs Parallel vs Sequential Pass Rates**:
  - `Base`: Unmodified starter harness on each task.
  - `Parallel`: Task-level Propose–Probe–Compose (`k` candidates) without cross-task memory.
  - `Sequential`: Harnessing-level recursion where task 1's causal `<experience>` is persisted to the Experience Library and queried for task 2 in the same domain.
- **Budget Identity (`R = 4k`, `P = 3k`)**:
  - Confirm `probe_rollouts == 3 * k` and `total_rollouts == 4 * k` per task.
- **Diversity**:
  - Measures structural/textual distinctness across the `k` `INV` and `DOM` proposals so the Composer and Blind Selector have genuine alternatives.
- **Cross-Task Transfer**:
  - Tracks how many `EXPERIENCE.md` entries were retained/reused and whether Sequential outperforms or accelerates convergence on follow-up tasks.
