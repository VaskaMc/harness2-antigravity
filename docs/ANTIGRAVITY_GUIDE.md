# Antigravity Plugin Guide (v2.2.0)

This guide covers installing `harness2` into Google Antigravity, using the 4 skills and `harness2-engine` MCP server, running the disk-backed `session` state machine, and understanding how root `hooks.json` integrates with Antigravity's camelCase protojson protocol.

---

## 1. Installation

### Option A: Install as an Antigravity Plugin (Local / Development)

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
cd ~/.gemini/config/plugins/harness2
harness2-agy doctor --plugin-dir .
harness2-agy validate .
```

Both commands should report **0 errors**.

---

## 2. Plugin Components & `plugin.json`

`plugin.json` strictly uses Antigravity's **10 official top-level keys** (no unsupported keys like `license` or `keywords`):

1. `name` (`"harness2"`)
2. `displayName`
3. `version` (`"2.2.0"`)
4. `description`
5. `logo` (`"assets/logo.svg"`)
6. `author`
7. `homepage`
8. `repository`
9. `suggestedPrompts` (up to 3 concise strings)
10. `disabled` (optional boolean)

| File | Antigravity Role |
| --- | --- |
| `plugin.json` | Strict 10-key plugin manifest |
| `mcp_config.json` | Registers `harness2-engine` (`python -m harness2_agy.mcp_server`) |
| `rules/AGENTS.md` | Always-on Harness² discipline (< 2.5 KB, well below the 24 KB cap) + verbatim skill triggers |
| `skills/harness2/SKILL.md` | `/harness2` — Full 2-axis Propose–Probe–Compose + Blind Selection + Experience Reflection |
| `skills/harness2-audit/SKILL.md` | `/harness2-audit` — Audit any Antigravity plugin or `.agents/` workspace |
| `skills/harness2-library/SKILL.md` | `/harness2-library` — Query and reuse domain-stratified `EXPERIENCE.md` entries |
| `skills/harness2-benchmark/SKILL.md` | `/harness2-benchmark` — Run `demo` / `bench` and interpret `R=4k`, `P=3k`, diversity, and transfer |
| `agents/harness2-*.md` | 4 specialized subagents (`inv-editor`, `dom-editor`, `composer`, `selector`) |
| `hooks.json` | Root-level canonical hook definitions (`harness2-guard`) |
| `scripts/hook_guard.py` | UTF-8, fail-open guard emitting Antigravity camelCase protojson |

---

## 3. Using the Skills & CLI

### `/harness2` & `harness2-agy session` / `harness2-agy run`
Drive the disk-backed turn-driven Harness² state machine (`.harness2/runs/<id>/state.json`, with strict `run_id` validation `[A-Za-z0-9_-]{1,64}`, cross-platform file locking, and `ContextTree` materialization under `<run_dir>/contexts/<step_id>/`) with Antigravity subagents:
```bash
harness2-agy session init --workspace . --domain accounting --mission "Reconcile signed ledger" --mode parallel --k 2
harness2-agy session next --run-dir .harness2/runs/<id>
harness2-agy session submit --run-dir .harness2/runs/<id> --step-id <id> --tree-dir <candidate>
harness2-agy session status --run-dir .harness2/runs/<id>
```

Or run live workspace optimization directly against a test command (`WorkspaceCommandAdapter` + `StdlibHttpProposer` + `CachingProposer`):
```bash
# Gemini (reads GEMINI_API_KEY by default) — --dry-run previews diffs without writing; --apply writes winning harness
export GEMINI_API_KEY="..."
harness2-agy run --workspace . --test-cmd "pytest -q" --provider gemini --model gemini-2.5-pro --k 2 --dry-run

# OpenAI (reads OPENAI_API_KEY via --api-key-env)
export OPENAI_API_KEY="..."
harness2-agy run --workspace . --test-cmd "pytest -q" --provider openai --api-key-env OPENAI_API_KEY --model gpt-4.1 --k 2 --apply

# Anthropic (reads ANTHROPIC_API_KEY via --api-key-env)
export ANTHROPIC_API_KEY="..."
harness2-agy run --workspace . --test-cmd "pytest -q" --provider anthropic --api-key-env ANTHROPIC_API_KEY --model claude-sonnet-4-20250514 --k 2 --dry-run

# Custom OpenAI/JSON endpoint
harness2-agy run --workspace . --test-cmd "pytest -q" --provider custom --endpoint http://127.0.0.1:8080/propose --model local --k 2 --dry-run
```

### Scaffolding & Cross-Surface Conversion (`init` / `convert`)
```bash
# Scaffold a minimal, immediately valid starter harness
harness2-agy init my-harness --name my-harness --surface antigravity

# Convert between antigravity, opencode, and codex surfaces
harness2-agy convert my-harness --from antigravity --to codex --output my-harness-codex
```

### `/harness2-audit`
```bash
harness2-agy validate /path/to/plugin --surface antigravity
harness2-agy validate /path/to/plugin --surface antigravity --sarif
harness2-agy autotrigger /path/to/plugin --surface antigravity --dry-run
```

### `/harness2-library`
```bash
harness2-agy library list --root .harness2/library
harness2-agy library query "reconcile signed ledger" --root .harness2/library --domain accounting
harness2-agy library show <entry-id> --root .harness2/library
harness2-agy library feedback <entry-id> --root .harness2/library --verified
```
(`library query` accepts either positional `"..."` or `--task "..."`.)

### `/harness2-benchmark`
```bash
harness2-agy demo --output .tmp_demo --k 2
harness2-agy bench --output .tmp_bench --k 2 --modes parallel sequential
harness2-agy report --input .tmp_bench/report.json --html .tmp_bench/report.html
```

---

## 4. `harness2-engine` MCP Server (`mcp_config.json`)

`mcp_config.json` exposes a pure-stdlib UTF-8 stdio JSON-RPC 2.0 server (`python -m harness2_agy.mcp_server`, or `harness2-agy mcp`) with **12 tools** and **4 resources**:

| MCP Tool | Purpose |
| --- | --- |
| `harness2_validate` | Validate a plugin or harness tree against a `SurfaceSpec` |
| `harness2_autotrigger` | Verify or generate verbatim skill trigger lines in `rules/AGENTS.md` |
| `harness2_diff` | Summarize structural differences between two harness trees |
| `harness2_diversity` | Compute `unique_trees` and `mean_jaccard_distance` across candidate trees |
| `harness2_library_query` | Run BM25 retrieval over `.harness2/library` |
| `harness2_library_add` | Persist a leak-checked `<experience>` entry to `.harness2/library` |
| `harness2_library_feedback` | Record verification feedback (`verified` / `contradicted`) on an entry |
| `harness2_session_init` | Initialize a disk-backed Harness² session |
| `harness2_session_next` | Advance to the next step and materialize its `ContextTree` |
| `harness2_session_submit` | Submit a candidate `Tree` for the active step |
| `harness2_session_status` | Inspect `.harness2/runs/<id>/state.json` progress (`R`, `P`, stage) |
| `harness2_convert` | Convert a harness directory between `antigravity`, `opencode`, and `codex` surfaces |

**MCP Resources (`resources/list` & `resources/read`)**:
- `harness2://surface/antigravity`
- `harness2://surface/opencode`
- `harness2://surface/codex`
- `harness2://protocol/overview`

---

## 5. Canonical `hooks.json` & Antigravity Protojson

Antigravity expects `hooks.json` at the **plugin root** using the canonical `"harness2-guard"` wrapper:

```json
{
  "harness2-guard": {
    "SessionStart": [
      { "type": "command", "command": "python scripts/hook_guard.py" }
    ],
    "PreInvocation": [
      { "type": "command", "command": "python scripts/hook_guard.py" }
    ],
    "PostToolUse": [
      {
        "matcher": "write_file|edit_file",
        "hooks": [
          { "type": "command", "command": "python scripts/hook_guard.py" }
        ]
      }
    ]
  }
}
```

### How `scripts/hook_guard.py` Works
- **`SessionStart`**: Checks for `.harness2/library/INDEX.md` or `index.json` and emits a concise 1-line `injectSteps` cue (`{"injectSteps": [{"systemMessage": {"systemMessage": "..."}}]}`), or `{}`.
- **`PostToolUse` (`write_file|edit_file`)**: Actively checks edited harness files (`plugin.json`, `hooks.json`, `rules/AGENTS.md`, `skills/*/SKILL.md`, `agents/*.md`, `scripts/*.py`) for JSON syntax, Python `compile()`, the 24 KB cap, and verdict markers, writing any findings to `<workspace>/.harness2/pending_hygiene.json` and emitting `{}`.
- **`PreInvocation`**: Only emits a warning (`injectSteps` `systemMessage`) when `.harness2/pending_hygiene.json` exists (reading and deleting it); otherwise emits `{}`.
- **Safety**: Decodes stdin explicitly as UTF-8, normalizes Windows `file://C:/...` and UNC paths, and fails open (`{}`) with exit code `0`.
