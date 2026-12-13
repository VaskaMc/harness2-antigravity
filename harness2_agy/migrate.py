"""Cross-surface harness migration between Antigravity, OpenCode, and Codex."""

from __future__ import annotations

import json
import posixpath
import re
import tomllib
from pathlib import Path

from .library import slug
from .surface import SurfaceSpec, get_surface
from .tree import (
    RESERVED_SCRIPTS,
    Tree,
    _parse_frontmatter,
    autotrigger,
    normalize_rel,
    read_tree,
    validate,
    write_tree,
)

_LEGACY_ALWAYS_ON = (
    "systemprompt.md",
    "guardrails.md",
    "LongTermMEMORY.md",
    "tool_descriptions/tool_guidance.md",
)
_MATCHER_EVENTS = frozenset({"PreToolUse", "PostToolUse"})
_FM_SPLIT_RE = re.compile(r"^---\s*\r?\n.*?\r?\n---\s*\r?\n?", re.DOTALL)


def _split_frontmatter_body(text: str) -> tuple[dict[str, str], str]:
    fm = _parse_frontmatter(text) or {}
    body = _FM_SPLIT_RE.sub("", text, count=1).lstrip("\r\n")
    return fm, body


def _format_md_frontmatter(fm: dict[str, str], body: str) -> str:
    lines = ["---"]
    for k, v in fm.items():
        safe_v = str(v).replace('"', '\\"').replace("\n", " ").strip()
        lines.append(f'{k}: "{safe_v}"')
    lines.append("---")
    if body.strip():
        lines.append("")
        lines.append(body.rstrip())
    return "\n".join(lines) + "\n"


def _normalize_skill_md(content: str, skill_name: str) -> str:
    fm, body = _split_frontmatter_body(content)
    fm["name"] = skill_name
    if not fm.get("description"):
        fm["description"] = f"Workflow skill for {skill_name}."
    return _format_md_frontmatter(fm, body)


def _convert_subagent(
    stem: str,
    content: str,
    *,
    is_toml: bool,
    dst_surface: SurfaceSpec,
) -> tuple[str, str]:
    if is_toml:
        parsed = tomllib.loads(content)
        name = str(parsed.get("name") or stem)
        desc = str(parsed.get("description") or f"Subagent {stem}.")
        body = str(parsed.get("developer_instructions") or parsed.get("instructions") or "").strip()
    else:
        fm, body = _split_frontmatter_body(content)
        name = stem
        desc = fm.get("description") or f"Subagent {stem}."

    if dst_surface.name == "codex":
        dest_path = f"{dst_surface.subagent_dir}/{stem}.toml"
        esc_name = name.replace('"', '\\"')
        esc_desc = desc.replace('"', '\\"')
        esc_body = body.replace('"""', '\\"\\"\\"')
        toml_text = (
            f'name = "{esc_name}"\n'
            f'description = "{esc_desc}"\n'
            f'developer_instructions = """\n{esc_body}\n"""\n'
        )
        return dest_path, toml_text

    dest_path = f"{dst_surface.subagent_dir}/{stem}.md"
    out_fm: dict[str, str] = {"name": stem, "description": desc}
    if dst_surface.subagent_requires_mode:
        out_fm["mode"] = "subagent"
    return dest_path, _format_md_frontmatter(out_fm, body)


def _normalize_handler(entry: object) -> dict[str, object] | None:
    if isinstance(entry, dict) and isinstance(entry.get("command"), str) and entry["command"].strip():
        out: dict[str, object] = {
            "type": str(entry.get("type") or "command"),
            "command": entry["command"],
        }
        if "timeout" in entry:
            out["timeout"] = entry["timeout"]
        return out
    return None


def _convert_hooks(
    raw_hooks: str,
    *,
    src_surface: SurfaceSpec,
    dst_surface: SurfaceSpec,
    warnings: list[str],
) -> str | None:
    if not dst_surface.hooks_file:
        warnings.append(f"Target surface {dst_surface.name!r} does not support hooks; skipped.")
        return None
    try:
        data = json.loads(raw_hooks)
    except json.JSONDecodeError as exc:
        warnings.append(f"Could not parse source hooks JSON ({exc}); skipped.")
        return None
    if not isinstance(data, dict):
        warnings.append("Source hooks JSON is not an object; skipped.")
        return None

    if src_surface.hooks_schema == "codex" and dst_surface.hooks_schema == "antigravity":
        src_events = data.get("hooks", {})
        if not isinstance(src_events, dict):
            return None
        hook_obj: dict[str, object] = {}
        for ev, entries in src_events.items():
            if ev not in dst_surface.hook_events:
                warnings.append(f"Dropped unsupported Antigravity hook event {ev!r}.")
                continue
            if not isinstance(entries, list):
                continue
            if ev in _MATCHER_EVENTS:
                groups: list[dict[str, object]] = []
                for item in entries:
                    if isinstance(item, dict) and isinstance(item.get("hooks"), list):
                        norm_hs = [h for h in (_normalize_handler(x) for x in item["hooks"]) if h]
                        if norm_hs:
                            groups.append(
                                {"matcher": str(item.get("matcher", "*")), "hooks": norm_hs}
                            )
                    else:
                        h = _normalize_handler(item)
                        if h:
                            groups.append({"matcher": "*", "hooks": [h]})
                if groups:
                    hook_obj[ev] = groups
            else:
                norm_hs = [h for h in (_normalize_handler(x) for x in entries) if h]
                if norm_hs:
                    hook_obj[ev] = norm_hs
        return json.dumps({"migrated-hooks": hook_obj}, indent=2) + "\n" if hook_obj else None

    if src_surface.hooks_schema == "antigravity" and dst_surface.hooks_schema == "codex":
        codex_hooks: dict[str, list[object]] = {}
        for cfg in data.values():
            if not isinstance(cfg, dict):
                continue
            for ev, entries in cfg.items():
                if ev == "enabled":
                    continue
                if ev not in dst_surface.hook_events:
                    warnings.append(f"Dropped unsupported Codex hook event {ev!r}.")
                    continue
                if isinstance(entries, list):
                    codex_hooks.setdefault(ev, []).extend(entries)
        return json.dumps({"hooks": codex_hooks}, indent=2) + "\n" if codex_hooks else None

    return raw_hooks


def convert_tree(
    tree: Tree,
    *,
    src_surface: SurfaceSpec,
    dst_surface: SurfaceSpec,
    plugin_name: str = "converted-harness",
) -> tuple[Tree, list[str]]:
    """Convert a harness *tree* from *src_surface* to *dst_surface* and validate."""
    norm = {normalize_rel(k): v for k, v in tree.items()}
    converted: Tree = {}
    warnings: list[str] = []

    ao_sources = list(src_surface.always_on) + [
        p for p in _LEGACY_ALWAYS_ON if p not in src_surface.always_on
    ]
    ao_parts = [norm[p].strip() for p in ao_sources if p in norm and norm[p].strip()]
    ao_body = "\n\n".join(ao_parts) if ao_parts else f"# {plugin_name}\n"
    if not ao_body.endswith("\n"):
        ao_body += "\n"

    dst_ao = dst_surface.always_on[0]
    if dst_surface.always_on_max is not None:
        reserve = 512
        max_body = max(128, dst_surface.always_on_max - reserve)
        encoded = ao_body.encode("utf-8")
        if len(encoded) > max_body:
            ao_body = encoded[:max_body].decode("utf-8", errors="ignore").rstrip() + "\n"
            warnings.append(
                f"Always-on text truncated to fit {dst_surface.name} {dst_surface.always_on_max}B cap."
            )
    converted[dst_ao] = ao_body

    src_skill_prefix = f"{src_surface.skill_dir}/"
    dst_skill_prefix = f"{dst_surface.skill_dir}/"
    sub_pat = re.compile(src_surface.subagent_pattern)

    for path, content in sorted(norm.items()):
        if path in ao_sources:
            continue
        if path.startswith(src_skill_prefix):
            rest = path[len(src_skill_prefix) :]
            parts = rest.split("/")
            skill_name = parts[0]
            dst_path = f"{dst_skill_prefix}{rest}"
            if len(parts) == 2 and parts[1] == "SKILL.md":
                converted[dst_path] = _normalize_skill_md(content, skill_name)
            else:
                converted[dst_path] = content
            continue

        m = sub_pat.fullmatch(path)
        if m and m.groups():
            stem = m.group(1)
            dst_path, dst_content = _convert_subagent(
                stem, content, is_toml=path.endswith(".toml"), dst_surface=dst_surface
            )
            converted[dst_path] = dst_content
            continue

        if path.startswith("scripts/") and posixpath.basename(path) not in RESERVED_SCRIPTS:
            converted[path] = content
            continue

        if src_surface.hooks_file and path == src_surface.hooks_file:
            hk = _convert_hooks(
                content, src_surface=src_surface, dst_surface=dst_surface, warnings=warnings
            )
            if hk is not None and dst_surface.hooks_file:
                converted[dst_surface.hooks_file] = hk
            continue

        if src_surface.manifest_file and path == src_surface.manifest_file:
            if dst_surface.manifest_file:
                converted[dst_surface.manifest_file] = content
            continue

    if dst_surface.manifest_file and dst_surface.manifest_file not in converted:
        converted[dst_surface.manifest_file] = (
            json.dumps(
                {
                    "name": slug(plugin_name),
                    "description": f"Converted {plugin_name} harness for {dst_surface.name}.",
                    "version": "1.0.0",
                },
                indent=2,
            )
            + "\n"
        )

    converted = autotrigger(converted, dst_surface)
    validate(converted, dst_surface)
    return converted, warnings


def convert_directory(
    src_dir: Path | str,
    dst_dir: Path | str,
    *,
    from_surface: str | SurfaceSpec,
    to_surface: str | SurfaceSpec,
    plugin_name: str | None = None,
) -> dict[str, object]:
    """Read *src_dir*, convert to *to_surface*, validate, and write to *dst_dir*."""
    src_surf = get_surface(from_surface) if isinstance(from_surface, str) else from_surface
    dst_surf = get_surface(to_surface) if isinstance(to_surface, str) else to_surface

    src_path = Path(src_dir)
    src_tree = read_tree(src_path, src_surf)
    for legacy in _LEGACY_ALWAYS_ON:
        lp = src_path / legacy
        if lp.is_file() and legacy not in src_tree:
            src_tree[legacy] = lp.read_text(encoding="utf-8")

    pname = plugin_name or src_path.name or "converted-harness"
    converted, warnings = convert_tree(
        src_tree, src_surface=src_surf, dst_surface=dst_surf, plugin_name=pname
    )
    write_tree(converted, dst_dir, dst_surf)
    census = validate(converted, dst_surf)
    return {
        "src_surface": src_surf.name,
        "dst_surface": dst_surf.name,
        "census": census,
        "warnings": warnings,
        "files": sorted(converted.keys()),
    }
