"""Disk-backed atomic turn-driven session state machine for Antigravity Harness².

Persists state under ``.harness2/runs/<run_id>/state.json`` and bridges
Antigravity's native subagents (``harness2-inv-editor``, ``harness2-dom-editor``,
``harness2-composer``, ``harness2-selector``) into ``Ledger``, ``ContextTree``,
``validate``, ``assign_ids``, and ``Library``.
"""

from __future__ import annotations

import json
import os
import tempfile
import uuid
from pathlib import Path
from typing import Any

from harness2_agy.context import assert_no_grader_verdicts
from harness2_agy.ledger import Ledger
from harness2_agy.library import Library
from harness2_agy.selection import assign_ids, parse_choice, parse_experience
from harness2_agy.surface import get_surface
from harness2_agy.tree import read_tree, validate, write_tree


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".state_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def _load_state(run_dir: Path | str) -> tuple[Path, dict[str, Any]]:
    rdir = Path(run_dir)
    state_path = rdir / "state.json"
    if not state_path.is_file():
        raise FileNotFoundError(f"Session state not found: {state_path}")
    data = json.loads(state_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise TypeError(f"Invalid session state in {state_path}")
    return rdir, data


def _build_steps(k: int, mode: str) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    if mode == "sequential":
        for t in range(k):
            steps.append({
                "id": f"base_{t}",
                "phase": "base_probe",
                "subagent": None,
                "kind": "rollout",
                "status": "pending",
            })
            steps.append({
                "id": f"inv_{t}",
                "phase": "propose_inv",
                "subagent": "harness2-inv-editor",
                "kind": "session_and_rollout",
                "status": "pending",
            })
            steps.append({
                "id": f"dom_{t}",
                "phase": "propose_dom",
                "subagent": "harness2-dom-editor",
                "kind": "session_and_rollout",
                "status": "pending",
            })
            steps.append({
                "id": f"compose_{t}",
                "phase": "compose",
                "subagent": "harness2-composer",
                "kind": "session_and_rollout",
                "status": "pending",
            })
    else:
        for i in range(k):
            steps.append({
                "id": f"base_{i}",
                "phase": "base_probe",
                "subagent": None,
                "kind": "rollout",
                "status": "pending",
            })
        for i in range(k):
            steps.append({
                "id": f"inv_{i}",
                "phase": "propose_inv",
                "subagent": "harness2-inv-editor",
                "kind": "session_and_rollout",
                "status": "pending",
            })
        for i in range(k):
            steps.append({
                "id": f"dom_{i}",
                "phase": "propose_dom",
                "subagent": "harness2-dom-editor",
                "kind": "session_and_rollout",
                "status": "pending",
            })
        for i in range(k):
            steps.append({
                "id": f"compose_{i}",
                "phase": "compose",
                "subagent": "harness2-composer",
                "kind": "session_and_rollout",
                "status": "pending",
            })

    steps.append({
        "id": "select",
        "phase": "select",
        "subagent": "harness2-selector",
        "kind": "aux",
        "status": "pending",
    })
    steps.append({
        "id": "reflect",
        "phase": "reflect",
        "subagent": None,
        "kind": "aux",
        "status": "pending",
    })
    return steps


def init_session(
    workspace: Path | str,
    *,
    run_id: str | None = None,
    domain: str = "general",
    mission: str = "",
    k: int = 2,
    mode: str = "parallel",
    surface: str = "antigravity",
    library_root: Path | str | None = None,
) -> dict[str, Any]:
    """Initialize a disk-backed Harness² session under ``<workspace>/.harness2/runs/<run_id>``."""
    if k < 1:
        raise ValueError(f"k must be >= 1, got {k}")
    if mode not in ("parallel", "sequential"):
        raise ValueError(f"mode must be 'parallel' or 'sequential', got {mode!r}")

    ws = Path(workspace)
    surf = get_surface(surface)
    rid = run_id or uuid.uuid4().hex[:10]
    run_dir = ws / ".harness2" / "runs" / rid
    trees_dir = run_dir / "trees"
    base_dir = trees_dir / "base"

    seed_tree = read_tree(ws, surf) if ws.is_dir() else {}
    write_tree(seed_tree, base_dir, surf)

    lib_path = Path(library_root) if library_root is not None else (ws / ".harness2" / "library")
    priors: list[dict[str, Any]] = []
    if lib_path.is_dir():
        lib = Library(lib_path)
        priors = lib.query(mission or domain, domain=domain, top_k=3)

    ledger = Ledger(k=k)
    steps = _build_steps(k, mode)

    state: dict[str, Any] = {
        "run_id": rid,
        "workspace": str(ws.resolve()),
        "run_dir": str(run_dir.resolve()),
        "surface": surface,
        "domain": domain,
        "mission": mission,
        "k": k,
        "mode": mode,
        "library_root": str(lib_path),
        "priors": [{"id": p.get("id"), "cue": p.get("cue", ""), "lesson": p.get("lesson", "")} for p in priors],
        "steps": steps,
        "candidates": {},
        "blind_map": {},
        "selected": None,
        "kept_base": False,
        "experience": None,
        "ledger": ledger.to_dict(),
    }
    _atomic_write_json(run_dir / "state.json", state)
    return session_status(run_dir)


def next_step(run_dir: Path | str) -> dict[str, Any]:
    """Return the next pending step for the turn-driven session."""
    rdir, state = _load_state(run_dir)
    steps: list[dict[str, Any]] = state["steps"]
    pending = [s for s in steps if s["status"] == "pending"]
    if not pending:
        return {
            "run_id": state["run_id"],
            "done": True,
            "phase": "done",
            "step": None,
        }

    step = dict(pending[0])
    if step["phase"] == "select" and not state.get("blind_map"):
        surf = get_surface(state["surface"])
        cand_ids = [
            s["id"]
            for s in steps
            if s["phase"] == "compose" and s["status"] == "done" and s["id"] in state["candidates"]
        ]
        if not cand_ids:
            cand_ids = list(state["candidates"].keys())
        if cand_ids:
            cand_trees = [read_tree(rdir / "trees" / cid, surf) for cid in cand_ids]
            _tagged, id_map = assign_ids(cand_trees, seed=state["run_id"])
            blind_map = {tag: cand_ids[idx] for tag, idx in id_map.items()}
            state["blind_map"] = blind_map
            _atomic_write_json(rdir / "state.json", state)

    payload: dict[str, Any] = {
        "run_id": state["run_id"],
        "done": False,
        "phase": step["phase"],
        "step": step,
        "domain": state["domain"],
        "mission": state["mission"],
        "priors": state.get("priors", []),
    }
    if step["phase"] == "select":
        payload["blind_tags"] = sorted(state.get("blind_map", {}).keys())
        payload["allow_keep_base"] = True
    return payload


def submit_step(
    run_dir: Path | str,
    *,
    step_id: str | None = None,
    tree_dir: Path | str | None = None,
    output: str = "",
    choice: str = "",
    experience: dict[str, str] | None = None,
    tokens: int = 0,
    cost_usd: float = 0.0,
) -> dict[str, Any]:
    """Submit the result of a pending step, validating trees and advancing the ledger."""
    rdir, state = _load_state(run_dir)
    if output:
        assert_no_grader_verdicts(output)

    steps: list[dict[str, Any]] = state["steps"]
    target_step: dict[str, Any] | None = None
    for s in steps:
        if step_id is not None:
            if s["id"] == step_id:
                target_step = s
                break
        elif s["status"] == "pending":
            target_step = s
            break

    if target_step is None:
        raise ValueError(f"No matching pending step found (step_id={step_id!r})")

    surf = get_surface(state["surface"])
    k = int(state["k"])
    ledger_data = state["ledger"]
    ledger = Ledger(k=k)
    # Restore prior ledger counts
    for entry in ledger_data.get("entries", []):
        kind = entry.get("kind", "")
        lbl = str(entry.get("label", ""))
        tok = int(entry.get("tokens", 0))
        usd = float(entry.get("cost_usd", 0.0))
        note = str(entry.get("note", ""))
        if kind == "rollout":
            ledger.rollout(lbl, tokens=tok, cost_usd=usd, note=note)
        elif kind == "session":
            ledger.session(lbl, input_tokens=tok, cost_usd=usd, note=note)

    sid = target_step["id"]
    phase = target_step["phase"]

    if phase in ("propose_inv", "propose_dom", "compose"):
        if tree_dir is not None:
            cand_tree = read_tree(Path(tree_dir), surf)
            try:
                validate(cand_tree, surf)
            except ValueError as exc:
                return {
                    "ok": False,
                    "step_id": sid,
                    "errors": [str(exc)],
                    "status": session_status(rdir),
                }
            write_tree(cand_tree, rdir / "trees" / sid, surf)
            state["candidates"][sid] = {"output": output[:500]}
        ledger.session(sid, input_tokens=tokens, cost_usd=cost_usd)
        ledger.rollout(sid, tokens=tokens, cost_usd=cost_usd)
    elif phase == "base_probe":
        state["candidates"][sid] = {"output": output[:500]}
        ledger.rollout(sid, tokens=tokens, cost_usd=cost_usd)
    elif phase == "select":
        blind_map: dict[str, str] = state.get("blind_map", {})
        raw_choice = choice or output
        if raw_choice.strip().upper() in ("KEEP_BASE", "CHOICE: KEEP_BASE"):
            state["kept_base"] = True
            state["selected"] = "base"
        elif blind_map:
            tag = parse_choice(raw_choice, blind_map.keys())
            state["selected"] = blind_map[tag]
            state["kept_base"] = False
        else:
            state["kept_base"] = True
            state["selected"] = "base"
    elif phase == "reflect":
        exp = experience
        if exp is None and output.strip():
            exp = parse_experience(output)
        state["experience"] = exp
        if exp and exp.get("cue") != "NO_ENTRY":
            lib_root = Path(state["library_root"])
            lib = Library(lib_root)
            sel_id = state.get("selected") or "base"
            sel_dir = rdir / "trees" / sel_id
            sel_tree = read_tree(sel_dir, surf) if sel_dir.is_dir() else read_tree(rdir / "trees" / "base", surf)
            lib.add(
                state["domain"],
                exp.get("cue", state["domain"]),
                sel_tree,
                surface=surf,
                experience=exp,
                confidence=exp.get("confidence", "medium"),
            )

    target_step["status"] = "done"
    target_step["output"] = output[:500]
    state["ledger"] = ledger.to_dict()
    _atomic_write_json(rdir / "state.json", state)
    return {"ok": True, "step_id": sid, "status": session_status(rdir)}


def session_status(run_dir: Path | str) -> dict[str, Any]:
    """Return a concise status summary for a Harness² session."""
    _, state = _load_state(run_dir)
    steps: list[dict[str, Any]] = state["steps"]
    done_count = sum(1 for s in steps if s["status"] == "done")
    pending = [s["id"] for s in steps if s["status"] == "pending"]
    ledger_dict = state.get("ledger", {})
    k = int(state["k"])
    return {
        "run_id": state["run_id"],
        "run_dir": state["run_dir"],
        "domain": state["domain"],
        "mode": state["mode"],
        "k": k,
        "R": ledger_dict.get("R", 0),
        "P": ledger_dict.get("P", 0),
        "R_target": 4 * k,
        "P_target": 3 * k,
        "completed_steps": done_count,
        "total_steps": len(steps),
        "next_step_id": pending[0] if pending else None,
        "done": len(pending) == 0,
        "selected": state.get("selected"),
        "kept_base": state.get("kept_base", False),
    }
