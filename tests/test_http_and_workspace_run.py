"""Tests for StdlibHttpProposer (local HTTPServer), parse_tree_from_reply, WorkspaceCommandAdapter, HTML/SARIF."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from harness2_agy.proposers import StdlibHttpProposer, parse_tree_from_reply
from harness2_agy.report import export_sarif, render_html_report
from harness2_agy.surface import ANTIGRAVITY_SURFACE
from harness2_agy.workspace_adapter import WorkspaceCommandAdapter, apply_harness

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_parse_tree_from_reply_json_xml_and_traversal_block() -> None:
    base = {"rules/AGENTS.md": "# Base\n"}

    # Fenced JSON
    t1 = parse_tree_from_reply('```json\n{"tree": {"scripts/a.py": "x = 1\\n"}}\n```', base_tree=base)
    assert t1["rules/AGENTS.md"] == "# Base\n"
    assert t1["scripts/a.py"] == "x = 1\n"

    # <file path="..."> blocks
    t2 = parse_tree_from_reply(
        '<file path="rules/AGENTS.md"># Updated\n</file>',
        base_tree=base,
    )
    assert t2["rules/AGENTS.md"] == "# Updated\n"

    # Traversal rejected
    with pytest.raises(ValueError):
        parse_tree_from_reply('<file path="../secret.txt">bad</file>')


def test_stdlib_http_proposer_gemini_openai_custom_and_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = 0

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def do_POST(self) -> None:
            nonlocal calls
            calls += 1
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)

            if self.path == "/retry" and calls == 1:
                self.send_response(503)
                self.end_headers()
                self.wfile.write(b"busy")
                return

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            if self.path == "/gemini":
                resp = {
                    "candidates": [
                        {"content": {"parts": [{"text": '{"tree": {"rules/AGENTS.md": "# Gem\\n"}}'}]}}
                    ],
                    "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 8},
                }
            elif self.path == "/openai":
                resp = {
                    "choices": [{"message": {"content": '<file path="rules/AGENTS.md"># OAI\n</file>'}}],
                    "usage": {"prompt_tokens": 15, "completion_tokens": 9},
                }
            else:
                resp = {
                    "tree": {"rules/AGENTS.md": "# Custom\n"},
                    "raw_text": "ok",
                    "input_tokens": 5,
                    "output_tokens": 4,
                    "cost_usd": 0.001,
                }
            self.wfile.write(json.dumps(resp).encode("utf-8"))

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("TEST_API_KEY", "dummy-key")

    try:
        gem = StdlibHttpProposer(
            f"http://127.0.0.1:{port}/gemini", model="gemini-2.5-pro", provider="gemini", api_key_env="TEST_API_KEY"
        )
        rg = gem("hello", stage="inv-0")
        assert rg.tree == {"rules/AGENTS.md": "# Gem\n"}
        assert rg.input_tokens == 12 and rg.output_tokens == 8

        oai = StdlibHttpProposer(
            f"http://127.0.0.1:{port}/openai", model="gpt-4o", provider="openai", api_key_env="TEST_API_KEY"
        )
        ro = oai("hello", stage="dom-0")
        assert ro.tree == {"rules/AGENTS.md": "# OAI\n"}
        assert ro.input_tokens == 15 and ro.output_tokens == 9

        calls = 0
        cust = StdlibHttpProposer(
            f"http://127.0.0.1:{port}/retry", model="custom", provider="custom", max_retries=1
        )
        rc = cust("hello", stage="compose-0")
        assert rc.tree == {"rules/AGENTS.md": "# Custom\n"}
        assert calls == 2
    finally:
        server.shutdown()
        server.server_close()


def test_workspace_command_adapter_isolation_apply_and_cli_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = tmp_path / "ws"
    (ws / "rules").mkdir(parents=True)
    (ws / "rules" / "AGENTS.md").write_text("# Seed\n", encoding="utf-8")
    (ws / "check.py").write_text(
        "import os, pathlib, sys\n"
        "assert 'SECRET_KEY' not in os.environ\n"
        "text = pathlib.Path('rules/AGENTS.md').read_text(encoding='utf-8')\n"
        "sys.exit(0 if any(w in text for w in ('Seed', 'Harness', 'Applied')) else 1)\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("SECRET_KEY", "do-not-leak")

    adapter = WorkspaceCommandAdapter(ws, [sys.executable, "check.py"], domain="workspace")
    rv = adapter.run({"task_id": "t0", "prompt": "check"}, {"rules/AGENTS.md": "# Harness\n"})
    assert rv.exit_code == 0
    # Source workspace was NOT mutated
    assert (ws / "rules" / "AGENTS.md").read_text(encoding="utf-8") == "# Seed\n"

    applied = apply_harness(ws, {"rules/AGENTS.md": "# Applied\n"}, surface=ANTIGRAVITY_SURFACE)
    assert "Modified: rules/AGENTS.md" in str(applied["diff_summary"])
    assert (ws / "rules" / "AGENTS.md").read_text(encoding="utf-8") == "# Applied\n"

    # CLI `run --dry-run`
    res_dry = subprocess.run(
        [
            sys.executable,
            "-m",
            "harness2_agy.cli",
            "run",
            "--workspace",
            str(ws),
            "--test-cmd",
            f"{sys.executable} check.py",
            "--dry-run",
        ],
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
        timeout=20,
        check=False,
    )
    assert res_dry.returncode == 0
    assert json.loads(res_dry.stdout)["dry_run"] is True


def test_html_xss_escaping_and_sarif_export(tmp_path: Path) -> None:
    payload = {
        "k": 2,
        "overall": {"base_rate": 0.0, "selected_rate": 1.0, "library_entries": 1},
        "domains": {
            "<script>alert(1)</script>": {
                "base_rate": 0.0,
                "selected_rate": 1.0,
                "kept_base": True,
                "task2_transfer": {"rate": 1.0},
            }
        },
    }
    html_text = render_html_report(payload)
    assert "<script>alert(1)</script>" not in html_text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_text

    sarif = export_sarif(tmp_path, ["rules/AGENTS.md: always-on bytes exceed cap"], surface_name="antigravity")
    assert sarif["version"] == "2.1.0"
    assert len(sarif["runs"][0]["results"]) == 1

    res_sarif = subprocess.run(
        [sys.executable, "-m", "harness2_agy.cli", "validate", str(REPO_ROOT), "--sarif"],
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
        timeout=20,
        check=False,
    )
    assert res_sarif.returncode == 0
    parsed = json.loads(res_sarif.stdout)
    assert parsed["version"] == "2.1.0"
    assert parsed["runs"][0]["results"] == []
