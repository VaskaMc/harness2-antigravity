"""Tests for v2.2.0 cross-surface migrate, scaffold init, Anthropic HTTP, _io stale-lock, dynamic reports, and MCP convert."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from harness2_agy._io import file_lock
from harness2_agy.migrate import convert_directory
from harness2_agy.proposers import StdlibHttpProposer
from harness2_agy.report import render_html_report, render_markdown_report
from harness2_agy.scaffold import scaffold_plugin
from harness2_agy.surface import ANTIGRAVITY_SURFACE, CODEX_SURFACE, OPENCODE_SURFACE
from harness2_agy.tree import read_tree, validate

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_cross_surface_conversions_all_validate(tmp_path: Path) -> None:
    # 1. OpenCode -> Antigravity
    oc_dir = tmp_path / "oc"
    scaffold_plugin(oc_dir, name="oc-demo", surface="opencode")
    oc_to_agy = tmp_path / "oc_to_agy"
    res1 = convert_directory(oc_dir, oc_to_agy, from_surface="opencode", to_surface="antigravity")
    assert res1["dst_surface"] == "antigravity"
    validate(read_tree(oc_to_agy, ANTIGRAVITY_SURFACE), ANTIGRAVITY_SURFACE)

    # 2. Codex -> Antigravity (including .codex/hooks.json -> hooks.json & .toml -> .md)
    cx_dir = tmp_path / "cx"
    scaffold_plugin(cx_dir, name="cx-demo", surface="codex")
    (cx_dir / ".codex").mkdir(exist_ok=True)
    (cx_dir / ".codex" / "hooks.json").write_text(
        json.dumps({"hooks": {"PreToolUse": [{"matcher": "write_file", "hooks": [{"type": "command", "command": "echo ok"}]}]}}),
        encoding="utf-8",
    )
    cx_to_agy = tmp_path / "cx_to_agy"
    convert_directory(cx_dir, cx_to_agy, from_surface="codex", to_surface="antigravity")
    agy_tree = read_tree(cx_to_agy, ANTIGRAVITY_SURFACE)
    validate(agy_tree, ANTIGRAVITY_SURFACE)
    assert "hooks.json" in agy_tree

    # 3. Antigravity -> OpenCode & Codex via CLI `convert`
    agy_dir = tmp_path / "agy"
    scaffold_plugin(agy_dir, name="agy-demo", surface="antigravity")

    agy_to_oc = tmp_path / "agy_to_oc"
    r_oc = subprocess.run(
        [
            sys.executable,
            "-m",
            "harness2_agy.cli",
            "convert",
            str(agy_dir),
            "--from",
            "antigravity",
            "--to",
            "opencode",
            "--output",
            str(agy_to_oc),
            "--json",
        ],
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
        timeout=20,
        check=False,
    )
    assert r_oc.returncode == 0
    validate(read_tree(agy_to_oc, OPENCODE_SURFACE), OPENCODE_SURFACE)

    agy_to_cx = tmp_path / "agy_to_cx"
    convert_directory(agy_dir, agy_to_cx, from_surface="antigravity", to_surface="codex")
    validate(read_tree(agy_to_cx, CODEX_SURFACE), CODEX_SURFACE)


def test_cli_init_all_3_surfaces_and_antigravity_doctor(tmp_path: Path) -> None:
    for surf_name, surf_obj in (
        ("antigravity", ANTIGRAVITY_SURFACE),
        ("opencode", OPENCODE_SURFACE),
        ("codex", CODEX_SURFACE),
    ):
        dest = tmp_path / f"init_{surf_name}"
        res = subprocess.run(
            [
                sys.executable,
                "-m",
                "harness2_agy.cli",
                "init",
                str(dest),
                "--name",
                f"starter-{surf_name}",
                "--surface",
                surf_name,
            ],
            capture_output=True,
            text=True,
            cwd=str(REPO_ROOT),
            timeout=20,
            check=False,
        )
        assert res.returncode == 0, res.stderr
        validate(read_tree(dest, surf_obj), surf_obj)

    res_doc = subprocess.run(
        [sys.executable, "-m", "harness2_agy.cli", "doctor", "--plugin-dir", str(tmp_path / "init_antigravity")],
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
        timeout=20,
        check=False,
    )
    assert res_doc.returncode == 0
    assert "Doctor OK" in res_doc.stdout


def test_stdlib_http_proposer_anthropic(monkeypatch: pytest.MonkeyPatch) -> None:
    captured_headers: dict[str, str] = {}

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            captured_headers["x-api-key"] = self.headers.get("x-api-key", "")
            captured_headers["anthropic-version"] = self.headers.get("anthropic-version", "")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            resp = {
                "content": [{"type": "text", "text": '<file path="rules/AGENTS.md"># Claude\n</file>'}],
                "usage": {"input_tokens": 21, "output_tokens": 13},
            }
            self.wfile.write(json.dumps(resp).encode("utf-8"))

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")

    try:
        prop = StdlibHttpProposer(
            f"http://127.0.0.1:{port}/v1/messages",
            model="claude-sonnet-4-20250514",
            provider="anthropic",
            api_key_env="ANTHROPIC_API_KEY",
        )
        reply = prop("Improve harness", stage="inv-0")
        assert captured_headers["x-api-key"] == "sk-ant-test"
        assert captured_headers["anthropic-version"] == "2023-06-01"
        assert reply.tree == {"rules/AGENTS.md": "# Claude\n"}
        assert reply.input_tokens == 21
        assert reply.output_tokens == 13
    finally:
        server.shutdown()
        server.server_close()


def test_io_file_lock_stale_recovery(tmp_path: Path) -> None:
    lock_path = tmp_path / "test.lock"
    lock_path.write_text("stale-pid", encoding="utf-8")
    old = time.time() - 120.0
    os.utime(lock_path, (old, old))

    with file_lock(lock_path, timeout=2.0, stale_after=5.0):
        assert lock_path.exists()
    assert not lock_path.exists()


def test_dynamic_mode_columns_in_reports() -> None:
    single_mode = {
        "k": 2,
        "modes": ["parallel"],
        "overall": {
            "base_pass_rate": 0.0,
            "inv_only_pass_rate": 0.0,
            "dom_only_pass_rate": 0.0,
            "selected_pass_rate": 1.0,
            "mode_pass_rates": {"parallel": 1.0},
            "library_entries": 1,
        },
        "domains": [
            {
                "domain": "accounting",
                "base_pass_rate": 0.0,
                "inv_only_pass_rate": 0.0,
                "dom_only_pass_rate": 0.0,
                "selected_pass_rate": 1.0,
                "kept_base": False,
                "modes": {"parallel": {"pass_rate": 1.0}},
                "library_transfer": {"task2_pass_rate": 1.0},
            }
        ],
    }
    md = render_markdown_report(single_mode)
    html_out = render_html_report(single_mode)
    assert "| Parallel |" in md
    assert "| Sequential |" not in md
    assert "<th>Parallel</th>" in html_out
    assert "<th>Sequential</th>" not in html_out


def test_mcp_harness2_convert_end_to_end(tmp_path: Path) -> None:
    src = tmp_path / "oc_src"
    dst = tmp_path / "agy_dst"
    scaffold_plugin(src, name="mcp-conv", surface="opencode")

    reqs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "harness2_convert",
                "arguments": {
                    "src_path": str(src),
                    "dst_path": str(dst),
                    "from_surface": "opencode",
                    "to_surface": "antigravity",
                    "plugin_name": "mcp-conv",
                },
            },
        },
    ]
    proc = subprocess.run(
        [sys.executable, "-m", "harness2_agy.mcp_server"],
        input="\n".join(json.dumps(r) for r in reqs) + "\n",
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=str(REPO_ROOT),
        timeout=20,
        check=False,
    )
    assert proc.returncode == 0
    resps = {r["id"]: r for r in (json.loads(line) for line in proc.stdout.splitlines() if line.strip())}
    assert resps[2]["result"]["isError"] is False
    validate(read_tree(dst, ANTIGRAVITY_SURFACE), ANTIGRAVITY_SURFACE)
