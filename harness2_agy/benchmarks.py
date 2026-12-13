"""Deterministic zero-credential benchmarks, proposer, and suite runner."""

from __future__ import annotations

import json
import re
import textwrap
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .library import Library
from .recursion import ModeResult, run_mode
from .selection import reflect_experience, select_final
from .spec import BenchPrompts, BenchSpec, ProposerReply, RunView, TaskAdapter
from .surface import ANTIGRAVITY_SURFACE
from .tree import Tree, autotrigger, diversity, validate


@dataclass(frozen=True)
class BenchmarkTask:
    """Single deterministic task case for a benchmark domain."""

    task_id: str
    domain: str
    prompt: str
    payload: dict[str, Any]
    expected: dict[str, Any]


def _exec_script(tree: Tree, script_path: str, func_name: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Execute a pure-Python script from *tree* in an isolated namespace."""
    code = tree.get(script_path, "")
    if not code.strip():
        raise RuntimeError(f"Missing script {script_path}")
    ns: dict[str, Any] = {}
    exec(compile(code, script_path, "exec"), ns)  # noqa: S102
    fn = ns.get(func_name)
    if not callable(fn):
        raise TypeError(f"{script_path} does not define callable {func_name}()")
    result = fn(payload)
    if not isinstance(result, dict):
        raise TypeError(f"{func_name}() must return a dict")
    return result


class AccountingLedgerAdapter:
    """Signed transaction ledger reconciliation benchmark (domain='accounting')."""

    domain: str = "accounting"

    @staticmethod
    def seed_tree() -> Tree:
        return {
            "rules/AGENTS.md": (
                "# Accounting Harness\n"
                "Reconcile signed ledger transactions using scripts/summarize.py.\n"
            ),
            "scripts/summarize.py": (
                "def summarize(payload):\n"
                "    txns = payload.get('transactions', [])\n"
                "    # Bug: filters out negative credit entries\n"
                "    positive = [t for t in txns if t['amount'] > 0]\n"
                "    net = round(sum(t['amount'] for t in positive), 2)\n"
                "    return {'net': net, 'count': len(positive)}\n"
            ),
        }

    @staticmethod
    def tasks() -> tuple[BenchmarkTask, ...]:
        return (
            BenchmarkTask(
                task_id="acct-q1",
                domain="accounting",
                prompt="Reconcile Q1 signed ledger transactions (debits positive, credits negative).",
                payload={
                    "transactions": [
                        {"id": "t1", "amount": 150.00},
                        {"id": "t2", "amount": -45.50},
                        {"id": "t3", "amount": 80.25},
                        {"id": "t4", "amount": -20.00},
                    ]
                },
                expected={"net": 164.75, "count": 4},
            ),
            BenchmarkTask(
                task_id="acct-q2",
                domain="accounting",
                prompt="Reconcile Q2 signed ledger with fee reversals and credit memos.",
                payload={
                    "transactions": [
                        {"id": "t5", "amount": 500.00},
                        {"id": "t6", "amount": -125.75},
                        {"id": "t7", "amount": -74.25},
                        {"id": "t8", "amount": 0.00},
                    ]
                },
                expected={"net": 300.00, "count": 4},
            ),
        )

    def run(self, task: object, tree: Tree, *, seed: int = 0) -> RunView:
        bt = task if isinstance(task, BenchmarkTask) else self.tasks()[seed % 2]
        try:
            actual = _exec_script(tree, "scripts/summarize.py", "summarize", bt.payload)
            ok = actual == bt.expected
            err = (
                ""
                if ok
                else f"Ledger mismatch: net={actual.get('net')} count={actual.get('count')} (credits or zero entries omitted)"
            )
            return RunView(
                task_id=bt.task_id,
                prompt=bt.prompt,
                output=json.dumps(actual, sort_keys=True),
                trace=f"Executed scripts/summarize.py on {len(bt.payload['transactions'])} entries",
                passed=ok,
                error=err,
                tool_calls=1,
                tokens=140,
                latency_s=0.02,
            )
        except Exception as exc:  # noqa: BLE001
            return RunView(
                task_id=bt.task_id,
                prompt=bt.prompt,
                output="",
                trace="Execution failed",
                passed=False,
                error=str(exc),
                tool_calls=1,
                tokens=90,
                latency_s=0.01,
            )


class ConfigForensicsAdapter:
    """Service config & incident log root-cause summary (domain='devops_forensics')."""

    domain: str = "devops_forensics"

    @staticmethod
    def seed_tree() -> Tree:
        return {
            "rules/AGENTS.md": (
                "# DevOps Forensics Harness\n"
                "Inspect incident logs using scripts/analyze_logs.py.\n"
            ),
            "scripts/analyze_logs.py": (
                "def analyze(payload):\n"
                "    lines = payload.get('log', '').splitlines()\n"
                "    # Bug: only checks CRITICAL and drops indented multiline stack frames\n"
                "    hits = [ln for ln in lines if ln.startswith('CRITICAL')]\n"
                "    return {'events': hits, 'stacks': []}\n"
            ),
        }

    @staticmethod
    def tasks() -> tuple[BenchmarkTask, ...]:
        return (
            BenchmarkTask(
                task_id="devops-inc1",
                domain="devops_forensics",
                prompt="Extract ERROR/CRITICAL events and their multiline stack traces from service log.",
                payload={
                    "log": (
                        "INFO startup complete\n"
                        "ERROR db_pool exhausted\n"
                        "  at connect(pool.py:42)\n"
                        "  at handle(api.py:19)\n"
                        "CRITICAL circuit_breaker open\n"
                    )
                },
                expected={
                    "events": ["ERROR db_pool exhausted", "CRITICAL circuit_breaker open"],
                    "stacks": ["at connect(pool.py:42) | at handle(api.py:19)"],
                },
            ),
            BenchmarkTask(
                task_id="devops-inc2",
                domain="devops_forensics",
                prompt="Summarize config reload incident with multiline traceback and ERROR severity.",
                payload={
                    "log": (
                        "WARN cache cold\n"
                        "ERROR invalid_tls_cert\n"
                        "  at load_pem(tls.py:88)\n"
                        "INFO retrying\n"
                    )
                },
                expected={
                    "events": ["ERROR invalid_tls_cert"],
                    "stacks": ["at load_pem(tls.py:88)"],
                },
            ),
        )

    def run(self, task: object, tree: Tree, *, seed: int = 0) -> RunView:
        bt = task if isinstance(task, BenchmarkTask) else self.tasks()[seed % 2]
        try:
            actual = _exec_script(tree, "scripts/analyze_logs.py", "analyze", bt.payload)
            ok = actual == bt.expected
            err = (
                ""
                if ok
                else "Log parser missed ERROR severity lines or dropped indented multiline stack frames"
            )
            return RunView(
                task_id=bt.task_id,
                prompt=bt.prompt,
                output=json.dumps(actual, sort_keys=True),
                trace="Executed scripts/analyze_logs.py",
                passed=ok,
                error=err,
                tool_calls=1,
                tokens=160,
                latency_s=0.02,
            )
        except Exception as exc:  # noqa: BLE001
            return RunView(
                task_id=bt.task_id,
                prompt=bt.prompt,
                output="",
                trace="Execution failed",
                passed=False,
                error=str(exc),
                tool_calls=1,
                tokens=90,
                latency_s=0.01,
            )


class ContractVerifyAdapter:
    """Strict JSON API response contract checker (domain='software_qa')."""

    domain: str = "software_qa"

    @staticmethod
    def seed_tree() -> Tree:
        return {
            "rules/AGENTS.md": (
                "# Software QA Harness\n"
                "Format strict API contract responses using scripts/format_response.py.\n"
            ),
            "scripts/format_response.py": (
                "def format_response(payload):\n"
                "    required = payload.get('required', [])\n"
                "    data = payload.get('data', {})\n"
                "    # Bug: drops nullable fields when None and injects unrequested _debug field\n"
                "    out = {k: data[k] for k in required if data.get(k) is not None}\n"
                "    out['_debug'] = True\n"
                "    return out\n"
            ),
        }

    @staticmethod
    def tasks() -> tuple[BenchmarkTask, ...]:
        return (
            BenchmarkTask(
                task_id="qa-api1",
                domain="software_qa",
                prompt="Produce strict JSON API response preserving required nullable fields without extra keys.",
                payload={
                    "required": ["id", "deleted_at", "status"],
                    "data": {"id": "u-1", "deleted_at": None, "status": "active", "internal_note": "skip"},
                },
                expected={"id": "u-1", "deleted_at": None, "status": "active"},
            ),
            BenchmarkTask(
                task_id="qa-api2",
                domain="software_qa",
                prompt="Validate strict API contract with multiple nullable fields and no debug metadata.",
                payload={
                    "required": ["order_id", "cancel_reason", "shipped_at"],
                    "data": {"order_id": "o-9", "cancel_reason": None, "shipped_at": None, "trace_id": "x"},
                },
                expected={"order_id": "o-9", "cancel_reason": None, "shipped_at": None},
            ),
        )

    def run(self, task: object, tree: Tree, *, seed: int = 0) -> RunView:
        bt = task if isinstance(task, BenchmarkTask) else self.tasks()[seed % 2]
        try:
            actual = _exec_script(tree, "scripts/format_response.py", "format_response", bt.payload)
            ok = actual == bt.expected
            err = (
                ""
                if ok
                else "Contract violation: required nullable fields omitted or unrequested extra keys present"
            )
            return RunView(
                task_id=bt.task_id,
                prompt=bt.prompt,
                output=json.dumps(actual, sort_keys=True),
                trace="Executed scripts/format_response.py",
                passed=ok,
                error=err,
                tool_calls=1,
                tokens=150,
                latency_s=0.02,
            )
        except Exception as exc:  # noqa: BLE001
            return RunView(
                task_id=bt.task_id,
                prompt=bt.prompt,
                output="",
                trace="Execution failed",
                passed=False,
                error=str(exc),
                tool_calls=1,
                tokens=90,
                latency_s=0.01,
            )


def _fixed_script_for_domain(domain: str) -> tuple[str, str]:
    if domain == "accounting":
        code = textwrap.dedent(
            """
            def summarize(payload):
                txns = payload.get('transactions', [])
                net = round(sum(float(t['amount']) for t in txns), 2)
                return {'net': net, 'count': len(txns)}
            """
        ).lstrip("\n")
        return ("scripts/summarize.py", code)
    if domain == "devops_forensics":
        code = textwrap.dedent(
            """
            def analyze(payload):
                lines = payload.get('log', '').splitlines()
                events = []
                stacks = []
                cur_stack = []
                for ln in lines:
                    if ln.startswith('ERROR') or ln.startswith('CRITICAL'):
                        if cur_stack:
                            stacks.append(' | '.join(cur_stack))
                            cur_stack = []
                        events.append(ln)
                    elif ln.startswith('  ') and events:
                        cur_stack.append(ln.strip())
                    else:
                        if cur_stack:
                            stacks.append(' | '.join(cur_stack))
                            cur_stack = []
                if cur_stack:
                    stacks.append(' | '.join(cur_stack))
                return {'events': events, 'stacks': stacks}
            """
        ).lstrip("\n")
        return ("scripts/analyze_logs.py", code)
    code = textwrap.dedent(
        """
        def format_response(payload):
            required = payload.get('required', [])
            data = payload.get('data', {})
            return {k: data.get(k, None) for k in required}
        """
    ).lstrip("\n")
    return ("scripts/format_response.py", code)


class DeterministicProposer:
    """Zero-credential deterministic proposer supporting INV/DOM, compose, select, and reflection."""

    def _detect_domain(self, prompt: str) -> str:
        lower = prompt.lower()
        if "accounting" in lower or "summarize.py" in lower or "ledger" in lower:
            return "accounting"
        if "devops_forensics" in lower or "analyze_logs.py" in lower or "incident" in lower:
            return "devops_forensics"
        return "software_qa"

    def _variant_index(self, label: str, prompt: str) -> int:
        m = re.search(r"(\d+)$", label)
        if m:
            return int(m.group(1))
        m2 = re.search(r"Round:\s*(\d+)", prompt)
        if m2:
            return int(m2.group(1))
        return 0

    def _build_candidate_tree(self, domain: str, variant: int, stage: str) -> Tree:
        script_path, script_code = _fixed_script_for_domain(domain)
        skill_base = {
            "accounting": "signed-reconcile",
            "devops_forensics": "stack-forensics",
            "software_qa": "strict-contract",
        }[domain]

        if stage.startswith(("parallel-agg", "seq-synth", "agg", "c")):
            skill_name = skill_base
            tree: Tree = {
                "rules/AGENTS.md": (
                    f"# {domain} Harness\n"
                    f"- When handling {domain} tasks, load the `{skill_name}` skill.\n"
                    f"- Always run `python {script_path}` deterministically.\n"
                ),
                f"skills/{skill_name}/SKILL.md": (
                    f"---\nname: {skill_name}\ndescription: General {domain} verification workflow.\n---\n"
                    f"# {skill_name}\nUse `python {script_path}` and preserve all invariants.\n"
                ),
                script_path: script_code,
            }
            return autotrigger(tree, ANTIGRAVITY_SURFACE)

        # Genuine structural diversity across k > 1 branches/rounds
        mod = variant % 3
        if mod == 0:
            skill_name = f"{skill_base}-v0"
            tree = {
                "rules/AGENTS.md": (
                    f"# {domain} Harness (Branch 0)\n"
                    f"- When handling {domain} tasks, load the `{skill_name}` skill.\n"
                ),
                f"skills/{skill_name}/SKILL.md": (
                    f"---\nname: {skill_name}\ndescription: Invariant-first {domain} workflow.\n---\n"
                    f"Run `python {script_path}`.\n"
                ),
                script_path: script_code,
            }
        elif mod == 1:
            skill_name = f"{skill_base}-v1"
            tree = {
                "rules/AGENTS.md": (
                    f"# {domain} Harness (Branch 1)\n"
                    f"- When handling {domain} tasks, load the `{skill_name}` skill.\n"
                ),
                f"skills/{skill_name}/SKILL.md": (
                    f"---\nname: {skill_name}\ndescription: Subagent-backed {domain} workflow.\n---\n"
                    f"Delegate checks after running `python {script_path}`.\n"
                ),
                f"agents/{domain}-verifier.md": (
                    f"---\nname: {domain}-verifier\ndescription: Verifies {domain} outputs.\n---\n"
                    f"Verify output schema without hardcoding values.\n"
                ),
                script_path: script_code,
            }
        else:
            skill_name = f"{skill_base}-v2"
            tree = {
                "rules/AGENTS.md": (
                    f"# {domain} Harness (Branch 2)\n"
                    f"- When handling {domain} tasks, load the `{skill_name}` skill.\n"
                ),
                f"skills/{skill_name}/SKILL.md": (
                    f"---\nname: {skill_name}\ndescription: Hook-guarded {domain} workflow.\n---\n"
                    f"Run `python {script_path}` and validate invariants.\n"
                ),
                "scripts/precheck.py": "def precheck():\n    return True\n",
                script_path: script_code,
            }
        return autotrigger(tree, ANTIGRAVITY_SURFACE)

    def call(
        self,
        mission: str,
        context_dir: Path | str | None = None,
        label: str = "",
        **kwargs: Any,
    ) -> ProposerReply:
        """Execute a deterministic proposer step for *label*."""
        stage = label or str(kwargs.get("stage", ""))
        lower_stage = stage.lower()

        if lower_stage.startswith("select"):
            tags = re.findall(r"Candidate\s+([A-Z]+)\s*:", mission)
            chosen = tags[0] if tags else "A"
            return ProposerReply(
                tree={},
                raw_text=f"CHOICE: {chosen}\nSelected {chosen} for clean structure and lowest always-on bytes.",
                rationale=f"Selected {chosen} for clean structure.",
                input_tokens=80,
                output_tokens=25,
                cost_usd=0.0005,
            )

        if lower_stage.startswith("experience"):
            domain = self._detect_domain(mission)
            lesson = {
                "accounting": "Include all signed transactions (both positive debits and negative credits) when reconciling ledgers.",
                "devops_forensics": "Capture both ERROR and CRITICAL severities and preserve indented multiline stack frames.",
                "software_qa": "Preserve all required keys including explicit null values and omit unrequested debug metadata.",
            }[domain]
            raw = (
                f"<edits>Updated deterministic script and added modular {domain} skill.</edits>\n"
                f"<experience>{lesson}</experience>\n"
                f"Confidence: high"
            )
            return ProposerReply(
                tree={},
                raw_text=raw,
                rationale=lesson,
                input_tokens=90,
                output_tokens=40,
                cost_usd=0.0006,
            )

        domain = self._detect_domain(mission)
        variant = self._variant_index(stage, mission)
        tree = self._build_candidate_tree(domain, variant, stage)
        return ProposerReply(
            tree=tree,
            raw_text=f"Proposed {domain} harness ({stage})",
            rationale=f"Fixed {domain} edge-case handling via deterministic script and skill.",
            input_tokens=150,
            output_tokens=180,
            cost_usd=0.0012,
        )

    def __call__(self, prompt: str, *, stage: str = "") -> ProposerReply:
        """ProposerProtocol entrypoint."""
        return self.call(prompt, None, stage)


def _domain_specs() -> list[tuple[BenchSpec, TaskAdapter, Tree]]:
    return [
        (
            BenchSpec(
                name="accounting-ledger",
                domain="accounting",
                prompts=BenchPrompts(
                    work="Reconcile signed transaction ledgers accurately.",
                    inv_levers="Keep rules/AGENTS.md concise and add a modular skill.",
                    dom_levers="Handle negative credits and zero-amount entries.",
                    yardstick="Net total and transaction count match all ledger rows.",
                ),
                tasks=AccountingLedgerAdapter.tasks(),
            ),
            AccountingLedgerAdapter(),
            AccountingLedgerAdapter.seed_tree(),
        ),
        (
            BenchSpec(
                name="devops-forensics",
                domain="devops_forensics",
                prompts=BenchPrompts(
                    work="Extract incident events and multiline stack traces from service logs.",
                    inv_levers="Keep rules/AGENTS.md concise and use deterministic scripts.",
                    dom_levers="Include ERROR and CRITICAL lines plus indented stack frames.",
                    yardstick="All matching severity lines and stack traces are captured.",
                ),
                tasks=ConfigForensicsAdapter.tasks(),
            ),
            ConfigForensicsAdapter(),
            ConfigForensicsAdapter.seed_tree(),
        ),
        (
            BenchSpec(
                name="software-qa",
                domain="software_qa",
                prompts=BenchPrompts(
                    work="Produce strict JSON API contract responses.",
                    inv_levers="Keep rules/AGENTS.md concise and validate output keys.",
                    dom_levers="Preserve required nullable fields and exclude unrequested keys.",
                    yardstick="Output keys match required contract schema exactly.",
                ),
                tasks=ContractVerifyAdapter.tasks(),
            ),
            ContractVerifyAdapter(),
            ContractVerifyAdapter.seed_tree(),
        ),
    ]


def _eval_pass_rate(adapter: TaskAdapter, tasks: tuple[object, ...], tree: Tree) -> float:
    if not tasks:
        return 0.0
    passed = 0
    for idx, t in enumerate(tasks):
        rv = adapter.run(t, tree, seed=idx)
        if rv.passed:
            passed += 1
    return passed / len(tasks)


def run_benchmark_suite(
    output_dir: Path | str,
    *,
    k: int = 2,
    modes: tuple[str, ...] = ("parallel", "sequential"),
) -> dict[str, Any]:
    """Run Base vs Harness2 (parallel/sequential) across all 3 domains and write reports."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    lib = Library(out / "library")
    proposer = DeterministicProposer()

    domain_reports: list[dict[str, Any]] = []
    for spec, adapter, seed_tree in _domain_specs():
        base_rate = _eval_pass_rate(adapter, spec.tasks, seed_tree)
        task1_spec = BenchSpec(
            name=spec.name,
            domain=spec.domain,
            prompts=spec.prompts,
            tasks=(spec.tasks[0],),
            surface=spec.surface,
        )

        mode_stats: dict[str, dict[str, Any]] = {}
        candidate_trees: list[Tree] = []
        for mode in modes:
            res: ModeResult = run_mode(mode, task1_spec, seed_tree, proposer, adapter, k=k)
            validate(res.tree, spec.surface)
            branch_trees = [st.tree for st in res.stages]
            div = diversity(branch_trees, spec.surface)
            rate = _eval_pass_rate(adapter, spec.tasks, res.tree)
            candidate_trees.append(res.tree)
            mode_stats[mode] = {
                "pass_rate": round(rate, 4),
                "R": res.ledger.R,
                "P": res.ledger.P,
                "expected_R": 4 * k,
                "expected_P": 3 * k,
                "usd": round(res.ledger.usd, 6),
                "diversity": div,
            }

        sel = select_final(task1_spec, candidate_trees, proposer, seed=f"{spec.domain}-k{k}")
        exp = reflect_experience(task1_spec, seed_tree, sel.tree, proposer)
        lib.add(
            spec.domain,
            f"{spec.name}-task1",
            sel.tree,
            surface=spec.surface,
            experience=exp,
            confidence=exp.get("confidence", "high"),
        )

        # Cross-task Experience Library transfer check on task 2
        task2 = spec.tasks[1]
        task2_prompt = task2.prompt if isinstance(task2, BenchmarkTask) else str(task2)
        hits = lib.query(task2_prompt, top_k=3, min_confidence="low", domain=spec.domain)
        transferred_rate = 0.0
        if hits:
            transferred_tree = lib.tree_of(str(hits[0]["id"]), surface=spec.surface)
            transferred_rate = _eval_pass_rate(adapter, (task2,), transferred_tree)

        domain_reports.append(
            {
                "domain": spec.domain,
                "name": spec.name,
                "base_pass_rate": round(base_rate, 4),
                "modes": mode_stats,
                "selected_tag": sel.tag,
                "library_transfer": {
                    "query_hits": len(hits),
                    "task2_pass_rate": round(transferred_rate, 4),
                    "experience_summary": exp.get("summary", ""),
                },
            }
        )

    avg_base = round(sum(d["base_pass_rate"] for d in domain_reports) / len(domain_reports), 4)
    avg_modes: dict[str, float] = {}
    for mode in modes:
        avg_modes[mode] = round(
            sum(d["modes"][mode]["pass_rate"] for d in domain_reports) / len(domain_reports),
            4,
        )

    report: dict[str, Any] = {
        "k": k,
        "modes": list(modes),
        "expected_R": 4 * k,
        "expected_P": 3 * k,
        "overall": {
            "base_pass_rate": avg_base,
            "mode_pass_rates": avg_modes,
            "library_entries": len(lib.entries()),
        },
        "domains": domain_reports,
    }

    (out / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")

    md_lines = [
        "# Harness² Benchmark Report",
        "",
        f"- **k**: `{k}` (`R = 4k = {4 * k}`, `P = 3k = {3 * k}`)",
        f"- **Base Pass Rate**: `{avg_base:.1%}`",
    ]
    for mode in modes:
        md_lines.append(f"- **{mode.capitalize()} Pass Rate**: `{avg_modes[mode]:.1%}`")
    md_lines.extend(
        [
            f"- **Experience Library Entries**: `{len(lib.entries())}`",
            "",
            "| Domain | Base | " + " | ".join(m.capitalize() for m in modes) + " | R / P | Unique Trees | Task-2 Transfer |",
            "| --- | ---: | " + " | ".join("---:" for _ in modes) + " | :---: | ---: | ---: |",
        ]
    )
    for d in domain_reports:
        first_mode = modes[0]
        rp = f"{d['modes'][first_mode]['R']} / {d['modes'][first_mode]['P']}"
        uniq = d["modes"][first_mode]["diversity"]["unique_trees"]
        mode_cells = " | ".join(f"{d['modes'][m]['pass_rate']:.1%}" for m in modes)
        t2 = f"{d['library_transfer']['task2_pass_rate']:.1%}"
        md_lines.append(
            f"| `{d['domain']}` | {d['base_pass_rate']:.1%} | {mode_cells} | {rp} | {uniq} | {t2} |"
        )
    (out / "report.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return report


def run_demo(output_dir: Path | str, *, k: int = 2) -> dict[str, Any]:
    """Run a quick deterministic demonstration across all 3 benchmark domains."""
    return run_benchmark_suite(output_dir, k=k, modes=("parallel", "sequential"))
