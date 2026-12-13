---
name: harness2-audit
description: >-
  Audit any Antigravity plugin or .agents/ workspace for surface compliance, 24 KB always-on
  byte caps, path traversal safety, skill frontmatter, canonical hook protojson validity, SARIF
  export, and autotrigger coverage. Use when asked to "audit plugin", "validate harness",
  "check triggers", or "/harness2-audit".
---

# Harness² Audit — Surface & Trigger Hygiene (v2.2.0)

Use `harness2-agy` (or the `harness2_validate` / `harness2_autotrigger` / `harness2_convert` MCP tools) to deterministically audit an Antigravity plugin bundle or `.agents/` workspace (or cross-check & convert `opencode` and `codex` surfaces).

## Audit Workflow

### 1. Validate Surface Structure & Contracts (JSON or SARIF 2.1.0)
Run `harness2-agy validate` on the target directory:
```powershell
harness2-agy validate <path> --surface antigravity --json
harness2-agy validate <path> --surface antigravity --sarif
```
This checks:
- **Path traversal & safety**: Rejects `..` escapes, Windows drive-letter/backslash traversal in `logo`, and unsafe paths.
- **Always-on byte cap**: Verifies `rules/AGENTS.md` is non-empty and within the 24 KB cap (recommended <2.5 KB).
- **Plugin manifest (`plugin.json`)**: Verifies only Antigravity's 10 supported top-level keys are present and required fields are valid.
- **Skills (`skills/<name>/SKILL.md`) & Agents (`agents/<name>.md`)**: Verifies YAML frontmatter (including multiline `>`/`|` block scalars), `name` matching, and referenced scripts.
- **Hooks (`hooks.json`)**: Verifies canonical Antigravity `hooks.json` at plugin root and compiles every referenced `.py` script.

### 2. Audit Autotrigger Coverage
```powershell
harness2-agy autotrigger <path> --surface antigravity --dry-run
```

### 3. Run Doctor on Local Plugin
```powershell
harness2-agy doctor --plugin-dir <path>
```

### 4. Scaffold or Convert Cross-Surface Harnesses
```powershell
harness2-agy init <dir> --name <plugin_name> --surface antigravity
harness2-agy convert <src_dir> --from codex --to antigravity --output <dst_dir> --name <plugin_name>
```
