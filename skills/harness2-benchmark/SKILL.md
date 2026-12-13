---
name: harness2-benchmark
description: >-
  Run zero-credential Harness² benchmarks (harness2-agy demo or bench) across all 6 factorized
  domains and interpret Base, INV-only, DOM-only, Parallel, Sequential, KEEP_BASE, R=4k, P=3k,
  diversity, report.html, and prior-guided Task-2 transfer. Use when asked to "run benchmark",
  "run harness2 demo", or "/harness2-benchmark".
---

# Harness² Benchmark — Demo & Verification Suite (v2.1.0)

Run deterministic, sandboxed (`python -I` + `scrub_env()`), zero-credential benchmarks across six factorized domains:
1. `accounting`: INV fixes null/string coercion; DOM fixes negative credits & credit memos; only Compose = 100%.
2. `devops_forensics`: INV fixes empty-line/stream safety; DOM fixes `ERROR`+`CRITICAL` & multiline stacks; only Compose = 100%.
3. `software_qa`: INV fixes deterministic key-order & strict key stripping; DOM fixes required nullable (`None`) retention; only Compose = 100%.
4. `security_hygiene`: INV fixes non-string safe traversal; DOM fixes Bearer/API-key/email redaction while preserving audit IDs; only Compose = 100%.
5. `regression_guard` (Adversarial `KEEP_BASE` track): Base already passes 100%; noisy candidates regress it; Blind Selection chooses `KEEP_BASE`.
6. `code_algorithms` (`interval_merger`): INV fixes unsorted/empty/single-element input safety & int coercion; DOM fixes touching/overlapping interval merge; only Compose = 100%.

## Running Benchmarks & Generating HTML Reports

```powershell
harness2-agy demo --output .tmp_demo --k 2
harness2-agy bench --output .tmp_bench --k 2 --modes parallel sequential
harness2-agy report --input .tmp_bench/report.json --html .tmp_bench/report.html
```

`bench` writes `report.json`, `report.md`, and the self-contained `report.html` dashboard in the output directory.

## Interpreting Benchmark Metrics

- **Base / INV-Only / DOM-Only**: Factorized baselines—proves neither axis alone solves multi-defect tasks (`0.0%`), while Composition (`Parallel` / `Sequential`) reaches `100.0%`.
- **Selected (`KEEP_BASE`)**: Blind Selection across `A..Z` + `KEEP_BASE` preserves `100.0%` on `regression_guard` when noisy edits would regress a passing base harness.
- **Budget (`R = 4k`, `P = 3k`)**: Exact rollouts (`4k`) and proposer sessions (`3k`) per task.
- **Diversity (`unique_trees`, `mean_jaccard_distance`)**: Confirms candidate proposals are genuinely distinct before composition.
- **Task-2 Transfer**: Measures prior-guided adaptation on a distinct Task-2 schema (`100.0%`) where verbatim Task-1 copying fails (`0.0%`).
