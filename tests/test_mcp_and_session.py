"""Tests for MCP stdio JSON-RPC 2.0 server, session CLI, CachingProposer, and SubprocessProposer."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from harness2_agy.library import Library
from harness2_agy.mcp_server import TOOLS, handle_request
from harness2_agy.proposers import CachingProposer, SubprocessProposer
from harness2_agy.spec import ProposerReply

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_mcp_server_subprocess_jsonrpc_all_7_tools(tmp_path: Path) -> None:
    assert len(TOOLS) == 7

    ws_a = tmp_path / "ws_a"
    (ws_a / "rules").mkdir(parents=True)
    (ws_a / "skills" / "alpha").mkdir(parents=True)
    (ws_a / "rules" / "AGENTS.md").write_text("# A\n", encoding="utf-8")
    (ws_a / "skills" / "alpha" / "SKILL.md").write_text(
        "---\nname: alpha\ndescription: Alpha.\n---\n", encoding="utf-8"
    )

    ws_b = tmp_path / "ws_b"
    (ws_b / "rules").mkdir(parents=True)
    (ws_b / "skills" / "beta").mkdir(parents=True)
    (ws_b / "rules" / "AGENTS.md").write_text("# B\n- Load `beta`.\n", encoding="utf-8")
    (ws_b / "skills" / "beta" / "SKILL.md").write_text(
        "---\nname: beta\ndescription: Beta.\n---\n", encoding="utf-8"
    )

    lib_root = tmp_path / "lib"
    Library(lib_root).add("accounting", "c1", {"rules/AGENTS.md": "# R\n"}, confidence="high")

    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "ping"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "harness2_validate", "arguments": {"path": str(REPO_ROOT)}},
        },
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "harness2_autotrigger", "arguments": {"path": str(ws_a), "dry_run": True}},
        },
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {
                "name": "harness2_diff",
                "arguments": {"base_path": str(ws_a), "candidate_path": str(ws_b)},
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {"name": "harness2_diversity", "arguments": {"paths": [str(ws_a), str(ws_b)]}},
        },
        {
            "jsonrpc": "2.0",
            "id": 8,
            "method": "tools/call",
            "params": {
                "name": "harness2_library_add",
                "arguments": {
                    "root": str(lib_root),
                    "domain": "accounting",
                    "cue": "credit polarity",
                    "lesson": "Preserve negative credits.",
                    "confidence": "high",
                    "tree_path": str(ws_b),
                },
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 9,
            "method": "tools/call",
            "params": {
                "name": "harness2_library_query",
                "arguments": {"root": str(lib_root), "query": "credit polarity", "domain": "accounting"},
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {"name": "unknown_tool", "arguments": {}},
        },
    ]

    proc = subprocess.run(
        [sys.executable, "-m", "harness2_agy.mcp_server"],
        input="\n".join(json.dumps(r) for r in requests) + "\n",
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=str(REPO_ROOT),
        timeout=20,
        check=False,
    )
    assert proc.returncode == 0
    responses = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    by_id = {r["id"]: r for r in responses}

    assert by_id[1]["result"]["serverInfo"]["name"] == "harness2-engine"
    assert by_id[2]["result"] == {}
    assert len(by_id[3]["result"]["tools"]) == 7
    assert by_id[4]["result"]["isError"] is False
    assert by_id[5]["result"]["isError"] is False
    assert by_id[6]["result"]["isError"] is False
    assert by_id[7]["result"]["isError"] is False
    assert by_id[8]["result"]["isError"] is False
    assert by_id[9]["result"]["isError"] is False
    assert ("error" in by_id[10]) or (by_id[10].get("result", {}).get("isError") is True)

    # Unknown JSON-RPC method returns error -32601
    err_resp = handle_request({"jsonrpc": "2.0", "id": 99, "method": "nope"})
    assert err_resp is not None and err_resp["error"]["code"] == -32601


def test_caching_proposer_and_subprocess_proposer(tmp_path: Path) -> None:
    calls = 0

    class _CounterProposer:
        def __call__(
            self, prompt: str, *, stage: str = "", context_dir: Path | None = None
        ) -> ProposerReply:
            nonlocal calls
            calls += 1
            return ProposerReply(
                tree={"rules/AGENTS.md": f"# Cached {calls}\n"},
                raw_text="ok",
                input_tokens=10,
                output_tokens=5,
                cost_usd=0.001,
            )

    cached = CachingProposer(_CounterProposer(), tmp_path / "cache")
    r1 = cached("hello prompt", stage="inv-0")
    r2 = cached("hello prompt", stage="inv-0")
    assert calls == 1
    assert r1.tree == r2.tree

    # SubprocessProposer reading prompt from stdin and returning JSON
    helper_py = tmp_path / "prop.py"
    helper_py.write_text(
        "import json, sys\n"
        "_ = sys.stdin.read()\n"
        "print(json.dumps({'tree': {'rules/AGENTS.md': '# Sub\\n'}, 'raw_text': 'done'}))\n",
        encoding="utf-8",
    )
    sp = SubprocessProposer([sys.executable, str(helper_py)])
    sr = sp("test prompt", stage="propose")
    assert sr.tree == {"rules/AGENTS.md": "# Sub\n"}
    assert sr.raw_text == "done"
