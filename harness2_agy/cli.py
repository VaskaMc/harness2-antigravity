"""Command-line interface for harness2-agy."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from .benchmarks import run_benchmark_suite, run_demo
from .library import Library
from .surface import ANTIGRAVITY_SURFACE, get_surface
from .tree import autotrigger, read_tree, validate, write_tree


def _cmd_validate(args: argparse.Namespace) -> int:
    surface = get_surface(args.surface)
    root = Path(args.path)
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
    tree = read_tree(root, surface)
    updated = autotrigger(tree, surface)
    target = surface.autotrigger_file
    changed = target and updated.get(target, "") != tree.get(target, "")
    if args.dry_run:
        if changed:
            print(f"[dry-run] Would update {target}")
            print(updated[target])
        else:
            print("[dry-run] No missing skill triggers.")
        return 0

    if changed:
        write_tree({target: updated[target]}, root, surface)
        print(f"Updated {root / target}")
    else:
        print("No missing skill triggers.")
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
        hits = lib.query(
            args.query_text,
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
            tree = lib.tree_of(args.entry_id, domain=args.domain)
        except KeyError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        cdir = lib.context_dir(args.entry_id, domain=args.domain)
        meta = json.loads((cdir / "meta.json").read_text(encoding="utf-8"))
        payload = {"meta": meta, "files": sorted(tree.keys())}
        if args.json:
            print(json.dumps(payload, indent=2, sort_keys=True))
        else:
            print(f"Entry: {meta.get('id')} ({meta.get('confidence')})")
            print(f"Files: {sorted(tree.keys())}")
        return 0

    return 1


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
    if not census["has_hooks"]:
        issues.append("missing hooks.json")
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
    p_lib_query.add_argument("query_text", help="Task or query text")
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
