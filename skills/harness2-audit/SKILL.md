---
name: harness2-audit
description: >-
  Audit any Antigravity plugin or .agents/ workspace for surface compliance, 24 KB always-on
  byte caps, path traversal safety, skill frontmatter, canonical hook protojson validity, and
  autotrigger coverage. Use when asked to "audit plugin", "validate harness", "check triggers",
  or "/harness2-audit".
---

# Harness² Audit — Surface & Trigger Hygiene (v2.0.0)

Use `harness2-agy` (or the `harness2_validate` / `harness2_autotrigger` MCP tools) to deterministically audit an Antigravity plugin bundle or `.agents/` workspace (or cross-check `opencode` and `codex` surfaces).

## Audit Workflow

### 1. Validate Surface Structure & Contracts
Run `harness2-agy validate` on the target directory:
```powershell
harness2-agy validate <path> --surface antigravity --json
```
This checks:
- **Path traversal & safety**: Rejects `..` escapes, Windows drive-letter/backslash traversal in `logo`, and unsafe paths.
- **Always-on byte cap**: Verifies `rules/AGENTS.md` is non-empty and within the 24 KB cap (recommended <2.5 KB).
- **Plugin manifest (`plugin.json`)**: Verifies only Antigravity's 10 supported top-level keys are present (`name`, `displayName`, `version`, `description`, `logo`, `author`, `homepage`, `repository`, `suggestedPrompts`, `disabled`) and required fields are valid.
- **Skills (`skills/<name>/SKILL.md`)**: Verifies YAML frontmatter (including multiline `>`/`|` block scalars), `name` matches `<name>`, `description` is non-empty, and referenced scripts exist.
- **Agents (`agents/<name>.md`)**: Verifies YAML frontmatter `name` matches `<name>` and `description` is non-empty.
- **Hooks (`hooks.json`)**: Verifies canonical Antigravity `hooks.json` at plugin root (`<hook-name>` -> `SessionStart`, `PreInvocation`, `PostToolUse`, etc.) and compiles every referenced `.py` script.

### 2. Audit Autotrigger Coverage
Check token-boundary trigger coverage in `rules/AGENTS.md`:
```powershell
harness2-agy autotrigger <path> --surface antigravity --dry-run
```

### 3. Run Doctor on Local Plugin
Verify `logo` exists on disk, `scripts/hook_guard.py` handles `SessionStart`/`PreInvocation`/`PostToolUse` cleanly, and `mcp_config.json` is valid:
```powershell
harness2-agy doctor --plugin-dir <path>
```
