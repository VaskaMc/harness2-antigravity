"""Starter plugin/harness scaffolder for Antigravity, OpenCode, and Codex."""

from __future__ import annotations

import json
from pathlib import Path

from .library import slug
from .surface import get_surface
from .tree import Tree, validate, write_tree


def scaffold_plugin(
    target_dir: Path | str,
    *,
    name: str = "my-harness",
    surface: str = "antigravity",
    description: str = "",
    force: bool = False,
) -> dict[str, object]:
    """Create a minimal, immediately valid starter harness in *target_dir*."""
    dest = Path(target_dir)
    if dest.exists() and any(dest.iterdir()) and not force:
        raise FileExistsError(
            f"Target directory {dest} is not empty; pass force=True to overwrite"
        )

    surf = get_surface(surface)
    pkg_slug = slug(name)
    skill_name = f"{pkg_slug}-workflow"
    desc = description.strip() or f"Starter {surf.name} harness for {name}."

    trigger = surf.trigger_line.replace("{name}", skill_name)
    ao_path = surf.always_on[0]
    ao_content = (
        f"# {name} Rules\n\n"
        f"- Keep edits minimal and verify with `python scripts/check_harness.py`.\n"
        f"{trigger}\n"
    )

    skill_path = f"{surf.skill_dir}/{skill_name}/SKILL.md"
    skill_content = (
        "---\n"
        f"name: {skill_name}\n"
        f'description: "Core workflow skill for {name}."\n'
        "---\n\n"
        f"# {skill_name}\n\n"
        "Run `python scripts/check_harness.py` after modifying files.\n"
    )

    script_path = "scripts/check_harness.py"
    script_content = (
        '"""Starter deterministic check script."""\n\n'
        "from __future__ import annotations\n\n\n"
        "def main() -> int:\n"
        '    print("harness ok")\n'
        "    return 0\n\n\n"
        'if __name__ == "__main__":\n'
        "    raise SystemExit(main())\n"
    )

    tree: Tree = {
        ao_path: ao_content,
        skill_path: skill_content,
        script_path: script_content,
    }

    if surf.name == "codex":
        tree[f"{surf.subagent_dir}/reviewer.toml"] = (
            'name = "reviewer"\n'
            'description = "Reviews changes for correctness and regressions."\n'
            'developer_instructions = """\nVerify all checks pass before reporting done.\n"""\n'
        )
    elif surf.subagent_requires_mode:
        tree[f"{surf.subagent_dir}/reviewer.md"] = (
            "---\n"
            "name: reviewer\n"
            'description: "Reviews changes for correctness and regressions."\n'
            "mode: subagent\n"
            "---\n\n"
            "Verify all checks pass before reporting done.\n"
        )
    else:
        tree[f"{surf.subagent_dir}/reviewer.md"] = (
            "---\n"
            "name: reviewer\n"
            'description: "Reviews changes for correctness and regressions."\n'
            "---\n\n"
            "Verify all checks pass before reporting done.\n"
        )

    if surf.manifest_file:
        tree[surf.manifest_file] = (
            json.dumps(
                {
                    "name": pkg_slug,
                    "displayName": name,
                    "description": desc,
                    "version": "1.0.0",
                },
                indent=2,
            )
            + "\n"
        )

    if surf.hooks_file:
        if surf.hooks_schema == "antigravity":
            hooks_obj: dict[str, object] = {
                f"{pkg_slug}-guard": {
                    "SessionStart": [
                        {"type": "command", "command": "python scripts/check_harness.py"}
                    ]
                }
            }
        else:
            hooks_obj = {
                "hooks": {
                    "SessionStart": [
                        {"type": "command", "command": "python scripts/check_harness.py"}
                    ]
                }
            }
        tree[surf.hooks_file] = json.dumps(hooks_obj, indent=2) + "\n"

    census = validate(tree, surf)
    write_tree(tree, dest, surf)
    return {
        "dir": str(dest),
        "surface": surf.name,
        "name": name,
        "census": census,
        "files": sorted(tree.keys()),
    }
