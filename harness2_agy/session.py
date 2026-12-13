"""Disk-backed atomic turn-driven session state machine for Antigravity Harness².

Persists state under ``.harness2/runs/<run_id>/state.json`` with cross-platform
file locking, strict ``run_id`` validation, sanitized ``ContextTree``
materialization, and bridges into ``Ledger``, ``validate``, ``assign_ids``, and
``Library``.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from harness2_agy.context import assert_no_grader_verdicts
from harness2_agy.ledger import Ledger
from harness2_agy.library import Library
from harness2_agy.selection import assign_ids, parse_choice, parse_experience
from harness2_agy.surface import get_surface
from harness2_agy.tree import read_tree, validate, write_tree

_RUN_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
_STATE_THREAD_LOCK = threading.Lock()


def _validate_run_id(run_id: str) -> str:
    if not _RUN_ID_RE.fullmatch(run_id):
        raise ValueError(
            f"Invalid run_id {run_id!r}: must match [A-Za-z0-9_-]{{1,64}}"
        )
    return run_id


@contextmanager
def _locked_state(run_dir: Path, timeout: float = 10.0) -> Iterator[None]:
    """Cross-platform lock around state.json read-modify-write."""
    run_dir.mkdir(parents=True, exist_ok=True)
    lock_path = run_dir / ".state.lock"
    with _STATE_THREAD_LOCK:
        deadline = time.monotonic() + timeout
        while True:
            try:
                fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.close(fd)
                break
            except FileExistsError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Timed out waiting for session lock: {lock_path}") from None
                time.sleep(0.01)
        try:
            yield
        finally:
            lock_path.unlink(missing_ok=True)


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


def _materialize_step_context(
    rdir: Path,
    state: dict[str, Any],
    step: dict[str, Any],
) -> Path:
    """Materialize a sanitized ContextTree under <run_dir>/contexts/<step_id>/."""
    sid = str(step["id"])
    ctx_dir = rdir / "contexts" / sid
    ctx_dir.mkdir(parents=True, exist_ok=True)

    mission_text = str(state.get("mission") or "").strip()
    assert_no_grader_verdicts(mission_text)

    mission_lines = [
        f"# Harness² Step Context: {sid}",
        "",
        f"- **Phase**: `{step.get('phase', '')}`",
        f"- **Subagent**: `{step.get('subagent') or 'none'}`",
        f"- **Domain**: `{state.get('domain', 'general')}`",
        f"- **Mode**: `{state.get('mode', 'parallel')}`",
        "",
        "## Mission",
        mission_text or "(no mission provided)",
        "",
    ]
    priors = state.get("priors") or []
    if priors:
        mission_lines.append("## Prior Lessons (Re-Verify Before Applying)")
        for p in priors:
            cue = str(p.get("cue", ""))
            lesson = str(p.get("lesson", ""))
            assert_no_grader_verdicts(cue)
            assert_no_grader_verdicts(lesson)
            mission_lines.append(f"- **{cue}**: {lesson}")
        mission_lines.append("")

    (ctx_dir / "MISSION.md").write_text("\n".join(mission_lines), encoding="utf-8")

    surf = get_surface(str(state["surface"]))
    base_dir = rdir / "trees" / "base"
    if base_dir.is_dir():
        base_tree = read_tree(base_dir, surf)
        write_tree(base_tree, ctx_dir / "harness", surf)

    return ctx_dir


def _make_step(step_id: str, phase: str, subagent: str | None, kind: str) -> dict[str, Any]:
    return {
        "id": step_id,
        "phase": phase,
        "subagent": subagent,
        "kind": kind,
        "status": "pending",
    }


def _build_steps(k: int, mode: str) -> list[dict[str, Any]]:
    phase_specs = (
        ("base", "base_probe", None, "rollout"),
        ("inv", "propose_inv", "harness2-inv-editor", "session_and_rollout"),
        ("dom", "propose_dom", "harness2-dom-editor", "session_and_rollout"),
        ("compose", "compose", "harness2-composer", "session_and_rollout"),
    )
    steps: list[dict[str, Any]] = []
    if mode == "sequential":
        for t in range(k):
            for prefix, phase, subagent, kind in phase_specs:
                steps.append(_make_step(f"{prefix}_{t}", phase, subagent, kind))
    else:
        for prefix, phase, subagent, kind in phase_specs:
            for i in range(k):
                steps.append(_make_step(f"{prefix}_{i}", phase, subagent, kind))

    steps.append(_make_step("select", "select", "harness2-selector", "aux"))
    steps.append(_make_step("reflect", "reflect", None, "aux"))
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

    rid = _validate_run_id(run_id) if run_id is not None else uuid.uuid4().hex[:10]
    ws = Path(workspace)
    surf = get_surface(surface)
    runs_root = (ws / ".harness2" / "runs").resolve()
    run_dir = (runs_root / rid).resolve()
    if not run_dir.is_relative_to(runs_root):
        raise ValueError(f"run_id {rid!r} escapes runs root")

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
        "run_dir": str(run_dir),
        "surface": surface,
        "domain": domain,
        "mission": mission,
        "k": k,
        "mode": mode,
        "library_root": str(lib_path),
        "priors": [
            {
                "id": p.get("id"),
                "cue": (p.get("experience") or {}).get("cue", p.get("name", ""))
                if isinstance(p.get("experience"), dict)
                else str(p.get("name", "")),
                "lesson": (p.get("experience") or {}).get("lesson", "")
                if isinstance(p.get("experience"), dict)
                else str(p.get("experience", "")),
            }
            for p in priors
        ],
        "steps": steps,
        "candidates": {},
        "blind_map": {},
        "selected": None,
        "kept_base": False,
        "experience": None,
        "ledger": ledger.to_dict(),
    }
    with _locked_state(run_dir):
        _atomic_write_json(run_dir / "state.json", state)
    return session_status(run_dir)


def next_step(run_dir: Path | str) -> dict[str, Any]:
    """Return the next pending step and materialize its sanitized ContextTree."""
    rdir = Path(run_dir)
    with _locked_state(rdir):
        _, state = _load_state(rdir)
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

        ctx_dir = _materialize_step_context(rdir, state, step)

    payload: dict[str, Any] = {
        "run_id": state["run_id"],
        "done": False,
        "phase": step["phase"],
        "step": step,
        "context_dir": str(ctx_dir),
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
    if output:
        assert_no_grader_verdicts(output)

    rdir = Path(run_dir)
    with _locked_state(rdir):
        _, state = _load_state(rdir)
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
        if hasattr(Ledger, "from_dict"):
            ledger = Ledger.from_dict(ledger_data)
        else:
            ledger = Ledger(k=k)
            for entry in ledger_data.get("entries", []):
                kind = entry.get("kind", "")
                lbl = str(entry.get("label", ""))
                in_tok = int(entry.get("input_tokens", entry.get("tokens", 0)))
                out_tok = int(entry.get("output_tokens", 0))
                usd = float(entry.get("cost_usd", 0.0))
                note = str(entry.get("note", ""))
                if kind == "rollout":
                    ledger.rollout(lbl, tokens=in_tok + out_tok, cost_usd=usd, note=note)
                elif kind in ("propose", "repair", "select", "reflect", "session"):
                    sess_kind = "propose" if kind == "session" else kind
                    ledger.session(
                        lbl,
                        kind=sess_kind,
                        input_tokens=in_tok,
                        output_tokens=out_tok,
                        cost_usd=usd,
                        note=note,
                    )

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
                        "status": _status_from_state(state),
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
                sel_tree = (
                    read_tree(sel_dir, surf)
                    if sel_dir.is_dir()
                    else read_tree(rdir / "trees" / "base", surf)
                )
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
        status = _status_from_state(state)

    return {"ok": True, "step_id": sid, "status": status}


def _status_from_state(state: dict[str, Any]) -> dict[str, Any]:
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


def session_status(run_dir: Path | str) -> dict[str, Any]:
    """Return a concise status summary for a Harness² session."""
    _, state = _load_state(run_dir)
    return _status_from_state(state)
