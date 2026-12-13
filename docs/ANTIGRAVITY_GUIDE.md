# Antigravity Plugin Guide

This guide covers installing `harness2` into Google Antigravity, using its four slash commands/skills, and understanding how root `hooks.json` integrates with Antigravity's camelCase protojson protocol.

---

## 1. Installation

### Option A: Install as an Antigravity Plugin (Local / Development)

Copy or symlink the repository into your Antigravity plugins directory (`~/.gemini/config/plugins/harness2`):

**macOS / Linux:**
```bash
git clone https://github.com/VaskaMc/harness2-antigravity.git ~/.gemini/config/plugins/harness2
python3 -m pip install -e ~/.gemini/config/plugins/harness2
```

**Windows (PowerShell):**
```powershell
git clone https://github.com/VaskaMc/harness2-antigravity.git "$env:USERPROFILE\.gemini\config\plugins\harness2"
python -m pip install -e "$env:USERPROFILE\.gemini\config\plugins\harness2"
```

### Verify the Installation

```bash
harness2-agy doctor --plugin-dir .
harness2-agy validate .
```

Both commands should report **0 errors**.

---

## 2. Plugin Components

| File | Antigravity Role |
| --- | --- |
| `plugin.json` | Strict 10-key plugin manifest (`name`, `displayName`, `version`, `description`, `logo`, `author`, `homepage`, `repository`, `suggestedPrompts`) |
| `rules/AGENTS.md` | Always-on Harness² discipline (< 2.5 KB, well below the 24 KB cap) + verbatim skill trigger lines |
| `skills/harness2/SKILL.md` | `/harness2` — Full Propose–Probe–Compose + Blind Selection + Experience Reflection workflow |
| `skills/harness2-audit/SKILL.md` | `/harness2-audit` — Audit any Antigravity plugin or `.agents/` workspace |
| `skills/harness2-library/SKILL.md` | `/harness2-library` — Query and reuse domain-stratified `EXPERIENCE.md` entries |
| `skills/harness2-benchmark/SKILL.md` | `/harness2-benchmark` — Run `demo` / `bench` and interpret `R=4k`, `P=3k`, diversity, and transfer |
| `agents/harness2-*.md` | 4 specialized subagents (`inv-editor`, `dom-editor`, `composer`, `selector`) |
| `hooks.json` | Root-level hook definitions (`SessionStart`, `PostToolUse`) |
| `scripts/hook_guard.py` | Fast (< 50 ms) non-blocking guard emitting Antigravity camelCase protojson |

---

## 3. Using the Skills

### `/harness2` — Recursive Harness Optimization
Runs the full Harness² loop on a target workspace or plugin using Antigravity subagents (`harness2-inv-editor`, `harness2-dom-editor`, `harness2-composer`, `harness2-selector`) or `/swarm`:
1. Loads relevant prior lessons from `.harness2/library` (if present).
2. Dispatches parallel **Invariant** and **Domain** proposals.
3. Probes each candidate and composes the strongest edits.
4. Runs anonymized blind selection (`A`, `B`, ...) based strictly on observable evidence.
5. Reflects a causal `<experience>` entry into `.harness2/library` for future tasks.

### `/harness2-audit` — Plugin & Workspace Audit
Validates any Antigravity plugin or `.agents/` directory against `ANTIGRAVITY_SURFACE`:
```bash
harness2-agy validate /path/to/plugin --surface antigravity
harness2-agy autotrigger /path/to/plugin --dry-run
```
Checks the 24 KB `rules/AGENTS.md` byte cap, skill frontmatter, verbatim trigger lines, Python script syntax (`compile()`), `plugin.json` key strictness, and `hooks.json` schema.

### `/harness2-library` — Experience Library Management
Inspects and queries domain-stratified lessons stored in `.harness2/library`:
```bash
harness2-agy library list --root .harness2/library
harness2-agy library query --root .harness2/library --domain accounting --task "reconcile signed ledger"
harness2-agy library show --root .harness2/library --domain accounting
```
Always re-verify retrieved patterns against current workspace files before applying them.

### `/harness2-benchmark` — Benchmarks & Diagnostics
Runs the deterministic zero-credential benchmark suite:
```bash
harness2-agy demo --output .tmp_demo --k 2
harness2-agy bench --output .tmp_bench --k 2 --modes parallel sequential
```

---

## 4. How `hooks.json` Works with Antigravity Protojson

Antigravity expects `hooks.json` at the **plugin root** (not inside `hooks/`), with top-level hook event keys:

```json
{
  "SessionStart": [
    {
      "hooks": [
        {
          "type": "command",
          "command": "python scripts/hook_guard.py"
        }
      ]
    }
  ],
  "PostToolUse": [
    {
      "matcher": "write_file|edit_file",
      "hooks": [
        {
          "type": "command",
          "command": "python scripts/hook_guard.py"
        }
      ]
    }
  ]
}
```

### Protojson Output Contract (`scripts/hook_guard.py`)
- **No-op**: Outputs `{}` on stdout and exits `0`.
- **Step injection**: Outputs Antigravity's camelCase protojson structure:
  ```json
  {
    "injectSteps": [
      {
        "systemMessage": {
          "systemMessage": "Harness² Experience Library detected (.harness2/library); query domain lessons before editing."
        }
      }
    ]
  }
  ```
- **Fail-open & Hygiene**: Malformed JSON on stdin never crashes the hook—it outputs `{}` and exits `0` in under 50 ms without printing stray text to stdout.
  - On `SessionStart`, it injects a 1-line cue only if `.harness2/library` exists in the workspace.
  - On `PostToolUse` (`write_file|edit_file`), it performs fast non-blocking hygiene checks on the modified path.
