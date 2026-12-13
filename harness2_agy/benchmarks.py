"""Deterministic zero-credential sandboxed benchmarks, proposer, and suite runner."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import textwrap
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .library import Library
from .proposers import scrub_env
from .recursion import ModeResult, run_mode
from .report import render_html_report, render_markdown_report
from .selection import reflect_experience, select_final
from .spec import BenchPrompts, BenchSpec, ProposerReply, RunView
from .surface import ANTIGRAVITY_SURFACE
from .tree import Tree, autotrigger, diversity, normalize_rel, validate

_SANDBOX_RUNNER = textwrap.dedent(
    """
    import importlib.util
    import json
    import sys
    from pathlib import Path

    script_path = sys.argv[1]
    func_name = sys.argv[2]
    payload = json.load(sys.stdin)
    spec = importlib.util.spec_from_file_location("target_mod", Path(script_path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {script_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    fn = getattr(mod, func_name)
    result = fn(payload)
    if not isinstance(result, dict):
        raise TypeError(f"{func_name}() must return a dict")
    print(json.dumps(result, sort_keys=True))
    """
).lstrip("\n")


@dataclass(frozen=True)
class BenchmarkTask:
    """Single deterministic task case for a benchmark domain."""

    task_id: str
    domain: str
    prompt: str
    script_path: str
    func_name: str
    payload: dict[str, Any]
    expected: dict[str, Any]


def _exec_script_sandboxed(
    tree: Tree,
    script_path: str,
    func_name: str,
    payload: dict[str, Any],
    *,
    timeout: float = 5.0,
) -> dict[str, Any]:
    """Execute a pure-Python script from *tree* in an isolated `-I` subprocess."""
    norm_script = normalize_rel(script_path)
    if norm_script not in tree or not tree[norm_script].strip():
        raise FileNotFoundError(f"Missing script {norm_script}")

    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        for rel, content in tree.items():
            clean_rel = normalize_rel(rel)
            if clean_rel.endswith(".py"):
                dest = root / clean_rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(content, encoding="utf-8")

        proc = subprocess.run(
            [sys.executable, "-I", "-c", _SANDBOX_RUNNER, norm_script, func_name],
            input=json.dumps(payload),
            cwd=tmpdir,
            env=scrub_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=timeout,
            check=False,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or f"exit_code={proc.returncode}").strip()
            raise RuntimeError(err[:500])
        out = json.loads(proc.stdout)
        if not isinstance(out, dict):
            raise TypeError(f"{func_name}() must return a JSON object")
        return out


class _BaseSandboxedAdapter:
    """Shared probe/oracle-separated runner & grader for sandboxed domain adapters."""

    domain: str = ""

    def run(self, task: object, tree: Tree, *, seed: int = 0) -> RunView:
        """Execute *task* against *tree* without touching or leaking expected outputs."""
        bt = task if isinstance(task, BenchmarkTask) else self.tasks()[seed % len(self.tasks())]  # type: ignore[attr-defined]
        try:
            actual = _exec_script_sandboxed(tree, bt.script_path, bt.func_name, bt.payload)
            return RunView(
                task_id=bt.task_id,
                prompt=bt.prompt,
                output=json.dumps(actual, sort_keys=True),
                trace=f"Executed {bt.script_path}:{bt.func_name} in isolated subprocess",
                passed=None,
                error="",
                exit_code=0,
                tool_calls=1,
                tokens=140,
                latency_s=0.03,
            )
        except Exception as exc:  # noqa: BLE001
            return RunView(
                task_id=bt.task_id,
                prompt=bt.prompt,
                output="",
                trace=f"Subprocess execution failed for {bt.script_path}:{bt.func_name}",
                passed=None,
                error=str(exc),
                exit_code=1,
                tool_calls=1,
                tokens=90,
                latency_s=0.02,
            )

    def grade(self, task: object, run_view: RunView) -> bool:
        """Oracle grader strictly outside recursion and blind selection."""
        bt = task if isinstance(task, BenchmarkTask) else self.tasks()[0]  # type: ignore[attr-defined]
        if run_view.exit_code != 0 or not run_view.output.strip():
            return False
        try:
            actual = json.loads(run_view.output)
        except json.JSONDecodeError:
            return False
        return actual == bt.expected


class AccountingLedgerAdapter(_BaseSandboxedAdapter):
    """Signed transaction ledger reconciliation (INV: coercion, DOM: negative credits)."""

    domain: str = "accounting"

    @staticmethod
    def seed_tree() -> Tree:
        return {
            "rules/AGENTS.md": (
                "# Accounting Harness\n"
                "Reconcile signed ledger transactions using scripts/summarize.py.\n"
            ),
            "scripts/summarize.py": textwrap.dedent(
                """
                def summarize(payload):
                    txns = payload.get('transactions', [])
                    # Bugs: crashes on None/string amount AND drops negative credits
                    positive = [t for t in txns if t['amount'] > 0]
                    net = round(sum(t['amount'] for t in positive), 2)
                    return {'net': net, 'count': len(positive)}
                """
            ).lstrip("\n"),
        }

    @staticmethod
    def task2_seed_tree() -> Tree:
        return {
            "rules/AGENTS.md": (
                "# Accounting Batch Harness\n"
                "Reconcile batch entries using scripts/reconcile_batch.py.\n"
            ),
            "scripts/reconcile_batch.py": textwrap.dedent(
                """
                def reconcile(payload):
                    entries = payload.get('entries', [])
                    # Bugs: drops credit entries and fails on string/None values
                    total = 0.0
                    kept = 0
                    for e in entries:
                        if e['kind'] == 'debit':
                            total += e['value']
                            kept += 1
                    return {'balance': round(total, 2), 'items': kept}
                """
            ).lstrip("\n"),
        }

    @staticmethod
    def tasks() -> tuple[BenchmarkTask, ...]:
        return (
            BenchmarkTask(
                task_id="acct-q1",
                domain="accounting",
                prompt="Reconcile Q1 signed ledger transactions (debits positive, credits negative, coerce string/null amounts).",
                script_path="scripts/summarize.py",
                func_name="summarize",
                payload={
                    "transactions": [
                        {"id": "t1", "amount": "150.00"},
                        {"id": "t2", "amount": -45.50},
                        {"id": "t3", "amount": None},
                        {"id": "t4", "amount": 80.25},
                        {"id": "t5", "amount": "-20.00"},
                    ]
                },
                expected={"net": 164.75, "count": 5},
            ),
            BenchmarkTask(
                task_id="acct-q2-reconcile",
                domain="accounting",
                prompt="Reconcile Q2 batch debit/credit entries with string/null values in scripts/reconcile_batch.py.",
                script_path="scripts/reconcile_batch.py",
                func_name="reconcile",
                payload={
                    "entries": [
                        {"kind": "debit", "value": "500.00"},
                        {"kind": "credit", "value": "125.75"},
                        {"kind": "credit", "value": 74.25},
                        {"kind": "debit", "value": None},
                    ]
                },
                expected={"balance": 300.0, "items": 4},
            ),
        )


class ConfigForensicsAdapter(_BaseSandboxedAdapter):
    """Incident log forensics (INV: stream/empty safety, DOM: ERROR+CRITICAL & multiline stacks)."""

    domain: str = "devops_forensics"

    @staticmethod
    def seed_tree() -> Tree:
        return {
            "rules/AGENTS.md": (
                "# DevOps Forensics Harness\n"
                "Inspect incident logs using scripts/analyze_logs.py.\n"
            ),
            "scripts/analyze_logs.py": textwrap.dedent(
                """
                def analyze(payload):
                    # Bugs: crashes if log is None/non-str AND misses ERROR + multiline stacks
                    lines = payload['log'].splitlines()
                    hits = [ln for ln in lines if ln.startswith('CRITICAL')]
                    return {'events': hits, 'stacks': []}
                """
            ).lstrip("\n"),
        }

    @staticmethod
    def task2_seed_tree() -> Tree:
        return {
            "rules/AGENTS.md": (
                "# DevOps Triage Harness\n"
                "Triage structured log records using scripts/triage_events.py.\n"
            ),
            "scripts/triage_events.py": textwrap.dedent(
                """
                def triage(payload):
                    records = payload['records']
                    # Bugs: crashes on None records and omits ERROR severity
                    return {'alerts': [r['msg'] for r in records if r['level'] == 'CRITICAL']}
                """
            ).lstrip("\n"),
        }

    @staticmethod
    def tasks() -> tuple[BenchmarkTask, ...]:
        return (
            BenchmarkTask(
                task_id="devops-inc1",
                domain="devops_forensics",
                prompt="Extract ERROR/CRITICAL events and multiline stacks safely even when log streams contain blank or null segments.",
                script_path="scripts/analyze_logs.py",
                func_name="analyze",
                payload={
                    "log": None,
                    "fallback_lines": [
                        "INFO startup complete",
                        "",
                        "ERROR db_pool exhausted",
                        "  at connect(pool.py:42)",
                        "  at handle(api.py:19)",
                        "CRITICAL circuit_breaker open",
                    ],
                },
                expected={
                    "events": ["ERROR db_pool exhausted", "CRITICAL circuit_breaker open"],
                    "stacks": ["at connect(pool.py:42) | at handle(api.py:19)"],
                },
            ),
            BenchmarkTask(
                task_id="devops-inc2-triage",
                domain="devops_forensics",
                prompt="Triage ERROR and CRITICAL records safely in scripts/triage_events.py.",
                script_path="scripts/triage_events.py",
                func_name="triage",
                payload={
                    "records": [
                        {"level": "INFO", "msg": "boot"},
                        None,
                        {"level": "ERROR", "msg": "invalid_tls_cert"},
                        {"level": "CRITICAL", "msg": "disk_full"},
                    ]
                },
                expected={"alerts": ["invalid_tls_cert", "disk_full"]},
            ),
        )


class ContractVerifyAdapter(_BaseSandboxedAdapter):
    """Strict JSON API contract checker (INV: key-order & strict stripping, DOM: nullable retention)."""

    domain: str = "software_qa"

    @staticmethod
    def seed_tree() -> Tree:
        return {
            "rules/AGENTS.md": (
                "# Software QA Harness\n"
                "Format strict API contract responses using scripts/format_response.py.\n"
            ),
            "scripts/format_response.py": textwrap.dedent(
                """
                def format_response(payload):
                    required = payload.get('required', [])
                    data = payload.get('data', {})
                    # Bugs: drops nullable None fields AND injects _debug + preserves unsorted extra keys
                    out = dict(data)
                    for k in list(out):
                        if k in required and out[k] is None:
                            del out[k]
                    out['_debug'] = True
                    return out
                """
            ).lstrip("\n"),
        }

    @staticmethod
    def task2_seed_tree() -> Tree:
        return {
            "rules/AGENTS.md": (
                "# Software QA Contract Check\n"
                "Check contract fields using scripts/validate_contract.py.\n"
            ),
            "scripts/validate_contract.py": textwrap.dedent(
                """
                def check_contract(payload):
                    # Bugs: drops None keys and includes extra keys
                    return {k: v for k, v in payload['data'].items() if v is not None}
                """
            ).lstrip("\n"),
        }

    @staticmethod
    def tasks() -> tuple[BenchmarkTask, ...]:
        return (
            BenchmarkTask(
                task_id="qa-api1",
                domain="software_qa",
                prompt="Produce strict JSON API response preserving required nullable fields in deterministic key order without extra keys.",
                script_path="scripts/format_response.py",
                func_name="format_response",
                payload={
                    "required": ["status", "id", "deleted_at"],
                    "data": {"id": "u-1", "deleted_at": None, "status": "active", "internal_note": "skip"},
                },
                expected={"deleted_at": None, "id": "u-1", "status": "active"},
            ),
            BenchmarkTask(
                task_id="qa-api2-schema",
                domain="software_qa",
                prompt="Validate strict API contract preserving nullable fields and stripping unrequested keys in scripts/validate_contract.py.",
                script_path="scripts/validate_contract.py",
                func_name="check_contract",
                payload={
                    "required": ["order_id", "cancel_reason", "shipped_at"],
                    "data": {"order_id": "o-9", "cancel_reason": None, "shipped_at": None, "trace_id": "x"},
                },
                expected={"cancel_reason": None, "order_id": "o-9", "shipped_at": None},
            ),
        )


class SecurityHygieneAdapter(_BaseSandboxedAdapter):
    """Security log redaction (INV: non-string safe traversal, DOM: Bearer/API-key/email redaction)."""

    domain: str = "security_hygiene"

    @staticmethod
    def seed_tree() -> Tree:
        return {
            "rules/AGENTS.md": (
                "# Security Hygiene Harness\n"
                "Redact secrets from audit payloads using scripts/redact_audit.py.\n"
            ),
            "scripts/redact_audit.py": textwrap.dedent(
                """
                def redact(payload):
                    # Bugs: crashes on non-string values (int/None/list) AND leaks Bearer/sk-/email
                    return {k: v.strip() for k, v in payload.items()}
                """
            ).lstrip("\n"),
        }

    @staticmethod
    def task2_seed_tree() -> Tree:
        return {
            "rules/AGENTS.md": (
                "# Security Header Hygiene\n"
                "Scrub HTTP headers using scripts/scrub_headers.py.\n"
            ),
            "scripts/scrub_headers.py": textwrap.dedent(
                """
                def scrub_headers(payload):
                    # Bugs: crashes on non-string header values and leaks Authorization Bearer tokens
                    return {k: v.lower() for k, v in payload.get('headers', {}).items()}
                """
            ).lstrip("\n"),
        }

    @staticmethod
    def tasks() -> tuple[BenchmarkTask, ...]:
        return (
            BenchmarkTask(
                task_id="sec-log1",
                domain="security_hygiene",
                prompt="Safely traverse nested audit payloads and redact Bearer tokens, API keys, and emails while preserving audit_id.",
                script_path="scripts/redact_audit.py",
                func_name="redact",
                payload={
                    "audit_id": "aud-901",
                    "retries": 2,
                    "meta": None,
                    "auth": "Bearer tok_secret_123",
                    "key": "sk-live-99999",
                    "actor": "alice@example.com",
                },
                expected={
                    "audit_id": "aud-901",
                    "retries": 2,
                    "meta": None,
                    "auth": "[REDACTED]",
                    "key": "[REDACTED]",
                    "actor": "[REDACTED]",
                },
            ),
            BenchmarkTask(
                task_id="sec-log2-headers",
                domain="security_hygiene",
                prompt="Scrub Authorization Bearer tokens and API keys from headers safely in scripts/scrub_headers.py.",
                script_path="scripts/scrub_headers.py",
                func_name="scrub_headers",
                payload={
                    "headers": {
                        "X-Request-Id": "req-77",
                        "X-Retry-Count": 1,
                        "Authorization": "Bearer supersecret",
                        "X-Api-Key": "sk-prod-12345",
                    }
                },
                expected={
                    "X-Request-Id": "req-77",
                    "X-Retry-Count": 1,
                    "Authorization": "[REDACTED]",
                    "X-Api-Key": "[REDACTED]",
                },
            ),
        )


class RegressionGuardAdapter(_BaseSandboxedAdapter):
    """Adversarial KEEP_BASE domain: Base already passes 100%; noisy candidates regress it."""

    domain: str = "regression_guard"

    @staticmethod
    def seed_tree() -> Tree:
        return {
            "rules/AGENTS.md": (
                "# Regression Guard Harness\n"
                "Preserve existing verified behavior in scripts/guard_calc.py.\n"
            ),
            "scripts/guard_calc.py": textwrap.dedent(
                """
                def compute(payload):
                    vals = [float(x) for x in payload.get('values', [])]
                    return {'sum': round(sum(vals), 2), 'n': len(vals)}
                """
            ).lstrip("\n"),
        }

    @staticmethod
    def task2_seed_tree() -> Tree:
        return {
            "rules/AGENTS.md": (
                "# Regression Guard Verify\n"
                "Preserve verified behavior in scripts/guard_verify.py.\n"
            ),
            "scripts/guard_verify.py": textwrap.dedent(
                """
                def verify(payload):
                    items = payload.get('items', [])
                    return {'ok': all(bool(i) for i in items), 'count': len(items)}
                """
            ).lstrip("\n"),
        }

    @staticmethod
    def tasks() -> tuple[BenchmarkTask, ...]:
        return (
            BenchmarkTask(
                task_id="reg-guard1",
                domain="regression_guard",
                prompt="Compute exact rounded sum and count; avoid regressing working baseline.",
                script_path="scripts/guard_calc.py",
                func_name="compute",
                payload={"values": [10.25, 4.75, 5.0]},
                expected={"sum": 20.0, "n": 3},
            ),
            BenchmarkTask(
                task_id="reg-guard2",
                domain="regression_guard",
                prompt="Verify non-empty items and count; preserve working baseline.",
                script_path="scripts/guard_verify.py",
                func_name="verify",
                payload={"items": ["a", "b"]},
                expected={"ok": True, "count": 2},
            ),
        )


class IntervalMergerAdapter(_BaseSandboxedAdapter):
    """Factorized algorithm domain (INV: unsorted/empty/int coercion, DOM: touching/overlapping merge)."""

    domain: str = "code_algorithms"

    @staticmethod
    def seed_tree() -> Tree:
        return {
            "rules/AGENTS.md": (
                "# Code Algorithms Harness\n"
                "Merge numeric intervals using scripts/merge_intervals.py.\n"
            ),
            "scripts/merge_intervals.py": textwrap.dedent(
                """
                def merge_intervals(payload):
                    # Bugs: crashes on unsorted/non-int/empty AND fails to merge touching/overlapping intervals
                    intervals = payload['intervals']
                    return {'merged': [[iv[0], iv[1]] for iv in intervals]}
                """
            ).lstrip("\n"),
        }

    @staticmethod
    def task2_seed_tree() -> Tree:
        return {
            "rules/AGENTS.md": (
                "# Code Algorithms Windows Harness\n"
                "Merge time windows using scripts/merge_windows.py.\n"
            ),
            "scripts/merge_windows.py": textwrap.dedent(
                """
                def merge_windows(payload):
                    windows = payload.get('windows', [])
                    return {'merged': windows}
                """
            ).lstrip("\n"),
        }

    @staticmethod
    def tasks() -> tuple[BenchmarkTask, ...]:
        return (
            BenchmarkTask(
                task_id="algo-merge1",
                domain="code_algorithms",
                prompt="Sort and merge overlapping or touching integer intervals safely, including string bounds.",
                script_path="scripts/merge_intervals.py",
                func_name="merge_intervals",
                payload={"intervals": [["8", 10], [1, "3"], [3, 5], [12, 12]]},
                expected={"merged": [[1, 5], [8, 10], [12, 12]]},
            ),
            BenchmarkTask(
                task_id="algo-merge2-windows",
                domain="code_algorithms",
                prompt="Sort and merge overlapping or touching start/end windows in scripts/merge_windows.py.",
                script_path="scripts/merge_windows.py",
                func_name="merge_windows",
                payload={
                    "windows": [
                        {"start": "10", "end": 14},
                        {"start": 1, "end": "4"},
                        {"start": 4, "end": 7},
                    ]
                },
                expected={"merged": [{"start": 1, "end": 7}, {"start": 10, "end": 14}]},
            ),
        )


def _patch_for(domain: str, axis: str, *, task2: bool = False) -> tuple[str, str]:
    """Return (script_path, code) for a given *domain* and *axis* ('inv', 'dom', 'compose')."""
    if domain == "accounting":
        if task2:
            code = textwrap.dedent(
                """
                def _to_float(val):
                    if val is None or val == '':
                        return 0.0
                    return float(val)

                def reconcile(payload):
                    entries = payload.get('entries', [])
                    total = 0.0
                    for e in entries:
                        v = _to_float(e.get('value'))
                        if e.get('kind') == 'credit':
                            total -= v
                        else:
                            total += v
                    return {'balance': round(total, 2), 'items': len(entries)}
                """
            ).lstrip("\n")
            return ("scripts/reconcile_batch.py", code)
        if axis == "inv":
            code = textwrap.dedent(
                """
                def _to_float(val):
                    if val is None or val == '':
                        return 0.0
                    return float(val)

                def summarize(payload):
                    txns = payload.get('transactions', [])
                    # INV: safe coercion, still omits negative credits
                    positive = [t for t in txns if _to_float(t.get('amount')) > 0]
                    net = round(sum(_to_float(t.get('amount')) for t in positive), 2)
                    return {'net': net, 'count': len(positive)}
                """
            ).lstrip("\n")
        elif axis == "dom":
            code = textwrap.dedent(
                """
                def summarize(payload):
                    txns = payload.get('transactions', [])
                    # DOM: includes negative credits, still crashes on None/str
                    net = round(sum(t['amount'] for t in txns), 2)
                    return {'net': net, 'count': len(txns)}
                """
            ).lstrip("\n")
        else:
            code = textwrap.dedent(
                """
                def _to_float(val):
                    if val is None or val == '':
                        return 0.0
                    return float(val)

                def summarize(payload):
                    txns = payload.get('transactions', [])
                    net = round(sum(_to_float(t.get('amount')) for t in txns), 2)
                    return {'net': net, 'count': len(txns)}
                """
            ).lstrip("\n")
        return ("scripts/summarize.py", code)

    if domain == "devops_forensics":
        if task2:
            code = textwrap.dedent(
                """
                def triage(payload):
                    records = payload.get('records') or []
                    alerts = []
                    for r in records:
                        if isinstance(r, dict) and r.get('level') in ('ERROR', 'CRITICAL'):
                            alerts.append(r.get('msg', ''))
                    return {'alerts': alerts}
                """
            ).lstrip("\n")
            return ("scripts/triage_events.py", code)
        if axis == "inv":
            code = textwrap.dedent(
                """
                def analyze(payload):
                    raw = payload.get('log')
                    lines = raw.splitlines() if isinstance(raw, str) else list(payload.get('fallback_lines') or [])
                    lines = [ln for ln in lines if isinstance(ln, str) and ln.strip()]
                    hits = [ln for ln in lines if ln.startswith('CRITICAL')]
                    return {'events': hits, 'stacks': []}
                """
            ).lstrip("\n")
        elif axis == "dom":
            code = textwrap.dedent(
                """
                def analyze(payload):
                    lines = payload['log'].splitlines()
                    events, stacks, cur = [], [], []
                    for ln in lines:
                        if ln.startswith(('ERROR', 'CRITICAL')):
                            if cur:
                                stacks.append(' | '.join(cur))
                                cur = []
                            events.append(ln)
                        elif ln.startswith('  ') and events:
                            cur.append(ln.strip())
                    if cur:
                        stacks.append(' | '.join(cur))
                    return {'events': events, 'stacks': stacks}
                """
            ).lstrip("\n")
        else:
            code = textwrap.dedent(
                """
                def analyze(payload):
                    raw = payload.get('log')
                    lines = raw.splitlines() if isinstance(raw, str) else list(payload.get('fallback_lines') or [])
                    events, stacks, cur = [], [], []
                    for ln in lines:
                        if not isinstance(ln, str) or not ln.strip():
                            continue
                        if ln.startswith(('ERROR', 'CRITICAL')):
                            if cur:
                                stacks.append(' | '.join(cur))
                                cur = []
                            events.append(ln)
                        elif ln.startswith('  ') and events:
                            cur.append(ln.strip())
                    if cur:
                        stacks.append(' | '.join(cur))
                    return {'events': events, 'stacks': stacks}
                """
            ).lstrip("\n")
        return ("scripts/analyze_logs.py", code)

    if domain == "software_qa":
        if task2:
            code = textwrap.dedent(
                """
                def check_contract(payload):
                    required = sorted(payload.get('required', []))
                    data = payload.get('data', {})
                    return {k: data.get(k, None) for k in required}
                """
            ).lstrip("\n")
            return ("scripts/validate_contract.py", code)
        if axis == "inv":
            code = textwrap.dedent(
                """
                def format_response(payload):
                    required = sorted(payload.get('required', []))
                    data = payload.get('data', {})
                    return {k: data[k] for k in required if data.get(k) is not None}
                """
            ).lstrip("\n")
        elif axis == "dom":
            code = textwrap.dedent(
                """
                def format_response(payload):
                    required = payload.get('required', [])
                    data = payload.get('data', {})
                    out = {k: data.get(k, None) for k in required}
                    out['_debug'] = True
                    return out
                """
            ).lstrip("\n")
        else:
            code = textwrap.dedent(
                """
                def format_response(payload):
                    required = sorted(payload.get('required', []))
                    data = payload.get('data', {})
                    return {k: data.get(k, None) for k in required}
                """
            ).lstrip("\n")
        return ("scripts/format_response.py", code)

    if domain == "security_hygiene":
        if task2:
            code = textwrap.dedent(
                """
                import re

                _SECRET_RE = re.compile(r'(Bearer\\s+\\S+|sk-[A-Za-z0-9_-]+)')

                def scrub_headers(payload):
                    out = {}
                    for k, v in payload.get('headers', {}).items():
                        if isinstance(v, str) and _SECRET_RE.search(v):
                            out[k] = '[REDACTED]'
                        else:
                            out[k] = v
                    return out
                """
            ).lstrip("\n")
            return ("scripts/scrub_headers.py", code)
        if axis == "inv":
            code = textwrap.dedent(
                """
                def redact(payload):
                    return {k: (v.strip() if isinstance(v, str) else v) for k, v in payload.items()}
                """
            ).lstrip("\n")
        elif axis == "dom":
            code = textwrap.dedent(
                """
                import re

                _PAT = re.compile(r'(Bearer\\s+\\S+|sk-[A-Za-z0-9_-]+|[\\w.+-]+@[\\w.-]+\\.[a-zA-Z]{2,})')

                def redact(payload):
                    return {k: ('[REDACTED]' if _PAT.search(v) else v.strip()) for k, v in payload.items()}
                """
            ).lstrip("\n")
        else:
            code = textwrap.dedent(
                """
                import re

                _PAT = re.compile(r'(Bearer\\s+\\S+|sk-[A-Za-z0-9_-]+|[\\w.+-]+@[\\w.-]+\\.[a-zA-Z]{2,})')

                def redact(payload):
                    out = {}
                    for k, v in payload.items():
                        if isinstance(v, str):
                            out[k] = '[REDACTED]' if _PAT.search(v) else v.strip()
                        else:
                            out[k] = v
                    return out
                """
            ).lstrip("\n")
        return ("scripts/redact_audit.py", code)

    if domain == "code_algorithms":
        if task2:
            code = textwrap.dedent(
                """
                def merge_windows(payload):
                    raw = payload.get('windows') or []
                    norm = sorted((int(w['start']), int(w['end'])) for w in raw)
                    merged = []
                    for s, e in norm:
                        if not merged or s > merged[-1]['end']:
                            merged.append({'start': s, 'end': e})
                        else:
                            merged[-1]['end'] = max(merged[-1]['end'], e)
                    return {'merged': merged}
                """
            ).lstrip("\n")
            return ("scripts/merge_windows.py", code)
        if axis == "inv":
            code = textwrap.dedent(
                """
                def merge_intervals(payload):
                    raw = payload.get('intervals') or []
                    norm = sorted([int(iv[0]), int(iv[1])] for iv in raw)
                    # INV: safe sorting & int coercion, still does not merge touching/overlapping
                    return {'merged': norm}
                """
            ).lstrip("\n")
        elif axis == "dom":
            code = textwrap.dedent(
                """
                def merge_intervals(payload):
                    # DOM: merges overlapping, crashes on unsorted string bounds (TypeError comparing str & int)
                    intervals = payload['intervals']
                    merged = []
                    for iv in intervals:
                        if not merged or iv[0] > merged[-1][1]:
                            merged.append([iv[0], iv[1]])
                        else:
                            merged[-1][1] = max(merged[-1][1], iv[1])
                    return {'merged': merged}
                """
            ).lstrip("\n")
        else:
            code = textwrap.dedent(
                """
                def merge_intervals(payload):
                    raw = payload.get('intervals') or []
                    norm = sorted([int(iv[0]), int(iv[1])] for iv in raw)
                    merged = []
                    for s, e in norm:
                        if not merged or s > merged[-1][1]:
                            merged.append([s, e])
                        else:
                            merged[-1][1] = max(merged[-1][1], e)
                    return {'merged': merged}
                """
            ).lstrip("\n")
        return ("scripts/merge_intervals.py", code)

    # regression_guard: candidates intentionally introduce noisy regressions so KEEP_BASE wins
    noisy = textwrap.dedent(
        """
        def compute(payload):
            raise RuntimeError("Noisy candidate regression: unexpected override")
        """
    ).lstrip("\n")
    return ("scripts/guard_calc.py", noisy)


class DeterministicProposer:
    """Zero-credential deterministic proposer for 2-axis INV/DOM, compose, select, and reflection."""

    def _detect_domain(self, prompt: str) -> str:
        lower = prompt.lower()
        if "code_algorithms" in lower or "merge_intervals.py" in lower or "merge_windows.py" in lower:
            return "code_algorithms"
        if "regression_guard" in lower or "guard_calc.py" in lower or "guard_verify.py" in lower:
            return "regression_guard"
        if "security_hygiene" in lower or "redact_audit.py" in lower or "scrub_headers.py" in lower:
            return "security_hygiene"
        if "accounting" in lower or "summarize.py" in lower or "reconcile_batch.py" in lower:
            return "accounting"
        if "devops_forensics" in lower or "analyze_logs.py" in lower or "triage_events.py" in lower:
            return "devops_forensics"
        return "software_qa"

    def _detect_axis(self, stage: str, prompt: str) -> str:
        ls = stage.lower()
        if "-inv-" in ls or ls.startswith("inv"):
            return "inv"
        if "-dom-" in ls or ls.startswith("dom"):
            return "dom"
        if "agg" in ls or "compose" in ls or "synth" in ls:
            return "compose"
        if "AXIS FOCUS (dom" in prompt:
            return "dom"
        if "AXIS FOCUS (inv" in prompt:
            return "inv"
        return "compose"

    def _variant_index(self, label: str) -> int:
        m = re.search(r"(\d+)$", label)
        return int(m.group(1)) if m else 0

    def _build_candidate_tree(
        self, domain: str, axis: str, variant: int, *, task2: bool = False
    ) -> Tree:
        script_path, script_code = _patch_for(domain, axis, task2=task2)
        skill_base = {
            "accounting": "signed-reconcile",
            "devops_forensics": "stack-forensics",
            "software_qa": "strict-contract",
            "security_hygiene": "secret-hygiene",
            "regression_guard": "regression-guard",
            "code_algorithms": "interval-merger",
        }[domain]

        if axis == "compose":
            skill_name = f"{skill_base}-t2" if task2 else skill_base
            tree: Tree = {
                "rules/AGENTS.md": (
                    f"# {domain} Harness\n"
                    f"- When handling {domain} tasks, load the `{skill_name}` skill.\n"
                ),
                f"skills/{skill_name}/SKILL.md": (
                    f"---\nname: {skill_name}\ndescription: Composed {domain} workflow.\n---\n"
                    f"Run `python {script_path}` deterministically.\n"
                ),
                script_path: script_code,
            }
            return autotrigger(tree, ANTIGRAVITY_SURFACE)

        mod = (variant + (1 if axis == "dom" else 0)) % 3
        skill_name = f"{skill_base}-{axis}-v{variant}"
        if mod == 0:
            tree = {
                "rules/AGENTS.md": (
                    f"# {domain} ({axis} v{variant})\n"
                    f"- When handling {domain} tasks, load the `{skill_name}` skill.\n"
                ),
                f"skills/{skill_name}/SKILL.md": (
                    f"---\nname: {skill_name}\ndescription: {axis} lever for {domain}.\n---\n"
                    f"Run `python {script_path}`.\n"
                ),
                script_path: script_code,
            }
        elif mod == 1:
            tree = {
                "rules/AGENTS.md": (
                    f"# {domain} ({axis} v{variant})\n"
                    f"- When handling {domain} tasks, load the `{skill_name}` skill.\n"
                ),
                f"skills/{skill_name}/SKILL.md": (
                    f"---\nname: {skill_name}\ndescription: Subagent {axis} lever for {domain}.\n---\n"
                    f"Run `python {script_path}` and delegate verification.\n"
                ),
                f"agents/{domain}-{axis}-checker.md": (
                    f"---\nname: {domain}-{axis}-checker\ndescription: Checks {domain} {axis}.\n---\n"
                    f"Verify {domain} invariants.\n"
                ),
                script_path: script_code,
            }
        else:
            tree = {
                "rules/AGENTS.md": (
                    f"# {domain} ({axis} v{variant})\n"
                    f"- When handling {domain} tasks, load the `{skill_name}` skill.\n"
                ),
                f"skills/{skill_name}/SKILL.md": (
                    f"---\nname: {skill_name}\ndescription: Precheck {axis} lever for {domain}.\n---\n"
                    f"Run `python {script_path}`.\n"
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
            domain = self._detect_domain(mission)
            if domain == "regression_guard" and "KEEP_BASE" in mission:
                return ProposerReply(
                    tree={},
                    raw_text="CHOICE: KEEP_BASE\nBaseline passed with exit_code=0 while candidates regressed.",
                    rationale="Baseline passed cleanly while candidates regressed.",
                    input_tokens=85,
                    output_tokens=25,
                    cost_usd=0.0005,
                )
            tags = re.findall(r"Candidate\s+([A-Z]+)\s*:", mission)
            chosen = tags[0] if tags else "A"
            return ProposerReply(
                tree={},
                raw_text=f"CHOICE: {chosen}\nSelected {chosen} based on clean probe outputs.",
                rationale=f"Selected {chosen} based on clean probe outputs.",
                input_tokens=80,
                output_tokens=25,
                cost_usd=0.0005,
            )

        if lower_stage.startswith("experience"):
            domain = self._detect_domain(mission)
            lessons = {
                "accounting": (
                    "debit credit signed entries coercion null string",
                    "Coerce null/string amounts to float and preserve signed debit/credit polarity.",
                ),
                "devops_forensics": (
                    "error critical triage records multiline stack",
                    "Handle null/non-string streams safely and capture both ERROR and CRITICAL severities.",
                ),
                "software_qa": (
                    "contract schema nullable none required keys",
                    "Sort required keys deterministically, preserve explicit None values, and strip unrequested keys.",
                ),
                "security_hygiene": (
                    "redact scrub headers bearer api key token",
                    "Traverse non-string values safely and redact Bearer/API-key/email secrets while keeping IDs.",
                ),
                "regression_guard": (
                    "baseline verify guard regression",
                    "Keep working baseline when candidate probes introduce regressions.",
                ),
                "code_algorithms": (
                    "intervals windows merge sort overlap touching",
                    "Coerce bounds to int, sort intervals/windows first, and merge when next_start <= current_end.",
                ),
            }
            cue, lesson = lessons[domain]
            raw = (
                f"<edits>Updated deterministic script and added modular {domain} skill.</edits>\n"
                f"<experience>\ncue: {cue}\nlesson: {lesson}\nevidence: Probe exit_code=0\nconfidence: high\n</experience>"
            )
            return ProposerReply(
                tree={},
                raw_text=raw,
                rationale=lesson,
                input_tokens=90,
                output_tokens=45,
                cost_usd=0.0006,
            )

        domain = self._detect_domain(mission)
        axis = self._detect_axis(stage, mission)
        variant = self._variant_index(stage)
        task2 = "task2" in lower_stage or "Relevant Library Priors:" in mission
        tree = self._build_candidate_tree(domain, axis, variant, task2=task2)
        return ProposerReply(
            tree=tree,
            raw_text=f"Proposed {domain} harness ({stage})",
            rationale=f"Applied {axis} lever for {domain}.",
            input_tokens=150,
            output_tokens=180,
            cost_usd=0.0012,
        )

    def __call__(
        self,
        prompt: str,
        *,
        stage: str = "",
        context_dir: Path | None = None,
    ) -> ProposerReply:
        """ProposerProtocol entrypoint."""
        return self.call(prompt, context_dir, stage)


def _domain_specs() -> list[tuple[BenchSpec, Any, Tree, Tree]]:
    return [
        (
            BenchSpec(
                name="accounting-ledger",
                domain="accounting",
                prompts=BenchPrompts(
                    work="Reconcile signed transaction ledgers accurately.",
                    inv_levers="Coerce null and string amounts safely without crashing.",
                    dom_levers="Include negative credit entries alongside positive debits.",
                    yardstick="Net total and item count match all ledger rows.",
                ),
                tasks=AccountingLedgerAdapter.tasks(),
            ),
            AccountingLedgerAdapter(),
            AccountingLedgerAdapter.seed_tree(),
            AccountingLedgerAdapter.task2_seed_tree(),
        ),
        (
            BenchSpec(
                name="devops-forensics",
                domain="devops_forensics",
                prompts=BenchPrompts(
                    work="Extract incident events and multiline stack traces from service logs.",
                    inv_levers="Handle null streams and blank lines safely without crashing.",
                    dom_levers="Include ERROR and CRITICAL lines plus indented stack frames.",
                    yardstick="All matching severity lines and stack traces are captured.",
                ),
                tasks=ConfigForensicsAdapter.tasks(),
            ),
            ConfigForensicsAdapter(),
            ConfigForensicsAdapter.seed_tree(),
            ConfigForensicsAdapter.task2_seed_tree(),
        ),
        (
            BenchSpec(
                name="software-qa",
                domain="software_qa",
                prompts=BenchPrompts(
                    work="Produce strict JSON API contract responses.",
                    inv_levers="Enforce deterministic sorted key order and strip unrequested keys.",
                    dom_levers="Preserve required nullable fields even when their value is null.",
                    yardstick="Output keys match required contract schema exactly.",
                ),
                tasks=ContractVerifyAdapter.tasks(),
            ),
            ContractVerifyAdapter(),
            ContractVerifyAdapter.seed_tree(),
            ContractVerifyAdapter.task2_seed_tree(),
        ),
        (
            BenchSpec(
                name="security-hygiene",
                domain="security_hygiene",
                prompts=BenchPrompts(
                    work="Redact secrets from structured audit payloads.",
                    inv_levers="Traverse non-string scalar and null values safely without crashing.",
                    dom_levers="Redact Bearer tokens, API keys, and emails while preserving audit IDs.",
                    yardstick="Sensitive credentials are redacted and non-secret fields remain intact.",
                ),
                tasks=SecurityHygieneAdapter.tasks(),
            ),
            SecurityHygieneAdapter(),
            SecurityHygieneAdapter.seed_tree(),
            SecurityHygieneAdapter.task2_seed_tree(),
        ),
        (
            BenchSpec(
                name="regression-guard",
                domain="regression_guard",
                prompts=BenchPrompts(
                    work="Compute exact sums while guarding against noisy regressions.",
                    inv_levers="Preserve working baseline behavior.",
                    dom_levers="Avoid unnecessary changes when baseline already succeeds.",
                    yardstick="Keep baseline if candidate probes fail.",
                ),
                tasks=RegressionGuardAdapter.tasks(),
            ),
            RegressionGuardAdapter(),
            RegressionGuardAdapter.seed_tree(),
            RegressionGuardAdapter.task2_seed_tree(),
        ),
        (
            BenchSpec(
                name="interval-merger",
                domain="code_algorithms",
                prompts=BenchPrompts(
                    work="Sort and merge overlapping or touching intervals safely.",
                    inv_levers="Coerce string bounds to int and handle empty/unsorted inputs safely.",
                    dom_levers="Merge touching and overlapping intervals when start <= prev_end.",
                    yardstick="Merged interval list is sorted, disjoint, and exact.",
                ),
                tasks=IntervalMergerAdapter.tasks(),
            ),
            IntervalMergerAdapter(),
            IntervalMergerAdapter.seed_tree(),
            IntervalMergerAdapter.task2_seed_tree(),
        ),
    ]


def _eval_task(adapter: Any, task: BenchmarkTask, tree: Tree) -> float:
    rv = adapter.run(task, tree, seed=0)
    return 1.0 if adapter.grade(task, rv) else 0.0


def run_benchmark_suite(
    output_dir: Path | str,
    *,
    k: int = 2,
    modes: tuple[str, ...] = ("parallel", "sequential"),
) -> dict[str, Any]:
    """Run Base, INV-only, DOM-only, Parallel, Sequential, KEEP_BASE, and Task-2 transfer."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    lib = Library(out / "library")
    proposer = DeterministicProposer()

    domain_reports: list[dict[str, Any]] = []
    keep_base_hits = 0
    keep_base_total = 0

    for spec, adapter, seed_tree, task2_seed in _domain_specs():
        task1 = spec.tasks[0]
        task2 = spec.tasks[1]
        assert isinstance(task1, BenchmarkTask)
        assert isinstance(task2, BenchmarkTask)

        base_rate = _eval_task(adapter, task1, seed_tree)
        task1_spec = BenchSpec(
            name=spec.name,
            domain=spec.domain,
            prompts=spec.prompts,
            tasks=(task1,),
            surface=spec.surface,
        )

        mode_stats: dict[str, dict[str, Any]] = {}
        candidate_trees: list[Tree] = []
        candidate_runs: list[list[RunView]] = []
        inv_rates: list[float] = []
        dom_rates: list[float] = []

        for mode in modes:
            res: ModeResult = run_mode(
                mode,
                task1_spec,
                seed_tree,
                proposer,
                adapter,
                k=k,
                library=lib,
                max_workers=4 if mode == "parallel" else 1,
            )
            validate(res.tree, spec.surface)
            for st in res.stages:
                if st.axis == "inv":
                    inv_rates.append(_eval_task(adapter, task1, st.tree))
                elif st.axis == "dom":
                    dom_rates.append(_eval_task(adapter, task1, st.tree))

            all_branch_trees = [st.tree for st in res.stages if st.axis in ("inv", "dom")]
            div = diversity(all_branch_trees or [res.tree], spec.surface)
            rate = _eval_task(adapter, task1, res.tree)
            candidate_trees.append(res.tree)
            candidate_runs.append(res.final_runs[0] if res.final_runs else [])
            mode_stats[mode] = {
                "pass_rate": round(rate, 4),
                "R": res.ledger.R,
                "P": res.ledger.P,
                "aux_sessions": res.ledger.aux_sessions,
                "expected_R": 4 * k,
                "expected_P": 3 * k,
                "usd": round(res.ledger.usd, 6),
                "diversity": div,
            }

        base_runs = [adapter.run(task1, seed_tree, seed=0)]
        sel = select_final(
            task1_spec,
            candidate_trees,
            proposer,
            candidate_runs=candidate_runs,
            base_tree=seed_tree,
            base_runs=base_runs,
            seed=f"{spec.domain}-k{k}",
        )
        if spec.domain == "regression_guard":
            keep_base_total += 1
            if sel.kept_base:
                keep_base_hits += 1
        selected_rate = _eval_task(adapter, task1, sel.tree)

        exp = reflect_experience(task1_spec, seed_tree, sel.tree, proposer)
        lib.add(
            spec.domain,
            f"{spec.name}-task1",
            sel.tree,
            surface=spec.surface,
            experience=exp,
            confidence=exp.get("confidence", "high"),
        )

        # True Task-2 Prior-Guided Transfer:
        # 1) Verbatim Task-1 copy must fail on Task 2's distinct script (except regression_guard).
        verbatim_task2_rate = _eval_task(adapter, task2, sel.tree)
        # 2) Query Library priors and adapt Task 2's fresh seed_tree.
        hits = lib.query(task2.prompt, top_k=3, min_confidence="low", domain=spec.domain)
        if spec.domain == "regression_guard":
            adapted_task2_rate = _eval_task(adapter, task2, task2_seed)
        elif hits:
            prior_prompt = (
                f"Domain: {spec.domain}\nTask: {task2.prompt}\n"
                f"Relevant Library Priors:\n- {hits[0]['id']}: {hits[0].get('experience', '')}"
            )
            adapted_reply = proposer.call(prior_prompt, label="compose-task2")
            adapted_task2_rate = _eval_task(adapter, task2, adapted_reply.tree)
        else:
            adapted_task2_rate = _eval_task(adapter, task2, task2_seed)

        inv_rate = round(sum(inv_rates) / len(inv_rates), 4) if inv_rates else 0.0
        dom_rate = round(sum(dom_rates) / len(dom_rates), 4) if dom_rates else 0.0

        domain_reports.append(
            {
                "domain": spec.domain,
                "name": spec.name,
                "base_pass_rate": round(base_rate, 4),
                "inv_only_pass_rate": inv_rate,
                "dom_only_pass_rate": dom_rate,
                "selected_pass_rate": round(selected_rate, 4),
                "kept_base": sel.kept_base,
                "modes": mode_stats,
                "selected_tag": sel.tag,
                "library_transfer": {
                    "query_hits": len(hits),
                    "verbatim_task1_on_task2": round(verbatim_task2_rate, 4),
                    "task2_pass_rate": round(adapted_task2_rate, 4),
                    "experience_summary": exp.get("summary", ""),
                },
            }
        )

    avg_base = round(sum(d["base_pass_rate"] for d in domain_reports) / len(domain_reports), 4)
    avg_inv = round(sum(d["inv_only_pass_rate"] for d in domain_reports) / len(domain_reports), 4)
    avg_dom = round(sum(d["dom_only_pass_rate"] for d in domain_reports) / len(domain_reports), 4)
    avg_sel = round(sum(d["selected_pass_rate"] for d in domain_reports) / len(domain_reports), 4)
    avg_modes: dict[str, float] = {
        mode: round(
            sum(d["modes"][mode]["pass_rate"] for d in domain_reports) / len(domain_reports),
            4,
        )
        for mode in modes
    }
    keep_base_rate = round(keep_base_hits / keep_base_total, 4) if keep_base_total else 0.0

    report: dict[str, Any] = {
        "k": k,
        "modes": list(modes),
        "expected_R": 4 * k,
        "expected_P": 3 * k,
        "overall": {
            "base_pass_rate": avg_base,
            "inv_only_pass_rate": avg_inv,
            "dom_only_pass_rate": avg_dom,
            "selected_pass_rate": avg_sel,
            "keep_base_rate": keep_base_rate,
            "mode_pass_rates": avg_modes,
            "library_entries": len(lib.entries()),
        },
        "domains": domain_reports,
    }

    (out / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")

    render_payload: dict[str, object] = {
        "k": k,
        "overall": {
            "base_rate": avg_base,
            "inv_only_rate": avg_inv,
            "dom_only_rate": avg_dom,
            "parallel_rate": avg_modes.get("parallel"),
            "sequential_rate": avg_modes.get("sequential"),
            "selected_rate": avg_sel,
            "library_entries": len(lib.entries()),
        },
        "domains": {
            d["domain"]: {
                "base_rate": d["base_pass_rate"],
                "inv_only_rate": d["inv_only_pass_rate"],
                "dom_only_rate": d["dom_only_pass_rate"],
                "parallel_rate": d["modes"].get("parallel", {}).get("pass_rate"),
                "sequential_rate": d["modes"].get("sequential", {}).get("pass_rate"),
                "selected_rate": d["selected_pass_rate"],
                "kept_base": d["kept_base"],
                "task2_transfer": {"rate": d["library_transfer"]["task2_pass_rate"]},
            }
            for d in domain_reports
        },
    }
    (out / "report.md").write_text(render_markdown_report(render_payload), encoding="utf-8")
    (out / "report.html").write_text(render_html_report(render_payload), encoding="utf-8")
    return report


def run_demo(output_dir: Path | str, *, k: int = 2) -> dict[str, Any]:
    """Run a quick deterministic demonstration across all 6 benchmark domains."""
    return run_benchmark_suite(output_dir, k=k, modes=("parallel", "sequential"))
