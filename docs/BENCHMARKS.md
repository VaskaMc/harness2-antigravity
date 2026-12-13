# Benchmarks & Custom `TaskAdapter` Guide

`harness2-antigravity` ships with a **deterministic, zero-credential benchmark suite** in `harness2_agy/benchmarks.py` so you can verify Harness²'s `R = 4k` / `P = 3k` recursion, blind selection, and cross-task Experience Library transfer locally without API keys or network access.

---

## 1. Running the Built-in Benchmarks

### Quick Demo
```bash
harness2-agy demo --output .tmp_demo --k 2
```

### Full Benchmark Suite
```bash
harness2-agy bench --output .tmp_bench --k 2 --modes parallel sequential
```

This writes two artifacts in `--output`:
- `report.json`: Machine-readable metrics (Base vs. Parallel vs. Sequential pass rates, `R`, `P`, `diversity`, and Experience Library transfer counts).
- `report.md`: Human-readable summary table.

---

## 2. Built-in Zero-Credential Domains

Each domain implements `TaskAdapter` with **2 sequential tasks** so both within-task recursion (Harness-level) and cross-task Experience Library transfer (Harnessing-level) are exercised:

| Domain | Adapter Class | Base Harness Bug | What Harness² Discovers |
| --- | --- | --- | --- |
| `accounting` | `AccountingLedgerAdapter` | `scripts/summarize.py` filters `if amount > 0`, silently dropping credits/refunds | Signed ledger reconciliation preserving both debits and credits + balance invariant check |
| `devops_forensics` | `ConfigForensicsAdapter` | Log parser misses multiline stack traces and applies the wrong severity threshold | Multiline stack aggregation + accurate severity filtering and root-cause extraction |
| `software_qa` | `ContractVerifyAdapter` | API contract checker fails on required nullable fields and permits unrequested extra fields | Strict JSON schema contract verification (nullable field handling + extra-field rejection) |

### `DeterministicProposer`
`DeterministicProposer` implements `ProposerProtocol` (`call(mission, context_dir, label, **kwargs) -> ProposerReply`):
- Produces genuinely diverse `inv` and `dom` proposals when `k > 1`.
- Synthesizes combined edits during `compose` (`agg*` / `c*`).
- Performs anonymized blind selection (`select.*`) using observable `RunView` outputs.
- Emits causal `<edits>` and `<experience>` reflections (`experience.*`) for `Library`.

---

## 3. Adding a Custom `TaskAdapter`

To benchmark your own domain, implement `TaskAdapter` from `harness2_agy.spec`:

```python
from pathlib import Path
from harness2_agy.spec import BenchPrompts, BenchSpec, RunView, TaskAdapter
from harness2_agy.tree import Tree


class MyDomainAdapter(TaskAdapter):
    domain = "my_domain"

    def spec(self) -> BenchSpec:
        return BenchSpec(
            domain=self.domain,
            tasks=("task_1", "task_2"),
            prompts=BenchPrompts(
                work="Inspect the workspace and fix the failing processor.",
                inv_levers="Add input validation and invariant checks.",
                dom_levers="Handle edge cases specific to my_domain.",
                yardstick="All expected outputs match reference invariants.",
                domain_guidance="Verify schema and numeric precision.",
                selection_checks="Prefer minimal, verifiable fixes.",
            ),
            leak_globs=("**/ground_truth*",),
        )

    def base_tree(self) -> Tree:
        return {
            "rules/AGENTS.md": "# Base Harness\nRun `scripts/process.py` carefully.\n",
            "scripts/process.py": "def run(x):\n    return x\n",
        }

    def run_task(self, task_id: str, tree: Tree, workdir: Path) -> RunView:
        # Execute the candidate tree in `workdir` and return observable evidence
        # (never include grader verdict markers like PASS/FAIL/SCORE in RunView).
        ...
```

### Anti-Leak Rules for Custom Adapters
1. **No forbidden words in `BenchPrompts`**: Avoid `benchmark`, `evaluation`, `grader`, `rubric`, and `score` in any prompt field (`BenchPrompts.__post_init__` raises `ValueError` if present).
2. **Isolate ground truth**: List any ground-truth or test-oracle globs in `BenchSpec.leak_globs`.
3. **Clean `RunView`**: Return factual execution outputs (stdout, stderr, exit code, artifact diffs)—never raw grader verdicts.
