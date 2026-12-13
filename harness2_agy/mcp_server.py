"""Pure-stdlib UTF-8 stdio JSON-RPC 2.0 MCP server for Harness² Engine (v2.2.0).

Exposes 12 tools:
- harness2_validate
- harness2_autotrigger
- harness2_diff
- harness2_diversity
- harness2_convert
- harness2_library_query
- harness2_library_add
- harness2_library_feedback
- harness2_session_init
- harness2_session_next
- harness2_session_submit
- harness2_session_status

And 4 MCP resources:
- harness2://surface/antigravity
- harness2://surface/opencode
- harness2://surface/codex
- harness2://protocol/overview
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from harness2_agy.library import Library
from harness2_agy.migrate import convert_directory
from harness2_agy.session import init_session, next_step, session_status, submit_step
from harness2_agy.surface import SURFACES, get_surface
from harness2_agy.tree import (
    autotrigger,
    diff_summary,
    diversity,
    read_tree,
    validate,
    write_tree,
)

_SURFACE_SCHEMA: dict[str, Any] = {
    "type": "string",
    "enum": sorted(SURFACES.keys()),
    "default": "antigravity",
}

_SURFACE_ENUM_REQUIRED: dict[str, Any] = {
    "type": "string",
    "enum": sorted(SURFACES.keys()),
}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "harness2_validate",
        "description": "Validate an Antigravity, OpenCode, or Codex plugin/workspace directory.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to plugin or workspace root."},
                "surface": _SURFACE_SCHEMA,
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
                "surface": _SURFACE_SCHEMA,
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
                "surface": _SURFACE_SCHEMA,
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
                "surface": _SURFACE_SCHEMA,
            },
            "required": ["paths"],
        },
    },
    {
        "name": "harness2_convert",
        "description": "Convert a harness directory between Antigravity, OpenCode, and Codex surfaces.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "src_path": {"type": "string", "description": "Source harness directory."},
                "dst_path": {"type": "string", "description": "Destination harness directory."},
                "from_surface": _SURFACE_ENUM_REQUIRED,
                "to_surface": _SURFACE_ENUM_REQUIRED,
                "plugin_name": {"type": "string", "description": "Optional target plugin name."},
            },
            "required": ["src_path", "dst_path", "from_surface", "to_surface"],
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
                "surface": _SURFACE_SCHEMA,
            },
            "required": ["root", "domain", "cue", "lesson"],
        },
    },
    {
        "name": "harness2_library_feedback",
        "description": "Record verification or contradiction feedback on a Harness² Library entry.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string", "description": "Path to .harness2/library root."},
                "entry_id": {"type": "string", "description": "Library entry ID (e.g. accounting/slug)."},
                "verified": {"type": "boolean", "description": "True if verified, False if contradicted."},
            },
            "required": ["root", "entry_id", "verified"],
        },
    },
    {
        "name": "harness2_session_init",
        "description": "Initialize a disk-backed turn-driven Harness² session.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "workspace": {"type": "string"},
                "run_id": {"type": "string"},
                "domain": {"type": "string", "default": "general"},
                "mission": {"type": "string", "default": ""},
                "k": {"type": "integer", "default": 2, "minimum": 1},
                "mode": {"type": "string", "enum": ["parallel", "sequential"], "default": "parallel"},
                "surface": _SURFACE_SCHEMA,
                "library_root": {"type": "string"},
            },
            "required": ["workspace"],
        },
    },
    {
        "name": "harness2_session_next",
        "description": "Fetch the next pending step and materialized ContextTree for a Harness² session.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "run_dir": {"type": "string", "description": "Path to .harness2/runs/<run_id>."},
            },
            "required": ["run_dir"],
        },
    },
    {
        "name": "harness2_session_submit",
        "description": "Submit a step result (candidate tree, blind choice, or experience) to a Harness² session.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "run_dir": {"type": "string", "description": "Path to .harness2/runs/<run_id>."},
                "step_id": {"type": "string"},
                "tree_dir": {"type": "string"},
                "output": {"type": "string", "default": ""},
                "choice": {"type": "string", "default": ""},
                "experience": {"type": "object"},
                "tokens": {"type": "integer", "default": 0},
                "cost_usd": {"type": "number", "default": 0.0},
            },
            "required": ["run_dir"],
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

RESOURCES: list[dict[str, str]] = [
    *(
        {
            "uri": f"harness2://surface/{name}",
            "name": f"{name.capitalize()} SurfaceSpec",
            "description": f"File layout, always-on cap, and manifest rules for {name}.",
            "mimeType": "application/json",
        }
        for name in sorted(SURFACES.keys())
    ),
    {
        "uri": "harness2://protocol/overview",
        "name": "Harness² Protocol Overview",
        "description": "Summary of R=4k/P=3k budget identity, 2-axis Propose-Probe-Compose, and Blind Selection.",
        "mimeType": "text/markdown",
    },
]


def _surface_json(name: str) -> str:
    surf = get_surface(name)
    data = {
        "name": surf.name,
        "always_on": list(surf.always_on),
        "always_on_max": surf.always_on_max,
        "always_on_cap_reason": surf.always_on_cap_reason,
        "skill_dir": surf.skill_dir,
        "subagent_dir": surf.subagent_dir,
        "hook_events": list(surf.hook_events),
    }
    return json.dumps(data, indent=2)


def _protocol_overview() -> str:
    return (
        "# Harness² Protocol Overview (v2.2.0)\n\n"
        "- **Budget Identity**: `R = 4k` rollouts (`k` base + `k` INV + `k` DOM + `k` Compose) "
        "and `P = 3k` proposer sessions (`k` INV + `k` DOM + `k` Compose).\n"
        "- **Answer-Free Optimization**: Never leak held-out grader verdicts into ContextTree or Library.\n"
        "- **Blind Selection**: SHA-1 anonymized `A..Z` tags + `CHOICE: KEEP_BASE` regression guard.\n"
        "- **Evidence-Is-Data**: Re-verify `EXPERIENCE.md` priors against current workspace files.\n"
    )


def _read_resource(uri: str) -> dict[str, Any]:
    prefix = "harness2://surface/"
    if uri.startswith(prefix):
        name = uri[len(prefix) :]
        if name in SURFACES:
            return {"uri": uri, "mimeType": "application/json", "text": _surface_json(name)}
    if uri == "harness2://protocol/overview":
        return {"uri": uri, "mimeType": "text/markdown", "text": _protocol_overview()}
    raise KeyError(f"Unknown resource URI: {uri}")


def _tool_validate(args: dict[str, Any]) -> Any:
    target = Path(str(args["path"]))
    if not target.exists():
        raise FileNotFoundError(f"Path does not exist: {target}")
    surf = get_surface(str(args.get("surface", "antigravity")))
    return validate(read_tree(target, surf), surf)


def _tool_autotrigger(args: dict[str, Any]) -> Any:
    surf = get_surface(str(args.get("surface", "antigravity")))
    root = Path(str(args["path"]))
    if not root.exists():
        raise FileNotFoundError(f"Path does not exist: {root}")
    before = read_tree(root, surf)
    after = autotrigger(before, surf)
    dry_run = bool(args.get("dry_run", True))
    changed = before != after
    if changed and not dry_run:
        write_tree(after, root, surf)
    return {"changed": changed, "dry_run": dry_run, "diff": diff_summary(before, after)}


def _tool_diff(args: dict[str, Any]) -> Any:
    surf = get_surface(str(args.get("surface", "antigravity")))
    base = read_tree(Path(str(args["base_path"])), surf)
    cand = read_tree(Path(str(args["candidate_path"])), surf)
    return {"diff": diff_summary(base, cand)}


def _tool_diversity(args: dict[str, Any]) -> Any:
    surf = get_surface(str(args.get("surface", "antigravity")))
    trees = [read_tree(Path(str(p)), surf) for p in args.get("paths", [])]
    return diversity(trees, surf)


def _tool_convert(args: dict[str, Any]) -> Any:
    return convert_directory(
        Path(str(args["src_path"])),
        Path(str(args["dst_path"])),
        from_surface=str(args["from_surface"]),
        to_surface=str(args["to_surface"]),
        plugin_name=str(args["plugin_name"]) if args.get("plugin_name") else None,
    )


def _tool_library_query(args: dict[str, Any]) -> Any:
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


def _tool_library_add(args: dict[str, Any]) -> Any:
    lib = Library(Path(str(args["root"])))
    surf = get_surface(str(args.get("surface", "antigravity")))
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


def _tool_library_feedback(args: dict[str, Any]) -> Any:
    lib = Library(Path(str(args["root"])))
    updated = lib.record_feedback(str(args["entry_id"]), verified=bool(args["verified"]))
    return {"updated": updated}


def _tool_session_init(args: dict[str, Any]) -> Any:
    return init_session(
        Path(str(args["workspace"])),
        run_id=str(args["run_id"]) if args.get("run_id") else None,
        domain=str(args.get("domain", "general")),
        mission=str(args.get("mission", "")),
        k=int(args.get("k", 2)),
        mode=str(args.get("mode", "parallel")),
        surface=str(args.get("surface", "antigravity")),
        library_root=Path(str(args["library_root"])) if args.get("library_root") else None,
    )


def _tool_session_next(args: dict[str, Any]) -> Any:
    return next_step(Path(str(args["run_dir"])))


def _tool_session_submit(args: dict[str, Any]) -> Any:
    return submit_step(
        Path(str(args["run_dir"])),
        step_id=str(args["step_id"]) if args.get("step_id") else None,
        tree_dir=Path(str(args["tree_dir"])) if args.get("tree_dir") else None,
        output=str(args.get("output", "")),
        choice=str(args.get("choice", "")),
        experience=args.get("experience") if isinstance(args.get("experience"), dict) else None,
        tokens=int(args.get("tokens", 0)),
        cost_usd=float(args.get("cost_usd", 0.0)),
    )


def _tool_session_status(args: dict[str, Any]) -> Any:
    return session_status(Path(str(args["run_dir"])))


_TOOL_HANDLERS: dict[str, Callable[[dict[str, Any]], Any]] = {
    "harness2_validate": _tool_validate,
    "harness2_autotrigger": _tool_autotrigger,
    "harness2_diff": _tool_diff,
    "harness2_diversity": _tool_diversity,
    "harness2_convert": _tool_convert,
    "harness2_library_query": _tool_library_query,
    "harness2_library_add": _tool_library_add,
    "harness2_library_feedback": _tool_library_feedback,
    "harness2_session_init": _tool_session_init,
    "harness2_session_next": _tool_session_next,
    "harness2_session_submit": _tool_session_submit,
    "harness2_session_status": _tool_session_status,
}


def _call_tool(name: str, args: dict[str, Any]) -> Any:
    handler = _TOOL_HANDLERS.get(name)
    if handler is None:
        raise KeyError(f"Unknown tool: {name}")
    return handler(args)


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
                "capabilities": {"tools": {}, "resources": {}},
                "serverInfo": {"name": "harness2-engine", "version": "2.2.0"},
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

    if method == "resources/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"resources": RESOURCES}}

    if method == "resources/read":
        uri = str(params.get("uri", ""))
        try:
            content = _read_resource(uri)
            return {"jsonrpc": "2.0", "id": req_id, "result": {"contents": [content]}}
        except KeyError as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": str(exc)},
            }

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
