# Smoke & Verification Suite + Custom `TaskAdapter` Guide (v2.2.0)

`harness2-antigravity` includes a **deterministic, zero-credential Smoke & Verification Suite** in `harness2_agy/benchmarks.py` to verify Harness²'s 2-axis Propose–Probe–Compose engine over harness **`Tree`** objects (normalized `dict[str, str]` file maps) and **`ContextTree`** directories (sanitized workspace snapshots), **`R = 4k` / `P = 3k`** budget identity (`R` rollouts, `P` proposer sessions), **`diversity`** (`unique_trees` and `mean_jaccard_distance` across candidates), `KEEP_BASE` regression resistance, and prior-guided Experience Library transfer locally without API keys or network access.

---

## 1. Running the Suite

```bash
# Quick deterministic demo (k=2)
harness2-agy demo --output .tmp_demo --k 2

# Full 6-domain smoke & verification suite
harness2-agy bench --output .tmp_bench --k 2 --modes parallel sequential

# Re-render HTML dashboard from an existing report.json
harness2-agy report --input .tmp_bench/report.json --html .tmp_bench/report.html
```

Outputs in `--output` (executed across domains in parallel via `ThreadPoolExecutor` with deterministic ordering and dynamic mode columns):
- `report.json`: Base, INV-only, DOM-only, Parallel, Sequential, `KEEP_BASE` rate, `R=4k`, `P=3k`, `aux_sessions`, `diversity` for every mode, and Task-2 prior-guided transfer metrics.
- `report.md`: Human-readable summary table (`render_markdown_report`).
- `report.html`: Zero-dependency self-contained HTML dashboard (`render_html_report`) with `html.escape()`, inline SVG bar charts, `KEEP_BASE` badges, and light/dark CSS.

### Subprocess Sandbox & Probe/Oracle Separation
- **Sandboxed Execution (`_exec_script_sandboxed`)**: Candidate scripts run in an isolated subprocess (`python -I` with `scrub_env()`, temporary `cwd`, and `timeout`), communicating over JSON stdin/stdout.
- **Strict Probe/Oracle Separation**: `adapter.run()` executes the candidate and returns observable **`RunView`** evidence (factual `output`, `trace`, `error`, `exit_code`, `artifacts`) **without** comparing against `expected` or leaking oracle hints into `RunView.error`. `adapter.grade(task, run_view)` grades strictly outside recursion and blind selection.

---

## 2. Built-in 6 Factorized Domains

Domains 1–4 and 6 are **factorized**—meaning each task splits into two independent defects (**Invariant** vs **Domain**) so that **neither INV-only nor DOM-only reaches 100%**; only **Compose** (combining both axes) achieves `100%`. Domain 5 tests adversarial regression resistance (`KEEP_BASE`). Each domain also includes a distinct **Task 2** schema/script interface so verbatim Task-1 tree copying fails (`0%`), requiring `Library` prior-guided adaptation (`EXPERIENCE.md`) to reach `100%`.

| # | Domain | INV Axis Fix | DOM Axis Fix | Compose / Selection Result |
| --- | --- | --- | --- | --- |
| 1 | `accounting` | Null / string amount coercion | Negative credits & credit memos | Only Compose = `100%` |
| 2 | `devops_forensics` | Empty-line / stream safety | `ERROR`+`CRITICAL` & multiline stacks | Only Compose = `100%` |
| 3 | `software_qa` | Deterministic key order & strict stripping | Required nullable (`None`) field retention | Only Compose = `100%` |
| 4 | `security_hygiene` | Non-string safe traversal | Bearer/API-key/email redaction preserving audit IDs | Only Compose = `100%` |
| 5 | `regression_guard` | Adversarial `KEEP_BASE` track | Base already passes `100%`; noisy candidates regress | Blind Selection chooses `CHOICE: KEEP_BASE` (`100%`) |
| 6 | `code_algorithms` (`interval_merger`) | Unsorted/empty/single-element safety & int coercion | Touching/overlapping interval merge (`[1,3],[3,5] -> [1,5]`) | Only Compose = `100%`; Task-2 `merge_windows` = `100%` |

---

## 3. Writing a Custom `TaskAdapter` & `ProposerProtocol`

Implement `TaskAdapter`, `BenchSpec`, `BenchPrompts`, and `ProposerProtocol` from `harness2_agy.spec`:

```python
from pathlib import Path
from harness2_agy.spec import (
    BenchPrompts,
    BenchSpec,
    ProposerProtocol,
    ProposerReply,
    RunView,
    TaskAdapter,
)
from harness2_agy.tree import Tree


class MyDomainAdapter(TaskAdapter):
    def spec(self) -> BenchSpec:
        return BenchSpec(
            name="my_domain_smoke",
            domain="my_domain",
            prompts=BenchPrompts(
                work="Inspect the workspace and fix the failing processor.",
                inv_levers="Add input validation and invariant checks.",
                dom_levers="Handle edge cases specific to my_domain.",
                yardstick="All expected outputs match reference invariants.",
                domain_guidance="Verify schema and numeric precision.",
                selection_checks="Prefer minimal, verifiable fixes; choose KEEP_BASE if base is already clean.",
            ),
            leak_globs=("**/ground_truth*",),
            canary_tokens=("CANARY_DO_NOT_LEAK",),
        )

    def tasks(self) -> list[str]:
        return ["task_1", "task_2"]

    def base_tree(self) -> Tree:
        return {
            "rules/AGENTS.md": "# Base Harness\nRun `scripts/process.py` carefully.\n",
            "scripts/process.py": "def run(x):\n    return x\n",
        }

    def run(self, task: object, tree: Tree, *, seed: int = 0) -> RunView:
        # Execute candidate in isolated subprocess and return observable RunView (no oracle checks!).
        return RunView(task_id=str(task), output="...", exit_code=0)

    def grade(self, task: object, run_view: RunView) -> bool:
        # Grade strictly outside recursion/selection.
        return "expected" in run_view.output


class MyProposer(ProposerProtocol):
    def __call__(
        self, prompt: str, *, stage: str = "", context_dir: Path | None = None
    ) -> ProposerReply:
        ...
```

### Anti-Leak Rules
1. **Word-boundary check**: `BenchPrompts` rejects `\b(benchmark|evaluation|grader|rubric|score)\b`.
2. **Ground-truth isolation**: List oracle globs in `BenchSpec.leak_globs` and optional sentinel strings in `BenchSpec.canary_tokens`.
3. **Clean `RunView`**: Never compare against `expected` or embed verdict markers inside `adapter.run()`.
