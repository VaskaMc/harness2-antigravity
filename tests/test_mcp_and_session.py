"""Tests for MCP stdio JSON-RPC 2.0 server (11 tools, 4 resources), session, CachingProposer, SubprocessProposer."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from harness2_agy.library import Library
from harness2_agy.mcp_server import RESOURCES, TOOLS, handle_request
from harness2_agy.proposers import CachingProposer, SubprocessProposer
from harness2_agy.session import init_session, next_step, submit_step
from harness2_agy.spec import ProposerReply

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_mcp_server_subprocess_jsonrpc_all_12_tools_and_4_resources(tmp_path: Path) -> None:
    assert len(TOOLS) == 12
    assert len(RESOURCES) == 4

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
    meta = Library(lib_root).add("accounting", "c1", {"rules/AGENTS.md": "# R\n"}, confidence="high")

    sess_ws = tmp_path / "sess_ws"
    (sess_ws / "rules").mkdir(parents=True)
    (sess_ws / "rules" / "AGENTS.md").write_text("# Seed\n", encoding="utf-8")
    run_dir = sess_ws / ".harness2" / "runs" / "mcp_run1"

    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "ping"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 4, "method": "resources/list"},
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "resources/read",
            "params": {"uri": "harness2://surface/antigravity"},
        },
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {"name": "harness2_validate", "arguments": {"path": str(REPO_ROOT)}},
        },
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {"name": "harness2_autotrigger", "arguments": {"path": str(ws_a), "dry_run": True}},
        },
        {
            "jsonrpc": "2.0",
            "id": 8,
            "method": "tools/call",
            "params": {
                "name": "harness2_diff",
                "arguments": {"base_path": str(ws_a), "candidate_path": str(ws_b)},
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 9,
            "method": "tools/call",
            "params": {"name": "harness2_diversity", "arguments": {"paths": [str(ws_a), str(ws_b)]}},
        },
        {
            "jsonrpc": "2.0",
            "id": 10,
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
            "id": 11,
            "method": "tools/call",
            "params": {
                "name": "harness2_library_query",
                "arguments": {"root": str(lib_root), "query": "credit polarity", "domain": "accounting"},
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 12,
            "method": "tools/call",
            "params": {
                "name": "harness2_library_feedback",
                "arguments": {"root": str(lib_root), "entry_id": str(meta["id"]), "verified": True},
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 13,
            "method": "tools/call",
            "params": {
                "name": "harness2_session_init",
                "arguments": {"workspace": str(sess_ws), "run_id": "mcp_run1", "domain": "accounting", "k": 1},
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 14,
            "method": "tools/call",
            "params": {"name": "harness2_session_next", "arguments": {"run_dir": str(run_dir)}},
        },
        {
            "jsonrpc": "2.0",
            "id": 15,
            "method": "tools/call",
            "params": {
                "name": "harness2_session_submit",
                "arguments": {"run_dir": str(run_dir), "step_id": "base_0", "output": "ok"},
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 16,
            "method": "tools/call",
            "params": {"name": "harness2_session_status", "arguments": {"run_dir": str(run_dir)}},
        },
        {
            "jsonrpc": "2.0",
            "id": 17,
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
    assert by_id[1]["result"]["serverInfo"]["version"] == "2.2.0"
    assert by_id[2]["result"] == {}
    assert len(by_id[3]["result"]["tools"]) == 12
    assert len(by_id[4]["result"]["resources"]) == 4
    assert "antigravity" in by_id[5]["result"]["contents"][0]["text"]
    for req_id in range(6, 17):
        assert by_id[req_id]["result"]["isError"] is False, f"Tool call id={req_id} failed: {by_id[req_id]}"
    assert ("error" in by_id[17]) or (by_id[17].get("result", {}).get("isError") is True)

    err_resp = handle_request({"jsonrpc": "2.0", "id": 99, "method": "nope"})
    assert err_resp is not None and err_resp["error"]["code"] == -32601


def test_session_run_id_traversal_and_context_materialization(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / "rules").mkdir(parents=True)
    (ws / "rules" / "AGENTS.md").write_text("# Seed\n", encoding="utf-8")

    for bad_id in ("../escape", "a/b", "bad id with spaces"):
        with pytest.raises(ValueError, match="Invalid run_id"):
            init_session(ws, run_id=bad_id)

    st = init_session(ws, run_id="safe_run-1", domain="accounting", mission="Reconcile.", k=1)
    run_dir = Path(st["run_dir"])
    nxt = next_step(run_dir)
    assert nxt["done"] is False
    ctx_dir = Path(nxt["context_dir"])
    assert (ctx_dir / "MISSION.md").is_file()

    sub = submit_step(run_dir, step_id=nxt["step"]["id"], output="base ok")
    assert sub["ok"] is True


def test_session_multiturn_ledger_reload_accumulates_r_and_p(tmp_path: Path) -> None:
    ws = tmp_path / "ws_multi"
    (ws / "rules").mkdir(parents=True)
    (ws / "rules" / "AGENTS.md").write_text("# Seed\n", encoding="utf-8")

    cand_dir = tmp_path / "cand_tree"
    (cand_dir / "rules").mkdir(parents=True)
    (cand_dir / "rules" / "AGENTS.md").write_text("# Improved\n", encoding="utf-8")

    st = init_session(ws, run_id="multi_k1", domain="accounting", mission="Reconcile.", k=1)
    run_dir = Path(st["run_dir"])

    for step_id, is_propose in (("base_0", False), ("inv_0", True), ("dom_0", True), ("compose_0", True)):
        res = submit_step(
            run_dir,
            step_id=step_id,
            tree_dir=cand_dir if is_propose else None,
            output=f"done {step_id}",
            tokens=100,
            cost_usd=0.002,
        )
        assert res["ok"] is True

    final_status = res["status"]
    assert final_status["R"] == 4
    assert final_status["P"] == 3
    state = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
    assert state["ledger"]["usd"] == pytest.approx(0.014)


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
