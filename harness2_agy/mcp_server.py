"""Pure-stdlib UTF-8 stdio JSON-RPC 2.0 MCP server for Harness² Engine.

Exposes 7 tools:
- harness2_validate
- harness2_autotrigger
- harness2_diff
- harness2_diversity
- harness2_library_query
- harness2_library_add
- harness2_session_status
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from harness2_agy.library import Library
from harness2_agy.session import session_status
from harness2_agy.surface import get_surface
from harness2_agy.tree import (
    autotrigger,
    diff_summary,
    diversity,
    read_tree,
    validate,
    write_tree,
)

TOOLS: list[dict[str, Any]] = [
    {
        "name": "harness2_validate",
        "description": "Validate an Antigravity, OpenCode, or Codex plugin/workspace directory.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to plugin or workspace root."},
                "surface": {
                    "type": "string",
                    "enum": ["antigravity", "opencode", "codex"],
                    "default": "antigravity",
                },
            },
            "required": ["path"],
        },
    },
    {
        "name": "harness2_autotrigger",
        "description": "Check or append missing skill autotrigger lines in rules/AGENTS.md.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to plugin or workspace root."},
                "surface": {
                    "type": "string",
                    "enum": ["antigravity", "opencode", "codex"],
                    "default": "antigravity",
                },
                "dry_run": {"type": "boolean", "default": True},
            },
            "required": ["path"],
        },
    },
    {
        "name": "harness2_diff",
        "description": "Compute a deterministic diff summary between two harness directories.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "base_path": {"type": "string"},
                "candidate_path": {"type": "string"},
                "surface": {
                    "type": "string",
                    "enum": ["antigravity", "opencode", "codex"],
                    "default": "antigravity",
                },
            },
            "required": ["base_path", "candidate_path"],
        },
    },
    {
        "name": "harness2_diversity",
        "description": "Measure structural diversity (unique trees & Jaccard distance) across candidate directories.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paths": {"type": "array", "items": {"type": "string"}},
                "surface": {
                    "type": "string",
                    "enum": ["antigravity", "opencode", "codex"],
                    "default": "antigravity",
                },
            },
            "required": ["paths"],
        },
    },
    {
        "name": "harness2_library_query",
        "description": "Query domain-stratified EXPERIENCE.md priors from the Harness² Experience Library.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string", "description": "Path to .harness2/library root."},
                "query": {"type": "string", "description": "Search query or task description."},
                "domain": {"type": "string", "description": "Optional domain filter."},
                "top_k": {"type": "integer", "default": 5, "minimum": 1},
            },
            "required": ["root", "query"],
        },
    },
    {
        "name": "harness2_library_add",
        "description": "Persist a causal, answer-free experience entry into the Harness² Experience Library.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string", "description": "Path to .harness2/library root."},
                "domain": {"type": "string"},
                "cue": {"type": "string"},
                "lesson": {"type": "string"},
                "evidence": {"type": "string", "default": ""},
                "confidence": {"type": "string", "enum": ["low", "medium", "high"], "default": "medium"},
                "tree_path": {"type": "string", "description": "Optional harness directory to snapshot."},
                "surface": {
                    "type": "string",
                    "enum": ["antigravity", "opencode", "codex"],
                    "default": "antigravity",
                },
            },
            "required": ["root", "domain", "cue", "lesson"],
        },
    },
    {
        "name": "harness2_session_status",
        "description": "Inspect the current state and R/P budget of a turn-driven Harness² session.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "run_dir": {"type": "string", "description": "Path to .harness2/runs/<run_id>."},
            },
            "required": ["run_dir"],
        },
    },
]


def _call_tool(name: str, args: dict[str, Any]) -> Any:
    if name == "harness2_validate":
        surf = get_surface(str(args.get("surface", "antigravity")))
        tree = read_tree(Path(str(args["path"])), surf)
        return validate(tree, surf)

    if name == "harness2_autotrigger":
        surf = get_surface(str(args.get("surface", "antigravity")))
        root = Path(str(args["path"]))
        before = read_tree(root, surf)
        after = autotrigger(before, surf)
        dry_run = bool(args.get("dry_run", True))
        changed = before != after
        if changed and not dry_run:
            write_tree(after, root, surf)
        return {
            "changed": changed,
            "dry_run": dry_run,
            "diff": diff_summary(before, after),
        }

    if name == "harness2_diff":
        surf = get_surface(str(args.get("surface", "antigravity")))
        base = read_tree(Path(str(args["base_path"])), surf)
        cand = read_tree(Path(str(args["candidate_path"])), surf)
        return {"diff": diff_summary(base, cand)}

    if name == "harness2_diversity":
        surf = get_surface(str(args.get("surface", "antigravity")))
        paths = [Path(str(p)) for p in args.get("paths", [])]
        trees = [read_tree(p, surf) for p in paths]
        return diversity(trees, surf)

    if name == "harness2_library_query":
        lib = Library(Path(str(args["root"])))
        top_k = int(args.get("top_k", 5))
        if top_k < 1:
            raise ValueError("top_k must be >= 1")
        hits = lib.query(
            str(args["query"]),
            domain=str(args["domain"]) if args.get("domain") else None,
            top_k=top_k,
        )
        return {"count": len(hits), "hits": hits}

    if name == "harness2_library_add":
        lib = Library(Path(str(args["root"])))
        surf_name = str(args.get("surface", "antigravity"))
        surf = get_surface(surf_name)
        tree_path = args.get("tree_path")
        tree = read_tree(Path(str(tree_path)), surf) if tree_path else {}
        cue = str(args["cue"])
        lesson = str(args["lesson"])
        evidence = str(args.get("evidence", ""))
        entry_name = str(args.get("name") or cue)
        entry = lib.add(
            str(args["domain"]),
            entry_name,
            tree,
            surface=surf,
            experience={"cue": cue, "lesson": lesson, "evidence": evidence},
            confidence=str(args.get("confidence", "medium")),
        )
        return {"added": entry}

    if name == "harness2_session_status":
        return session_status(Path(str(args["run_dir"])))

    raise KeyError(f"Unknown tool: {name}")


def handle_request(req: dict[str, Any]) -> dict[str, Any] | None:
    """Handle a single JSON-RPC 2.0 MCP request; return None for notifications."""
    method = req.get("method")
    req_id = req.get("id")
    params = req.get("params") or {}

    if method == "notifications/initialized":
        if req_id is None:
            return None
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if req_id is None and isinstance(method, str) and method.startswith("notifications/"):
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "harness2-engine", "version": "2.0.0"},
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        tool_name = params.get("name", "")
        tool_args = params.get("arguments") or {}
        if not isinstance(tool_args, dict):
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": "arguments must be an object"},
            }
        try:
            result = _call_tool(str(tool_name), tool_args)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(result, indent=2)}],
                    "isError": False,
                },
            }
        except Exception as exc:  # noqa: BLE001 — return MCP tool error payload
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"error": str(exc)})}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def serve_stdio() -> None:
    """Run the UTF-8 newline-delimited JSON-RPC 2.0 MCP server loop on stdio."""
    while True:
        raw_line = sys.stdin.buffer.readline()
        if not raw_line:
            break
        line = raw_line.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as exc:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc.msg}"},
            }
            sys.stdout.buffer.write((json.dumps(err) + "\n").encode("utf-8"))
            sys.stdout.buffer.flush()
            continue

        resp = handle_request(req)
        if resp is not None:
            sys.stdout.buffer.write((json.dumps(resp) + "\n").encode("utf-8"))
            sys.stdout.buffer.flush()


if __name__ == "__main__":
    serve_stdio()
