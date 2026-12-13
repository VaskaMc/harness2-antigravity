"""Command-line interface for harness2-agy."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from .benchmarks import run_benchmark_suite, run_demo
from .library import Library
from .mcp_server import serve_stdio
from .session import init_session, next_step, session_status, submit_step
from .surface import ANTIGRAVITY_SURFACE, get_surface
from .tree import always_on_bytes, autotrigger, read_tree, validate, write_tree


def _cmd_validate(args: argparse.Namespace) -> int:
    surface = get_surface(args.surface)
    root = Path(args.path)
    if not root.exists():
        msg = f"Path does not exist: {root}"
        if args.json:
            print(json.dumps({"valid": False, "errors": [msg]}, indent=2))
        else:
            print(f"Validation failed: {msg}", file=sys.stderr)
        return 1

    tree = read_tree(root, surface)
    try:
        census = validate(tree, surface)
    except ValueError as exc:
        if args.json:
            print(json.dumps({"valid": False, "errors": str(exc).split(" | ")}, indent=2))
        else:
            print(f"Validation failed: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps({"valid": True, "census": census}, indent=2))
    else:
        print(
            f"Valid {surface.name} harness at {root}: "
            f"{census['files']} files, {census['always_on_bytes']} always-on bytes, "
            f"skills={census['skills']}, subagents={census['subagents']}"
        )
    return 0


def _cmd_autotrigger(args: argparse.Namespace) -> int:
    surface = get_surface(args.surface)
    root = Path(args.path)
    if not root.exists():
        print(f"Path does not exist: {root}", file=sys.stderr)
        return 1
    tree = read_tree(root, surface)
    updated = autotrigger(tree, surface)
    target = surface.autotrigger_file
    if surface.always_on_max is not None and always_on_bytes(updated, surface) > surface.always_on_max:
        print(
            f"Cannot append triggers: always-on bytes would exceed {surface.always_on_max}",
            file=sys.stderr,
        )
        return 1

    changed = bool(target and updated.get(target, "") != tree.get(target, ""))
    if args.dry_run:
        if changed:
            print(f"[dry-run] Would update {target}")
            print(updated[target])
        else:
            print("[dry-run] No missing skill triggers (or cap reached).")
        return 0

    if changed:
        write_tree({target: updated[target]}, root, surface)
        print(f"Updated {root / target}")
    else:
        print("No missing skill triggers (or cap reached).")
    return 0


def _cmd_demo(args: argparse.Namespace) -> int:
    report = run_demo(Path(args.output), k=args.k)
    overall = report["overall"]
    print(
        f"Demo complete (k={report['k']}, R={report['expected_R']}, P={report['expected_P']}): "
        f"base={overall['base_pass_rate']:.1%}, "
        + ", ".join(f"{m}={r:.1%}" for m, r in overall["mode_pass_rates"].items())
    )
    return 0


def _cmd_bench(args: argparse.Namespace) -> int:
    report = run_benchmark_suite(Path(args.output), k=args.k, modes=tuple(args.modes))
    overall = report["overall"]
    print(
        f"Benchmark complete (k={report['k']}, R={report['expected_R']}, P={report['expected_P']}): "
        f"base={overall['base_pass_rate']:.1%}, "
        + ", ".join(f"{m}={r:.1%}" for m, r in overall["mode_pass_rates"].items())
    )
    return 0


def _cmd_library(args: argparse.Namespace) -> int:
    lib = Library(Path(args.root))
    if args.lib_action == "list":
        entries = lib.entries(domain=args.domain)
        if args.json:
            print(json.dumps(entries, indent=2, sort_keys=True))
        else:
            for e in entries:
                print(f"{e['id']} [{e.get('confidence', 'medium')}] files={len(e.get('files', []))}")
        return 0

    if args.lib_action == "query":
        if args.top_k < 1:
            print(f"--top-k must be >= 1, got {args.top_k}", file=sys.stderr)
            return 1
        q_text = args.task if args.task is not None else args.query_text
        if not q_text or not q_text.strip():
            print("Provide query_text or --task", file=sys.stderr)
            return 1
        hits = lib.query(
            q_text,
            top_k=args.top_k,
            min_confidence=args.min_confidence,
            domain=args.domain,
        )
        if args.json:
            print(json.dumps(hits, indent=2, sort_keys=True))
        else:
            for h in hits:
                print(f"{h['id']} [{h.get('confidence', 'medium')}]")
        return 0

    if args.lib_action == "show":
        try:
            cdir = lib.context_dir(args.entry_id, domain=args.domain)
            meta_path = cdir / "meta.json"
            if not meta_path.is_file():
                raise KeyError(f"Entry {args.entry_id!r} not found")
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            surf_name = str(meta.get("surface", "antigravity"))
            tree = lib.tree_of(args.entry_id, domain=args.domain, surface=get_surface(surf_name))
        except (KeyError, ValueError) as exc:
            print(str(exc), file=sys.stderr)
            return 1

        exp_md = ""
        exp_path = cdir / "EXPERIENCE.md"
        if exp_path.is_file():
            exp_md = exp_path.read_text(encoding="utf-8")
        payload = {
            "meta": meta,
            "files": sorted(tree.keys()),
            "experience": meta.get("experience", {}),
            "experience_md": exp_md,
        }
        if args.json:
            print(json.dumps(payload, indent=2, sort_keys=True))
        else:
            print(f"Entry: {meta.get('id')} ({meta.get('confidence')}, surface={surf_name})")
            print(f"Files: {sorted(tree.keys())}")
            if exp_md:
                print(exp_md.strip())
        return 0

    return 1


def _cmd_session(args: argparse.Namespace) -> int:
    if args.session_action == "init":
        res = init_session(
            Path(args.workspace),
            run_id=args.run_id,
            domain=args.domain,
            mission=args.mission,
            k=args.k,
            mode=args.mode,
            surface=args.surface,
            library_root=Path(args.library_root) if args.library_root else None,
        )
        print(json.dumps(res, indent=2, sort_keys=True))
        return 0
    if args.session_action == "next":
        res = next_step(Path(args.run_dir))
        print(json.dumps(res, indent=2, sort_keys=True))
        return 0
    if args.session_action == "submit":
        res = submit_step(
            Path(args.run_dir),
            step_id=args.step_id,
            tree_dir=Path(args.tree_dir) if args.tree_dir else None,
            output=args.output,
            choice=args.choice,
            tokens=args.tokens,
            cost_usd=args.cost_usd,
        )
        print(json.dumps(res, indent=2, sort_keys=True))
        return 0 if res.get("ok", True) else 1
    if args.session_action == "status":
        res = session_status(Path(args.run_dir))
        print(json.dumps(res, indent=2, sort_keys=True))
        return 0
    return 1


def _cmd_mcp(args: argparse.Namespace) -> int:
    serve_stdio()
    return 0


def _cmd_doctor(args: argparse.Namespace) -> int:
    plugin_dir = Path(args.plugin_dir)
    if not plugin_dir.exists():
        print(f"Plugin directory does not exist: {plugin_dir}", file=sys.stderr)
        return 1
    tree = read_tree(plugin_dir, ANTIGRAVITY_SURFACE)
    try:
        census = validate(tree, ANTIGRAVITY_SURFACE)
    except ValueError as exc:
        print(f"Doctor failed: {exc}", file=sys.stderr)
        return 1

    issues: list[str] = []
    if not census["has_manifest"]:
        issues.append("missing plugin.json")
    else:
        manifest = json.loads(tree["plugin.json"])
        logo = manifest.get("logo")
        if isinstance(logo, str) and not (plugin_dir / logo).is_file():
            issues.append(f"logo file not found on disk: {logo}")

    if not census["has_hooks"]:
        issues.append("missing hooks.json")

    hook_script = plugin_dir / "scripts" / "hook_guard.py"
    if hook_script.is_file():
        probe = json.dumps({"hookEventName": "SessionStart", "workspacePaths": [str(plugin_dir)]})
        proc = subprocess.run(
            [sys.executable, str(hook_script)],
            input=probe,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=5,
            check=False,
        )
        if proc.returncode != 0:
            issues.append(f"hook_guard.py exited with {proc.returncode}")
        else:
            try:
                json.loads(proc.stdout)
            except json.JSONDecodeError:
                issues.append("hook_guard.py emitted invalid JSON")

    mcp_cfg = plugin_dir / "mcp_config.json"
    if mcp_cfg.is_file():
        try:
            cfg = json.loads(mcp_cfg.read_text(encoding="utf-8"))
            if not isinstance(cfg, dict) or not isinstance(cfg.get("mcpServers"), dict):
                issues.append("mcp_config.json must contain a 'mcpServers' object")
        except json.JSONDecodeError as exc:
            issues.append(f"mcp_config.json invalid JSON: {exc}")

    if issues:
        print(f"Doctor failed: {' | '.join(issues)}", file=sys.stderr)
        return 1

    print(
        f"Doctor OK ({plugin_dir}): "
        f"always_on={census['always_on_bytes']}/24000B, "
        f"skills={len(census['skills'])}, "
        f"subagents={len(census['subagents'])}, "
        f"scripts={len(census['scripts'])}"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level argument parser for `harness2-agy`."""
    parser = argparse.ArgumentParser(prog="harness2-agy", description="Harness2 Antigravity CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", help="Validate a harness directory")
    p_val.add_argument("path", help="Path to harness/plugin root")
    p_val.add_argument(
        "--surface",
        default="antigravity",
        choices=["antigravity", "opencode", "codex"],
        help="Target surface",
    )
    p_val.add_argument("--json", action="store_true", help="Output JSON")
    p_val.set_defaults(func=_cmd_validate)

    p_auto = sub.add_parser("autotrigger", help="Add missing skill triggers to always-on rules")
    p_auto.add_argument("path", help="Path to harness/plugin root")
    p_auto.add_argument(
        "--surface",
        default="antigravity",
        choices=["antigravity", "opencode", "codex"],
        help="Target surface",
    )
    p_auto.add_argument("--dry-run", action="store_true", help="Preview without writing")
    p_auto.set_defaults(func=_cmd_autotrigger)

    p_demo = sub.add_parser("demo", help="Run zero-credential Harness2 demo")
    p_demo.add_argument("--output", required=True, help="Output directory")
    p_demo.add_argument("--k", type=int, default=2, help="Recursion factor k")
    p_demo.set_defaults(func=_cmd_demo)

    p_bench = sub.add_parser("bench", help="Run full benchmark suite")
    p_bench.add_argument("--output", required=True, help="Output directory")
    p_bench.add_argument("--k", type=int, default=2, help="Recursion factor k")
    p_bench.add_argument(
        "--modes",
        nargs="+",
        default=["parallel", "sequential"],
        choices=["parallel", "sequential"],
        help="Recursion modes to run",
    )
    p_bench.set_defaults(func=_cmd_bench)

    p_lib = sub.add_parser("library", help="Inspect or query an Experience Library")
    lib_sub = p_lib.add_subparsers(dest="lib_action", required=True)

    p_lib_list = lib_sub.add_parser("list", help="List library entries")
    p_lib_list.add_argument("--root", required=True, help="Library root directory")
    p_lib_list.add_argument("--domain", default=None, help="Filter by domain")
    p_lib_list.add_argument("--json", action="store_true", help="Output JSON")
    p_lib_list.set_defaults(func=_cmd_library)

    p_lib_query = lib_sub.add_parser("query", help="Query library entries")
    p_lib_query.add_argument("query_text", nargs="?", default=None, help="Task or query text")
    p_lib_query.add_argument("--task", default=None, help="Task or query text (alternative to positional)")
    p_lib_query.add_argument("--root", required=True, help="Library root directory")
    p_lib_query.add_argument("--top-k", type=int, default=5, help="Max results")
    p_lib_query.add_argument(
        "--min-confidence",
        default="low",
        choices=["low", "medium", "high"],
        help="Minimum confidence",
    )
    p_lib_query.add_argument("--domain", default=None, help="Filter by domain")
    p_lib_query.add_argument("--json", action="store_true", help="Output JSON")
    p_lib_query.set_defaults(func=_cmd_library)

    p_lib_show = lib_sub.add_parser("show", help="Show a library entry")
    p_lib_show.add_argument("entry_id", help="Entry ID or name")
    p_lib_show.add_argument("--root", required=True, help="Library root directory")
    p_lib_show.add_argument("--domain", default=None, help="Optional domain")
    p_lib_show.add_argument("--json", action="store_true", help="Output JSON")
    p_lib_show.set_defaults(func=_cmd_library)

    p_sess = sub.add_parser("session", help="Manage turn-driven Harness2 sessions")
    sess_sub = p_sess.add_subparsers(dest="session_action", required=True)

    p_s_init = sess_sub.add_parser("init", help="Initialize a session")
    p_s_init.add_argument("--workspace", default=".", help="Workspace root")
    p_s_init.add_argument("--run-id", default=None, help="Optional run ID")
    p_s_init.add_argument("--domain", default="general", help="Domain name")
    p_s_init.add_argument("--mission", default="", help="Mission brief")
    p_s_init.add_argument("--k", type=int, default=2, help="Recursion factor k")
    p_s_init.add_argument("--mode", default="parallel", choices=["parallel", "sequential"])
    p_s_init.add_argument("--surface", default="antigravity", choices=["antigravity", "opencode", "codex"])
    p_s_init.add_argument("--library-root", default=None, help="Optional library root")
    p_s_init.set_defaults(func=_cmd_session)

    p_s_next = sess_sub.add_parser("next", help="Get next pending step")
    p_s_next.add_argument("--run-dir", required=True, help="Session run directory")
    p_s_next.set_defaults(func=_cmd_session)

    p_s_sub = sess_sub.add_parser("submit", help="Submit a step result")
    p_s_sub.add_argument("--run-dir", required=True, help="Session run directory")
    p_s_sub.add_argument("--step-id", default=None, help="Step ID")
    p_s_sub.add_argument("--tree-dir", default=None, help="Candidate tree directory")
    p_s_sub.add_argument("--output", default="", help="Step output")
    p_s_sub.add_argument("--choice", default="", help="Selection choice")
    p_s_sub.add_argument("--tokens", type=int, default=0, help="Token count")
    p_s_sub.add_argument("--cost-usd", type=float, default=0.0, help="Cost in USD")
    p_s_sub.set_defaults(func=_cmd_session)

    p_s_stat = sess_sub.add_parser("status", help="Show session status")
    p_s_stat.add_argument("--run-dir", required=True, help="Session run directory")
    p_s_stat.set_defaults(func=_cmd_session)

    p_mcp = sub.add_parser("mcp", help="Run the stdio JSON-RPC 2.0 MCP server")
    p_mcp.set_defaults(func=_cmd_mcp)

    p_doc = sub.add_parser("doctor", help="Run health checks on an Antigravity plugin")
    p_doc.add_argument("--plugin-dir", default=".", help="Plugin directory")
    p_doc.set_defaults(func=_cmd_doctor)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for `harness2-agy`."""
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
