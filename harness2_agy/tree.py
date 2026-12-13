"""Harness tree representation, validation, and I/O helpers."""

from __future__ import annotations

import json
import posixpath
import re
from pathlib import Path

from .surface import ANTIGRAVITY_SURFACE, SurfaceSpec

Tree = dict[str, str]

RESERVED_SCRIPTS = frozenset({"read_doc.py", "pack.py", "unpack.py"})

_ALLOWED_MANIFEST_KEYS = frozenset(
    {
        "name",
        "description",
        "logo",
        "suggestedPrompts",
        "displayName",
        "version",
        "author",
        "homepage",
        "repository",
        "disabled",
    }
)
_LOGO_EXTS = (".png", ".svg", ".jpg", ".jpeg", ".webp")
_PY_REF_RE = re.compile(r"\bpython3?\s+(?!-[mc]\b)([A-Za-z0-9_./\-]+\.py)\b")


def normalize_rel(path: str) -> str:
    """Normalize a relative POSIX path and reject traversal or absolute paths."""
    raw = path.replace("\\", "/").strip()
    if not raw or raw.startswith("/") or (len(raw) >= 2 and raw[1] == ":"):
        raise ValueError(f"Path must be relative: {path!r}")
    parts: list[str] = []
    for part in raw.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            raise ValueError(f"Path traversal is not allowed: {path!r}")
        parts.append(part)
    if not parts:
        raise ValueError(f"Empty relative path: {path!r}")
    return posixpath.join(*parts)


def is_allowed(path: str, surface: SurfaceSpec = ANTIGRAVITY_SURFACE) -> bool:
    """Return True if *path* is an allowed harness file for *surface*."""
    try:
        rel = normalize_rel(path)
    except ValueError:
        return False

    if posixpath.basename(rel) in RESERVED_SCRIPTS:
        return False

    if rel in surface.always_on:
        return True
    if surface.hooks_file and rel == surface.hooks_file:
        return True
    if surface.manifest_file and rel == surface.manifest_file:
        return True
    if surface.skill_dir and rel.startswith(f"{surface.skill_dir}/"):
        return True
    if surface.subagent_dir and rel.startswith(f"{surface.subagent_dir}/"):
        return True
    if surface.plugin_dir and rel.startswith(f"{surface.plugin_dir}/"):
        return True
    if re.fullmatch(surface.subagent_pattern, rel):
        return True
    if rel.startswith("scripts/"):
        return True
    return False


def read_tree(root: Path | str, surface: SurfaceSpec = ANTIGRAVITY_SURFACE) -> Tree:
    """Read all allowed UTF-8 files under *root* into a Tree."""
    base = Path(root)
    tree: Tree = {}
    if not base.exists():
        return tree
    for p in sorted(base.rglob("*")):
        if not p.is_file():
            continue
        if any(part in ("__pycache__", ".git", ".venv", "node_modules") for part in p.parts):
            continue
        rel = p.relative_to(base).as_posix()
        if not is_allowed(rel, surface):
            continue
        tree[rel] = p.read_text(encoding="utf-8")
    return tree


def write_tree(
    tree: Tree, root: Path | str, surface: SurfaceSpec = ANTIGRAVITY_SURFACE
) -> list[Path]:
    """Write all entries of *tree* under *root*, validating paths against *surface*."""
    base = Path(root)
    written: list[Path] = []
    for raw_path, content in sorted(tree.items()):
        rel = normalize_rel(raw_path)
        if not is_allowed(rel, surface):
            raise ValueError(f"Disallowed path for surface {surface.name!r}: {rel!r}")
        dest = base / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")
        written.append(dest)
    return written


def always_on_text(tree: Tree, surface: SurfaceSpec = ANTIGRAVITY_SURFACE) -> str:
    """Return concatenated always-on rule text in *tree* for *surface*."""
    parts = [tree[p] for p in surface.always_on if p in tree]
    return "\n".join(parts)


def always_on_bytes(tree: Tree, surface: SurfaceSpec = ANTIGRAVITY_SURFACE) -> int:
    """Return total UTF-8 byte count of always-on files in *tree*."""
    return sum(len(tree[p].encode("utf-8")) for p in surface.always_on if p in tree)


def skill_names(tree: Tree, surface: SurfaceSpec = ANTIGRAVITY_SURFACE) -> list[str]:
    """Return sorted skill names defined via SKILL.md in *tree*."""
    prefix = f"{surface.skill_dir}/"
    names: set[str] = set()
    for path in tree:
        if not path.startswith(prefix):
            continue
        rest = path[len(prefix) :]
        parts = rest.split("/")
        if len(parts) == 2 and parts[1] == "SKILL.md" and parts[0]:
            names.add(parts[0])
    return sorted(names)


def subagent_names(tree: Tree, surface: SurfaceSpec = ANTIGRAVITY_SURFACE) -> list[str]:
    """Return sorted subagent names matching *surface.subagent_pattern* in *tree*."""
    pat = re.compile(surface.subagent_pattern)
    names: set[str] = set()
    for path in tree:
        m = pat.fullmatch(path)
        if m and m.groups():
            names.add(m.group(1))
    return sorted(names)


def autotrigger(tree: Tree, surface: SurfaceSpec = ANTIGRAVITY_SURFACE) -> Tree:
    """Return a copy of *tree* ensuring all skills appear in *surface.autotrigger_file*."""
    out = dict(tree)
    target = surface.autotrigger_file
    if not target:
        return out
    skills = skill_names(out, surface)
    if not skills:
        return out
    existing = out.get(target, "")
    missing_lines: list[str] = []
    for name in skills:
        if name not in existing:
            missing_lines.append(surface.trigger_line.replace("{name}", name))
    if missing_lines:
        sep = "" if not existing or existing.endswith("\n") else "\n"
        out[target] = existing + sep + "\n".join(missing_lines) + "\n"
    return out


def _parse_frontmatter(text: str) -> dict[str, str] | None:
    """Parse simple YAML frontmatter block delimited by leading '---' lines."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return None
    data: dict[str, str] = {}
    for line in lines[1:end_idx]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if ":" not in stripped:
            continue
        key, val = stripped.split(":", 1)
        val = val.strip()
        if len(val) >= 2 and ((val[0] == val[-1] == '"') or (val[0] == val[-1] == "'")):
            val = val[1:-1]
        data[key.strip()] = val
    return data


def check_hooks(tree: Tree, surface: SurfaceSpec = ANTIGRAVITY_SURFACE) -> list[str]:
    """Validate hooks file in *tree* against *surface.hooks_schema*."""
    if not surface.hooks_file or surface.hooks_file not in tree:
        return []
    raw = tree[surface.hooks_file]
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return [f"{surface.hooks_file}: invalid JSON ({exc})"]

    if not isinstance(data, dict):
        return [f"{surface.hooks_file}: top-level value must be a JSON object"]

    errs: list[str] = []
    if surface.hooks_schema == "antigravity":
        for hook_name, cfg in data.items():
            if not isinstance(hook_name, str) or not hook_name.strip():
                errs.append(f"{surface.hooks_file}: hook name must be a non-empty string")
                continue
            if isinstance(cfg, dict):
                events = cfg.get("events")
                event = cfg.get("event")
                if events is not None:
                    if not isinstance(events, list) or not events:
                        errs.append(
                            f"{surface.hooks_file}: hook {hook_name!r} 'events' must be a non-empty list"
                        )
                    else:
                        for ev in events:
                            if not isinstance(ev, str) or (
                                surface.hook_events and ev not in surface.hook_events
                            ):
                                errs.append(
                                    f"{surface.hooks_file}: hook {hook_name!r} has unknown event {ev!r}"
                                )
                elif event is not None:
                    if not isinstance(event, str) or (
                        surface.hook_events and event not in surface.hook_events
                    ):
                        errs.append(
                            f"{surface.hooks_file}: hook {hook_name!r} has unknown event {event!r}"
                        )
                elif cfg:
                    for ev, entries in cfg.items():
                        if not isinstance(ev, str) or (
                            surface.hook_events and ev not in surface.hook_events
                        ):
                            errs.append(
                                f"{surface.hooks_file}: hook {hook_name!r} has unknown event {ev!r}"
                            )
                        if not isinstance(entries, list):
                            errs.append(
                                f"{surface.hooks_file}: hook {hook_name!r} event {ev!r} must map to a list"
                            )
                else:
                    errs.append(
                        f"{surface.hooks_file}: hook {hook_name!r} must not be empty"
                    )
            elif isinstance(cfg, list):
                if not cfg:
                    errs.append(
                        f"{surface.hooks_file}: hook {hook_name!r} event list must not be empty"
                    )
                for ev in cfg:
                    if not isinstance(ev, str) or (
                        surface.hook_events and ev not in surface.hook_events
                    ):
                        errs.append(
                            f"{surface.hooks_file}: hook {hook_name!r} has unknown event {ev!r}"
                        )
            else:
                errs.append(
                    f"{surface.hooks_file}: hook {hook_name!r} must be an object or event list"
                )
    elif surface.hooks_schema == "codex":
        hooks_obj = data.get("hooks")
        if not isinstance(hooks_obj, dict):
            errs.append(f"{surface.hooks_file}: codex schema requires top-level 'hooks' object")
        else:
            for ev, entries in hooks_obj.items():
                if surface.hook_events and ev not in surface.hook_events:
                    errs.append(f"{surface.hooks_file}: unknown event {ev!r}")
                if not isinstance(entries, list):
                    errs.append(f"{surface.hooks_file}: event {ev!r} must map to a list")
    return errs


def check_manifest(tree: Tree, surface: SurfaceSpec = ANTIGRAVITY_SURFACE) -> list[str]:
    """Validate plugin manifest (e.g. plugin.json) against strict Antigravity schema."""
    if not surface.manifest_file or surface.manifest_file not in tree:
        return []
    raw = tree[surface.manifest_file]
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return [f"{surface.manifest_file}: invalid JSON ({exc})"]

    if not isinstance(data, dict):
        return [f"{surface.manifest_file}: top-level value must be a JSON object"]

    errs: list[str] = []
    extra = sorted(set(data.keys()) - _ALLOWED_MANIFEST_KEYS)
    if extra:
        errs.append(f"{surface.manifest_file}: unsupported keys {extra}")

    for req in ("name", "description"):
        val = data.get(req)
        if not isinstance(val, str) or not val.strip():
            errs.append(f"{surface.manifest_file}: {req!r} must be a non-empty string")

    if "logo" in data:
        logo = data["logo"]
        if not isinstance(logo, str) or not logo.strip():
            errs.append(f"{surface.manifest_file}: 'logo' must be a non-empty string")
        else:
            if logo.startswith("/") or "://" in logo or ".." in logo.split("/"):
                errs.append(f"{surface.manifest_file}: 'logo' must be a relative path ({logo!r})")
            if not logo.lower().endswith(_LOGO_EXTS):
                errs.append(
                    f"{surface.manifest_file}: 'logo' must end with one of {_LOGO_EXTS}"
                )

    if "suggestedPrompts" in data:
        prompts = data["suggestedPrompts"]
        if not isinstance(prompts, list) or len(prompts) > 3:
            errs.append(
                f"{surface.manifest_file}: 'suggestedPrompts' must be a list of at most 3 strings"
            )
        elif any(not isinstance(p, str) or not p.strip() for p in prompts):
            errs.append(
                f"{surface.manifest_file}: 'suggestedPrompts' items must be non-empty strings"
            )

    if "disabled" in data and not isinstance(data["disabled"], bool):
        errs.append(f"{surface.manifest_file}: 'disabled' must be a boolean")

    return errs


def validate(tree: Tree, surface: SurfaceSpec = ANTIGRAVITY_SURFACE) -> dict[str, object]:
    """Validate *tree* against *surface* invariants and return a census dictionary."""
    errs: list[str] = []

    for path in sorted(tree):
        if not is_allowed(path, surface):
            errs.append(f"disallowed path: {path}")

    ao_bytes = always_on_bytes(tree, surface)
    ao_text = always_on_text(tree, surface)
    if surface.reject_empty_always_on and not ao_text.strip():
        errs.append(f"always-on content ({', '.join(surface.always_on)}) must be non-empty")
    if surface.always_on_max is not None and ao_bytes > surface.always_on_max:
        errs.append(
            f"always-on bytes {ao_bytes} exceeds cap {surface.always_on_max}"
        )

    skills = skill_names(tree, surface)
    for name in skills:
        skill_path = f"{surface.skill_dir}/{name}/SKILL.md"
        fm = _parse_frontmatter(tree[skill_path])
        if fm is None:
            errs.append(f"{skill_path}: missing YAML frontmatter")
            continue
        if not fm.get("name"):
            errs.append(f"{skill_path}: frontmatter missing 'name'")
        elif surface.skill_name_rule == "must_match" and fm["name"] != name:
            errs.append(
                f"{skill_path}: frontmatter name {fm['name']!r} != directory {name!r}"
            )
        if not fm.get("description"):
            errs.append(f"{skill_path}: frontmatter missing 'description'")
        if surface.autotrigger_file:
            trigger_body = tree.get(surface.autotrigger_file, "")
            if name not in trigger_body:
                errs.append(
                    f"{surface.autotrigger_file}: missing verbatim trigger for skill {name!r}"
                )

    subagents = subagent_names(tree, surface)
    sub_pat = re.compile(surface.subagent_pattern)
    for path, content in sorted(tree.items()):
        if not sub_pat.fullmatch(path):
            continue
        if path.endswith(".md"):
            fm = _parse_frontmatter(content)
            if fm is None:
                errs.append(f"{path}: missing YAML frontmatter")
                continue
            if not fm.get("name"):
                errs.append(f"{path}: frontmatter missing 'name'")
            if not fm.get("description"):
                errs.append(f"{path}: frontmatter missing 'description'")
            if surface.subagent_requires_mode and not fm.get("mode"):
                errs.append(f"{path}: frontmatter missing 'mode'")
        elif not content.strip():
            errs.append(f"{path}: subagent file must not be empty")

    py_files = [p for p in sorted(tree) if p.endswith(".py")]
    if surface.compile_skill_scripts:
        for py_path in py_files:
            try:
                compile(tree[py_path], py_path, "exec")
            except SyntaxError as exc:
                errs.append(f"{py_path}: syntax error at line {exc.lineno}: {exc.msg}")

    errs.extend(check_hooks(tree, surface))
    errs.extend(check_manifest(tree, surface))

    for path, content in sorted(tree.items()):
        for match in _PY_REF_RE.finditer(content):
            ref = match.group(1)
            if ref.startswith("./"):
                ref = ref[2:]
            if ref not in tree:
                errs.append(f"{path}: references missing python script {ref!r}")

    if errs:
        raise ValueError(" | ".join(errs))

    return {
        "surface": surface.name,
        "files": len(tree),
        "always_on_bytes": ao_bytes,
        "skills": skills,
        "subagents": subagents,
        "scripts": py_files,
        "has_hooks": bool(surface.hooks_file and surface.hooks_file in tree),
        "has_manifest": bool(surface.manifest_file and surface.manifest_file in tree),
    }


def diff_summary(before: Tree, after: Tree) -> str:
    """Return a concise summary of added, removed, and modified files between two trees."""
    before_keys = set(before)
    after_keys = set(after)
    added = sorted(after_keys - before_keys)
    removed = sorted(before_keys - after_keys)
    modified = sorted(k for k in (before_keys & after_keys) if before[k] != after[k])
    lines: list[str] = []
    if added:
        lines.append("Added: " + ", ".join(added))
    if removed:
        lines.append("Removed: " + ", ".join(removed))
    if modified:
        parts = []
        for k in modified:
            delta = len(after[k].encode("utf-8")) - len(before[k].encode("utf-8"))
            sign = "+" if delta >= 0 else ""
            parts.append(f"{k} ({sign}{delta}B)")
        lines.append("Modified: " + ", ".join(parts))
    return "\n".join(lines) if lines else "No changes."


def diversity(trees: list[Tree], surface: SurfaceSpec = ANTIGRAVITY_SURFACE) -> dict[str, object]:
    """Compute structural diversity statistics across a list of candidate trees."""
    if not trees:
        return {"count": 0, "unique_trees": 0, "mean_jaccard_distance": 0.0}

    canonical = [
        tuple((k, tree[k]) for k in sorted(tree))
        for tree in trees
    ]
    unique_count = len(set(canonical))
    skill_sets = {tuple(skill_names(t, surface)) for t in trees}

    if len(trees) < 2:
        mean_dist = 0.0
    else:
        dists: list[float] = []
        for i in range(len(trees)):
            a = set(trees[i])
            for j in range(i + 1, len(trees)):
                b = set(trees[j])
                union = a | b
                dists.append(1.0 - (len(a & b) / len(union)) if union else 0.0)
        mean_dist = sum(dists) / len(dists)

    return {
        "count": len(trees),
        "unique_trees": unique_count,
        "unique_skill_sets": len(skill_sets),
        "mean_jaccard_distance": round(mean_dist, 4),
    }
