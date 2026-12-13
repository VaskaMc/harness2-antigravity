---
name: harness2-audit
description: >-
  Audit any Antigravity plugin or .agents/ workspace for surface compliance, 24 KB always-on
  byte caps, path traversal safety, skill frontmatter, hook protojson validity, and autotrigger
  coverage. Use when asked to "audit plugin", "validate harness", "check triggers", or "/harness2-audit".
---

# Harness² Audit — Surface & Trigger Hygiene

Use `harness2-agy` to deterministically audit an Antigravity plugin bundle or `.agents/` workspace (or cross-check `opencode` and `codex` surfaces).

## Audit Workflow

### 1. Validate Surface Structure & Contracts
Run `harness2-agy validate` on the target directory:
```powershell
harness2-agy validate <path> --surface antigravity --json
```
This checks:
- **Path traversal & safety**: Rejects `..` escapes and unsafe paths.
- **Always-on byte cap**: Verifies `rules/AGENTS.md` is non-empty and within the 24 KB cap (recommended <2.5 KB).
- **Plugin manifest (`plugin.json`)**: Verifies only Antigravity's supported top-level keys are present (`name`, `displayName`, `version`, `description`, `logo`, `author`, `homepage`, `repository`, `suggestedPrompts`, `disabled`) and required fields are valid.
- **Skills (`skills/<name>/SKILL.md`)**: Verifies YAML frontmatter `name` matches `<name>`, `description` is non-empty, and referenced scripts exist.
- **Agents (`agents/<name>.md`)**: Verifies YAML frontmatter `name` matches `<name>` and `description` is non-empty.
- **Hooks (`hooks.json`)**: Verifies `hooks.json` is at the plugin/surface root, valid JSON, and every referenced `.py` script compiles cleanly (`py_compile`).

### 2. Audit Autotrigger Coverage
Check that every skill is discoverable and has clear trigger phrases in `rules/AGENTS.md` and skill descriptions:
```powershell
harness2-agy autotrigger <path> --dry-run
```

### 3. Run Doctor on Local Plugin
For a full environment + plugin health check:
```powershell
harness2-agy doctor --plugin-dir <path>
```

## Interpreting Results
- **0 errors**: Surface is clean and ready for Antigravity or Harness² recursion.
- **Warnings / Errors**: Fix reported issues in `plugin.json`, `hooks.json`, `rules/AGENTS.md`, or `skills/*/SKILL.md` and re-run `validate` until exit code is `0`.
