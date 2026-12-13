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
_MANIFEST_STR_KEYS = frozenset({"displayName", "version", "homepage"})
_MANIFEST_STR_OR_DICT_KEYS = frozenset({"author", "repository"})
_LOGO_EXTS = (".png", ".svg", ".jpg", ".jpeg", ".webp")
_IGNORED_DIRS = frozenset({"__pycache__", ".git", ".venv", "node_modules"})
_MATCHER_EVENTS = frozenset({"PreToolUse", "PostToolUse"})
_SIMPLE_EVENTS = frozenset({"SessionStart", "PreInvocation", "PostInvocation", "Stop"})
_BLOCK_INDICATORS = frozenset({"|", "|-", "|+", ">", ">-", ">+"})
_PY_REF_RE = re.compile(
    r"\bpython3?(?:\s+-[A-Za-z]+)*\s+([A-Za-z0-9_./\\\-]+\.py)\b"
)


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


def _normalize_tree(tree: Tree) -> Tree:
    out: Tree = {}
    for raw_path, content in tree.items():
        rel = normalize_rel(raw_path)
        if rel in out:
            raise ValueError(f"Duplicate normalized path in tree: {rel!r}")
        out[rel] = content
    return out


def _skill_trigger_re(name: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![A-Za-z0-9_-]){re.escape(name)}(?![A-Za-z0-9_-])")


def is_allowed(path: str, surface: SurfaceSpec = ANTIGRAVITY_SURFACE) -> bool:
    """Return True if *path* is an allowed harness file for *surface*."""
    try:
        rel = normalize_rel(path)
    except ValueError:
        return False

    if posixpath.basename(rel) in RESERVED_SCRIPTS:
        return False

    if rel in surface.always_on or rel in surface.stubs:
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
    return rel.startswith("scripts/")


def read_tree(root: Path | str, surface: SurfaceSpec = ANTIGRAVITY_SURFACE) -> Tree:
    """Read all allowed UTF-8 files under *root* into a Tree."""
    base = Path(root)
    tree: Tree = {}
    if not base.exists():
        return tree
    for p in sorted(base.rglob("*")):
        if not p.is_file():
            continue
        rel_parts = p.relative_to(base).parts
        if any(part in _IGNORED_DIRS for part in rel_parts):
            continue
        rel = p.relative_to(base).as_posix()
        if not is_allowed(rel, surface):
            continue
        try:
            tree[rel] = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
    return tree


def write_tree(
    tree: Tree, root: Path | str, surface: SurfaceSpec = ANTIGRAVITY_SURFACE
) -> list[Path]:
    """Write all entries of *tree* under *root*, validating paths against *surface*."""
    norm = _normalize_tree(tree)
    base = Path(root)
    written: list[Path] = []
    for rel, content in sorted(norm.items()):
        if not is_allowed(rel, surface):
            raise ValueError(f"Disallowed path for surface {surface.name!r}: {rel!r}")
        dest = base / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")
        written.append(dest)
    return written


def always_on_text(tree: Tree, surface: SurfaceSpec = ANTIGRAVITY_SURFACE) -> str:
    """Return concatenated always-on rule text in *tree* for *surface*."""
    norm = _normalize_tree(tree)
    parts = [norm[p] for p in surface.always_on if p in norm]
    return "\n".join(parts)


def always_on_bytes(tree: Tree, surface: SurfaceSpec = ANTIGRAVITY_SURFACE) -> int:
    """Return total UTF-8 byte count of always-on files in *tree*."""
    norm = _normalize_tree(tree)
    return sum(len(norm[p].encode("utf-8")) for p in surface.always_on if p in norm)


def skill_names(tree: Tree, surface: SurfaceSpec = ANTIGRAVITY_SURFACE) -> list[str]:
    """Return sorted skill names defined via SKILL.md in *tree*."""
    norm = _normalize_tree(tree)
    prefix = f"{surface.skill_dir}/"
    names: set[str] = set()
    for path in norm:
        if not path.startswith(prefix):
            continue
        rest = path[len(prefix) :]
        parts = rest.split("/")
        if len(parts) == 2 and parts[1] == "SKILL.md" and parts[0]:
            names.add(parts[0])
    return sorted(names)


def subagent_names(tree: Tree, surface: SurfaceSpec = ANTIGRAVITY_SURFACE) -> list[str]:
    """Return sorted subagent names matching *surface.subagent_pattern* in *tree*."""
    norm = _normalize_tree(tree)
    pat = re.compile(surface.subagent_pattern)
    names: set[str] = set()
    for path in norm:
        m = pat.fullmatch(path)
        if m and m.groups():
            names.add(m.group(1))
    return sorted(names)


def autotrigger(tree: Tree, surface: SurfaceSpec = ANTIGRAVITY_SURFACE) -> Tree:
    """Return a copy of *tree* ensuring skills appear in *surface.autotrigger_file* within cap."""
    out = _normalize_tree(tree)
    target = surface.autotrigger_file
    if not target:
        return out
    skills = skill_names(out, surface)
    if not skills:
        return out
    existing = out.get(target, "")
    other_ao_bytes = sum(
        len(out[p].encode("utf-8"))
        for p in surface.always_on
        if p in out and p != target
    )

    current_body = existing
    for name in skills:
        if _skill_trigger_re(name).search(current_body):
            continue
        line = surface.trigger_line.replace("{name}", name)
        sep = "" if not current_body or current_body.endswith("\n") else "\n"
        candidate = current_body + sep + line + "\n"
        if (
            surface.always_on_max is not None
            and other_ao_bytes + len(candidate.encode("utf-8")) > surface.always_on_max
        ):
            continue
        current_body = candidate

    if current_body != existing:
        out[target] = current_body
    return out


def _strip_quotes(val: str) -> str:
    if len(val) >= 2 and ((val[0] == val[-1] == '"') or (val[0] == val[-1] == "'")):
        return val[1:-1]
    return val


def _finalize_block(indicator: str, lines: list[str], key: str) -> str:
    non_empty = [ln for ln in lines if ln.strip()]
    if not non_empty:
        raise ValueError(f"Empty block scalar for frontmatter key {key!r}")
    min_indent = min(len(ln) - len(ln.lstrip(" ")) for ln in non_empty)
    dedented = [ln[min_indent:] if len(ln) >= min_indent else "" for ln in lines]

    if indicator.startswith("|"):
        text = "\n".join(dedented)
    else:
        paragraphs: list[str] = []
        buf: list[str] = []
        for ln in dedented:
            if not ln.strip():
                if buf:
                    paragraphs.append(" ".join(buf))
                    buf = []
                paragraphs.append("")
            else:
                buf.append(ln.strip())
        if buf:
            paragraphs.append(" ".join(buf))
        text = "\n".join(paragraphs)

    if indicator.endswith("-"):
        return text.rstrip("\n")
    if indicator.endswith("+"):
        return text
    return text.rstrip("\n") + "\n" if text.endswith("\n") else text


def _parse_frontmatter(text: str) -> dict[str, str] | None:
    """Parse YAML frontmatter block including multiline folded/literal scalars."""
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
    fm_lines = lines[1:end_idx]
    i = 0
    last_key: str | None = None
    while i < len(fm_lines):
        line = fm_lines[i]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        if line[0].isspace():
            if last_key is not None:
                prev = data[last_key]
                data[last_key] = f"{prev} {stripped}".strip() if prev else stripped
            i += 1
            continue
        if ":" not in line:
            i += 1
            continue
        key_raw, val_raw = line.split(":", 1)
        key = key_raw.strip()
        val = val_raw.strip()
        if val in _BLOCK_INDICATORS:
            block_lines: list[str] = []
            j = i + 1
            while j < len(fm_lines):
                nxt = fm_lines[j]
                if not nxt.strip():
                    block_lines.append("")
                    j += 1
                    continue
                if nxt[0].isspace():
                    block_lines.append(nxt)
                    j += 1
                    continue
                break
            data[key] = _finalize_block(val, block_lines, key)
            last_key = key
            i = j
            continue
        data[key] = _strip_quotes(val)
        last_key = key
        i += 1
    return data


def _validate_handler(
    handler: object, ctx: str, errs: list[str]
) -> None:
    if not isinstance(handler, dict):
        errs.append(f"{ctx}: handler must be an object")
        return
    htype = handler.get("type")
    if htype is not None and htype != "command":
        errs.append(f"{ctx}: handler 'type' must be 'command' when provided, got {htype!r}")
    cmd = handler.get("command")
    if not isinstance(cmd, str) or not cmd.strip():
        errs.append(f"{ctx}: handler 'command' must be a non-empty string")
    if "timeout" in handler:
        to = handler["timeout"]
        if isinstance(to, bool) or not isinstance(to, (int, float)) or to <= 0:
            errs.append(f"{ctx}: handler 'timeout' must be a positive number")


def check_hooks(tree: Tree, surface: SurfaceSpec = ANTIGRAVITY_SURFACE) -> list[str]:
    """Validate hooks file in *tree* against *surface.hooks_schema*."""
    norm = _normalize_tree(tree)
    if not surface.hooks_file or surface.hooks_file not in norm:
        return []
    raw = norm[surface.hooks_file]
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return [f"{surface.hooks_file}: invalid JSON ({exc})"]

    if not isinstance(data, dict):
        return [f"{surface.hooks_file}: top-level value must be a JSON object"]

    errs: list[str] = []
    if surface.hooks_schema == "antigravity":
        allowed_keys = {"enabled"} | set(surface.hook_events)
        for hook_name, cfg in data.items():
            if not isinstance(hook_name, str) or not hook_name.strip():
                errs.append(f"{surface.hooks_file}: hook name must be a non-empty string")
                continue
            if not isinstance(cfg, dict) or not cfg:
                errs.append(
                    f"{surface.hooks_file}: hook {hook_name!r} must be a non-empty JSON object"
                )
                continue
            extra = sorted(set(cfg.keys()) - allowed_keys)
            if extra:
                errs.append(
                    f"{surface.hooks_file}: hook {hook_name!r} has unsupported keys {extra}"
                )
            if "enabled" in cfg and not isinstance(cfg["enabled"], bool):
                errs.append(
                    f"{surface.hooks_file}: hook {hook_name!r} 'enabled' must be a boolean"
                )
            has_event = False
            for ev in sorted(set(cfg.keys()) & set(surface.hook_events)):
                has_event = True
                entries = cfg[ev]
                if not isinstance(entries, list):
                    errs.append(
                        f"{surface.hooks_file}: hook {hook_name!r} event {ev!r} must be a list"
                    )
                    continue
                if ev in _MATCHER_EVENTS:
                    for idx, grp in enumerate(entries):
                        gctx = f"{surface.hooks_file}:{hook_name}.{ev}[{idx}]"
                        if not isinstance(grp, dict):
                            errs.append(f"{gctx}: matcher group must be an object")
                            continue
                        if not isinstance(grp.get("matcher"), str):
                            errs.append(f"{gctx}: 'matcher' must be a string")
                        hooks_list = grp.get("hooks")
                        if not isinstance(hooks_list, list) or not hooks_list:
                            errs.append(f"{gctx}: 'hooks' must be a non-empty list")
                            continue
                        for h_idx, handler in enumerate(hooks_list):
                            _validate_handler(handler, f"{gctx}.hooks[{h_idx}]", errs)
                elif ev in _SIMPLE_EVENTS:
                    for h_idx, handler in enumerate(entries):
                        _validate_handler(
                            handler, f"{surface.hooks_file}:{hook_name}.{ev}[{h_idx}]", errs
                        )
            if not has_event:
                errs.append(
                    f"{surface.hooks_file}: hook {hook_name!r} must configure at least one event"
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
    norm = _normalize_tree(tree)
    if not surface.manifest_file or surface.manifest_file not in norm:
        return []
    raw = norm[surface.manifest_file]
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

    for skey in sorted(_MANIFEST_STR_KEYS):
        if skey in data:
            val = data[skey]
            if not isinstance(val, str) or not val.strip():
                errs.append(f"{surface.manifest_file}: {skey!r} must be a non-empty string")

    for okey in sorted(_MANIFEST_STR_OR_DICT_KEYS):
        if okey in data:
            val = data[okey]
            ok_str = isinstance(val, str) and bool(val.strip())
            ok_dict = isinstance(val, dict) and bool(val)
            if not (ok_str or ok_dict):
                errs.append(
                    f"{surface.manifest_file}: {okey!r} must be a non-empty string or object"
                )

    if "logo" in data:
        logo = data["logo"]
        if not isinstance(logo, str) or not logo.strip():
            errs.append(f"{surface.manifest_file}: 'logo' must be a non-empty string")
        else:
            if (
                logo.startswith("/")
                or "\\" in logo
                or ":" in logo
                or "://" in logo
                or ".." in logo.replace("\\", "/").split("/")
            ):
                errs.append(f"{surface.manifest_file}: 'logo' must be a relative POSIX path ({logo!r})")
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


def _check_script_refs(tree: Tree) -> list[str]:
    errs: list[str] = []
    for path, content in sorted(tree.items()):
        for match in _PY_REF_RE.finditer(content):
            raw_ref = match.group(1).replace("\\", "/")
            try:
                ref = normalize_rel(raw_ref)
            except ValueError:
                errs.append(f"{path}: invalid python script reference {raw_ref!r}")
                continue
            if posixpath.basename(ref) in RESERVED_SCRIPTS:
                continue
            if ref not in tree:
                errs.append(f"{path}: references missing python script {ref!r}")
    return errs


def validate(tree: Tree, surface: SurfaceSpec = ANTIGRAVITY_SURFACE) -> dict[str, object]:
    """Validate *tree* against *surface* invariants and return a census dictionary."""
    norm = _normalize_tree(tree)
    errs: list[str] = []

    for path in sorted(norm):
        if not is_allowed(path, surface):
            errs.append(f"disallowed path: {path}")

    for stub in surface.stubs:
        if stub not in norm:
            errs.append(f"missing required stub: {stub}")

    ao_bytes = always_on_bytes(norm, surface)
    ao_text = always_on_text(norm, surface)
    if surface.reject_empty_always_on and not ao_text.strip():
        errs.append(f"always-on content ({', '.join(surface.always_on)}) must be non-empty")
    if surface.always_on_max is not None and ao_bytes > surface.always_on_max:
        reason = f" ({surface.always_on_cap_reason})" if surface.always_on_cap_reason else ""
        errs.append(f"always-on bytes {ao_bytes} exceeds cap {surface.always_on_max}{reason}")

    skills = skill_names(norm, surface)
    for name in skills:
        skill_path = f"{surface.skill_dir}/{name}/SKILL.md"
        try:
            fm = _parse_frontmatter(norm[skill_path])
        except ValueError as exc:
            errs.append(f"{skill_path}: {exc}")
            continue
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
            trigger_body = norm.get(surface.autotrigger_file, "")
            if not _skill_trigger_re(name).search(trigger_body):
                hint = f" ({surface.trigger_hint})" if surface.trigger_hint else ""
                errs.append(
                    f"{surface.autotrigger_file}: missing verbatim trigger for skill {name!r}{hint}"
                )

    subagents = subagent_names(norm, surface)
    sub_pat = re.compile(surface.subagent_pattern)
    for path, content in sorted(norm.items()):
        m = sub_pat.fullmatch(path)
        if not m:
            continue
        stem = m.group(1) if m.groups() else ""
        if path.endswith(".md"):
            try:
                fm = _parse_frontmatter(content)
            except ValueError as exc:
                errs.append(f"{path}: {exc}")
                continue
            if fm is None:
                errs.append(f"{path}: missing YAML frontmatter")
                continue
            if not fm.get("name"):
                errs.append(f"{path}: frontmatter missing 'name'")
            elif surface.name == "antigravity" and stem and fm["name"] != stem:
                errs.append(f"{path}: frontmatter name {fm['name']!r} != stem {stem!r}")
            if not fm.get("description"):
                errs.append(f"{path}: frontmatter missing 'description'")
            if surface.subagent_requires_mode and not fm.get("mode"):
                errs.append(f"{path}: frontmatter missing 'mode'")
        elif not content.strip():
            errs.append(f"{path}: subagent file must not be empty")

    py_files = [p for p in sorted(norm) if p.endswith(".py")]
    if surface.compile_skill_scripts:
        for py_path in py_files:
            try:
                compile(norm[py_path], py_path, "exec")
            except SyntaxError as exc:
                errs.append(f"{py_path}: syntax error at line {exc.lineno}: {exc.msg}")

    errs.extend(check_hooks(norm, surface))
    errs.extend(check_manifest(norm, surface))
    errs.extend(_check_script_refs(norm))

    if errs:
        raise ValueError(" | ".join(errs))

    return {
        "surface": surface.name,
        "files": len(norm),
        "always_on_bytes": ao_bytes,
        "skills": skills,
        "subagents": subagents,
        "scripts": py_files,
        "has_hooks": bool(surface.hooks_file and surface.hooks_file in norm),
        "has_manifest": bool(surface.manifest_file and surface.manifest_file in norm),
    }


def diff_summary(before: Tree, after: Tree) -> str:
    """Return a concise summary of added, removed, and modified files between two trees."""
    b_norm = _normalize_tree(before)
    a_norm = _normalize_tree(after)
    before_keys = set(b_norm)
    after_keys = set(a_norm)
    added = sorted(after_keys - before_keys)
    removed = sorted(before_keys - after_keys)
    modified = sorted(k for k in (before_keys & after_keys) if b_norm[k] != a_norm[k])
    lines: list[str] = []
    if added:
        lines.append("Added: " + ", ".join(added))
    if removed:
        lines.append("Removed: " + ", ".join(removed))
    if modified:
        parts = []
        for k in modified:
            delta = len(a_norm[k].encode("utf-8")) - len(b_norm[k].encode("utf-8"))
            sign = "+" if delta >= 0 else ""
            parts.append(f"{k} ({sign}{delta}B)")
        lines.append("Modified: " + ", ".join(parts))
    return "\n".join(lines) if lines else "No changes."


def diversity(trees: list[Tree], surface: SurfaceSpec = ANTIGRAVITY_SURFACE) -> dict[str, object]:
    """Compute structural diversity statistics across a list of candidate trees."""
    if not trees:
        return {"count": 0, "unique_trees": 0, "mean_jaccard_distance": 0.0}

    norm_trees = [_normalize_tree(t) for t in trees]
    canonical = [tuple((k, t[k]) for k in sorted(t)) for t in norm_trees]
    unique_count = len(set(canonical))
    skill_sets = {tuple(skill_names(t, surface)) for t in norm_trees}

    if len(norm_trees) < 2:
        mean_dist = 0.0
    else:
        dists: list[float] = []
        for i in range(len(norm_trees)):
            a = set(norm_trees[i])
            for j in range(i + 1, len(norm_trees)):
                b = set(norm_trees[j])
                union = a | b
                dists.append(1.0 - (len(a & b) / len(union)) if union else 0.0)
        mean_dist = sum(dists) / len(dists)

    return {
        "count": len(norm_trees),
        "unique_trees": unique_count,
        "unique_skill_sets": len(skill_sets),
        "mean_jaccard_distance": round(mean_dist, 4),
    }
