---
name: harness2-benchmark
description: >-
  Run zero-credential Harness² benchmarks (harness2-agy demo or bench) across all 5 factorized
  domains and interpret Base, INV-only, DOM-only, Parallel, Sequential, KEEP_BASE, R=4k, P=3k,
  diversity, and prior-guided Task-2 transfer. Use when asked to "run benchmark", "run harness2
  demo", or "/harness2-benchmark".
---

# Harness² Benchmark — Demo & Verification Suite (v2.0.0)

Run deterministic, sandboxed (`python -I` + `scrub_env()`), zero-credential benchmarks across five factorized domains:
1. `accounting`: INV fixes null/string coercion; DOM fixes negative credits & credit memos; only Compose = 100%.
2. `devops_forensics`: INV fixes empty-line/stream safety; DOM fixes `ERROR`+`CRITICAL` & multiline stacks; only Compose = 100%.
3. `software_qa`: INV fixes deterministic key-order & strict key stripping; DOM fixes required nullable (`None`) retention; only Compose = 100%.
4. `security_hygiene`: INV fixes non-string safe traversal; DOM fixes Bearer/API-key/email redaction while preserving audit IDs; only Compose = 100%.
5. `regression_guard` (Adversarial `KEEP_BASE` track): Base already passes 100%; noisy candidates regress it; Blind Selection chooses `KEEP_BASE`.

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

- **Factorized Pass Rates**: Compares `Base`, `INV-only`, `DOM-only`, `Parallel`, `Sequential`, and `KEEP_BASE` regression resistance.
- **Budget Identity (`R = 4k`, `P = 3k`)**: Confirms `rollouts == 4 * k` and `proposer_sessions == 3 * k` per task (plus tracked `aux_sessions`).
- **Diversity**: Reports `unique_trees` and `mean_jaccard_distance` for every mode.
- **Prior-Guided Task-2 Transfer**: Task 2 uses a distinct script/schema interface from Task 1 so verbatim tree copying fails (`0%`); the proposer must query `Library` (`EXPERIENCE.md` cues) to adapt Task 2's fresh seed tree to `100%`.
