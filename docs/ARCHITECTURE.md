# Architecture Deep Dive (v2.2.0)

`harness2-antigravity` implements the **Harness² (Harness-Squared)** recursive agent-harnessing architecture from [*Harnessing Agents at Scale: Recursive Agent Harnessing* (arXiv:2610.14224)](https://arxiv.org/abs/2610.14224) as a pure-stdlib Python 3.11+ engine (`harness2_agy`) paired with a native Antigravity plugin bundle and stdio MCP server.

---

## 1. Two-Level Recursion: Harnessing & Harness

Harness² separates **how an agent is configured** from **how a task is solved**:

1. **Harness-Level Recursion (Within-Task)**:
   Given a base `Tree` and a task, the engine runs $k$ parallel or sequential **Propose–Probe–Compose** iterations:
   - **Propose**: Split the search across two orthogonal axes—**Invariants (`inv`)** (rules, verification discipline, edge-case guards, `inv_levers`) and **Domain (`dom`)** (domain workflows, scripts, schemas, `dom_levers` + `Library` priors).
   - **Probe**: Execute all $2k$ proposed candidate trees via `adapter.run()` (concurrently when `max_workers > 1`) and collect observable `RunView` evidence.
   - **Compose**: Synthesize `inv` and `dom` improvements into $k$ composed candidate trees, probe all $k$ finals, and run **anonymized blind selection** (`select_final` with `A..Z` tags and `CHOICE: KEEP_BASE` regression resistance).
2. **Harnessing-Level Recursion (Cross-Task)**:
   After a task concludes, **Experience Reflection** (`reflect_experience`) performs causal attribution between the base harness and the selected harness, emitting a generalized `<experience>` entry (`cue`, `lesson`, `evidence`, `confidence`) into the domain-stratified **Experience Library** (`Library`). Subsequent tasks in the same domain retrieve relevant entries via BM25 (`Library.query(...)`).

---

## 2. `SurfaceSpec` & Cross-Harness Abstraction

`harness2_agy/surface.py` models each target agent runtime as a frozen `SurfaceSpec` dataclass:

| Field | `ANTIGRAVITY_SURFACE` | `OPENCODE_SURFACE` | `CODEX_SURFACE` |
| --- | --- | --- | --- |
| `always_on` | `("rules/AGENTS.md",)` | `("AGENTS.md",)` | `("AGENTS.md",)` |
| `always_on_max` | `24_000` bytes | `None` | `32_768` bytes |
| `skill_dir` | `"skills"` | `".opencode/skills"` | `".agents/skills"` |
| `skill_name_rule` | `"must_match"` | `"must_match"` | `"must_match"` |
| `trigger_line` | ``- When <situation>, load the `{name}` skill.`` | ``- When <situation>, load the `{name}` skill.`` | ``- When <situation>, use `${name}`.`` |
| `subagent_dir` | `"agents"` | `".opencode/agents"` | `".codex/agents"` |
| `subagent_pattern` | `r"agents/([a-z0-9][a-z0-9_\-]*)\.md"` | `r"\.opencode/agents/([a-z0-9][a-z0-9_\-]*)\.md"` | `r"\.codex/agents/([a-z0-9][a-z0-9_\-]*)\.toml"` |
| `subagent_requires_mode` | `False` | `True` | `False` |
| `hooks_file` | `"hooks.json"` | `""` | `".codex/hooks.json"` |
| `hooks_schema` | `"antigravity"` | `"none"` | `"codex"` |
| `manifest_file` | `"plugin.json"` | `""` | `""` |

In Antigravity (`ANTIGRAVITY_SURFACE`), `always_on_cap_reason`, `trigger_hint`, and `stubs` are actively consumed by `tree.py` during validation and autotrigger checks.

---

## 3. `Tree` Validation & Security

`harness2_agy/tree.py` represents any harness configuration as `Tree = dict[str, str]` (normalized relative POSIX path $\rightarrow$ UTF-8 content). Every public helper takes **`(tree, surface)`** (e.g. `validate(tree, surface)`, `always_on_bytes(tree, surface)`, `autotrigger(tree, surface)`), normalizing all keys via `normalize_rel()` upfront.

`validate(tree, surface)` enforces:
1. **Path Allowlist (`is_allowed(rel, surface)`)**: Rejects absolute paths, `..` traversal, Windows drive letters/backslashes, and any file outside the surface's harness allowlist. Note: `is_allowed()` intentionally does **not** allow `assets/` or non-`AGENTS.md` rule files in harness optimization trees.
2. **Always-On Cap & Non-Empty Check**: `always_on_bytes(tree, surface) <= surface.always_on_max` and non-empty.
3. **Multiline YAML Frontmatter (`_parse_frontmatter`)**: Supports folded (`>`, `>-`, `>+`) and literal (`|`, `|-`, `|+`) scalars, handles indented continuations safely, rejects empty block scalars, and enforces `name == stem` for both skills (`skills/<name>/SKILL.md`) and Antigravity subagents (`agents/<stem>.md`).
4. **Token-Boundary Autotrigger**: `validate()` and `autotrigger(tree, surface)` match skill names using `(?<![A-Za-z0-9_-])<name>(?![A-Za-z0-9_-])` so `harness2` never false-matches `harness2-audit`, and `autotrigger()` skips appending if adding a trigger line would exceed `surface.always_on_max`.
5. **Script Compilation & Reference Integrity (`_check_script_refs`)**: Syntax-checks all `.py` files via `compile()`, normalizes Windows backslashes (`scripts\x.py`), supports interpreter flags (`python3 -u scripts/x.py`), and exempts `RESERVED_SCRIPTS` (`read_doc.py`, `pack.py`, `unpack.py`).
6. **Canonical `hooks.json` & Strict `plugin.json`**:
   - `check_hooks` enforces the canonical Antigravity `hooks.json` schema (`{"<hook-name>": {"SessionStart": [...], "PreInvocation": [...], "PostToolUse": [{"matcher": "...", "hooks": [...]}]}}`).
   - `check_manifest` allows only Antigravity's 10 official keys (`name`, `description`, `logo`, `suggestedPrompts`, `displayName`, `version`, `author`, `homepage`, `repository`, `disabled`) and blocks `\`, `:`, and `..` traversal in `logo`.

---

## 4. Budget Identity: `R = 4k` and `P = 3k`

`harness2_agy/ledger.py` enforces exact compute accounting for every run with branching factor $k \ge 1$ under a `threading.Lock()`:

$$\text{Rollouts } R = 4k, \qquad \text{Proposer Sessions } P = 3k$$

For each round $i \in \{1, \dots, k\}$:
- **4 Rollouts**: `base` ($1$), `inv` probe ($1$), `dom` probe ($1$), and `compose` final probe ($1$).
- **3 Proposer Sessions (`kind="propose"`)**: `inv` ($1$), `dom` ($1$), and `compose`/`agg` ($1$).
- **Auxiliary Sessions (`aux_sessions`)**: `repair`, `select`, and `reflect` sessions are tracked separately in `aux_sessions`, `total_sessions`, `total_tokens`, and `usd` (with optional `max_usd` and `max_tokens` hard caps).

`Ledger.assert_identity(k: int | None = None)` can be called with **no required arguments** (defaulting to `self.k`) and checks for duplicate labels before verifying $R = 4k$ and $P = 3k$.

---

## 5. Anti-Leak Tripwires

`harness2_agy/spec.py` and `harness2_agy/context.py` enforce three anti-leak layers:
1. **Word-Boundary Prompt Guard (`BenchPrompts`)**: Rejects `\b(benchmark|evaluation|grader|rubric|score)\b` in prompt fields.
2. **Context Isolation (`ContextTree` & `context.build()`)**: Sanitizes `task_id` and note filenames (`_safe_filename()` + `is_relative_to()`), strips `spec.leak_globs` when copying optional `source_dir` into `context/source/`, and never serializes `rv.passed` into `context/runs/*.json`.
3. **Structured Verdict & Canary Scanner**: `GRADER_VERDICT_MARKERS` detects structured verdict fields (`deterministic_eval_summary`, `pass_rate`, line-anchored `^(?:GRADER_)?(?:PASS|FAIL|SCORE)\s*[:=]\s*\S+`) plus optional `BenchSpec.canary_tokens` without false-triggering on self-hosting documentation.

---

## 6. Blind Selection, Experience Library & Smoke Suite

- **Blind Selection (`selection.py`)**: `assign_ids` shuffles candidates with a deterministic SHA-1 seed into `A..Z, AA..`. `parse_choice(text, valid_tags, allow_keep_base=...)` strictly matches `CHOICE: <TAG>`, fenced ```` ```choice ```` blocks, or standalone single-line tags (immune to prose pronouns like `"I"`).
- **Experience Library (`library.py`)**: Stores `EXPERIENCE.md`, `meta.json`, and `tree/` per entry, maintains `index.json` + per-domain `INDEX.md` with lockfile + atomic `os.replace()`, ranks priors via pure-stdlib BM25 (`query()`), and tracks verification outcomes via `record_feedback(entry_id, verified=...)`.
- **Smoke & Verification Suite (`benchmarks.py`)**: A zero-credential, subprocess-sandboxed (`python -I`, `scrub_env()`, timeout) smoke/verification suite across **6 factorized domains** (including `code_algorithms` / `interval_merger`) proving `inv` $\times$ `dom` complementarity, `KEEP_BASE` regression resistance, and prior-guided Task-2 transfer.

---

## 7. Live Workspace Optimization, HTTP Proposers, Migration & Shared `_io` (v2.2.0)

- **Shared Atomic I/O & Stale-Lock Recovery (`_io.py`)**: `atomic_write_text()`, `atomic_write_json()`, and `file_lock(lock_path, *, timeout=10.0, stale_after=60.0)` provide cross-platform atomic writes and stale-lock recovery (breaking locks whose `mtime` exceeds `stale_after`), shared across `Library`, `CachingProposer`, and `session.py`.
- **`WorkspaceCommandAdapter` (`workspace_adapter.py`)**: Snapshots a target workspace into an isolated `TemporaryDirectory` (ignoring `.git`, `.venv`, `__pycache__`, `.harness2`, `dist`, `build`, `.mypy_cache`, `.tox`, `*.egg-info`, plus optional `extra_ignore`), overlays candidate `Tree` edits without mutating the source workspace, executes `test_cmd` under `scrub_env()` with `timeout`, and returns an answer-free `RunView`. `apply_harness(workspace, tree, *, surface=ANTIGRAVITY_SURFACE)` applies the winning tree and returns `diff_summary`.
- **Multi-Provider `StdlibHttpProposer` & `parse_tree_from_reply` (`proposers.py`)**: Supports `provider="gemini"` (Gemini `generateContent` + `x-goog-api-key` + `usageMetadata`), `provider="openai"` (`/v1/chat/completions` + `Authorization: Bearer` + `usage`), `provider="anthropic"` (Anthropic Messages API + `x-api-key` + `anthropic-version: 2023-06-01` + `usage.input_tokens`/`output_tokens`), and `provider="custom"`. `parse_tree_from_reply()` extracts raw/fenced JSON `{"tree": {...}}` or `<file path="...">...</file>` blocks, merges onto `base_tree`, normalizes via `normalize_rel()`, and blocks path traversal.
- **Cross-Surface Migration & Scaffolding (`migrate.py`, `scaffold.py`)**: `convert_tree()` and `convert_directory()` translate always-on rules, skills, subagents (`.opencode/agents/*.md`, `.codex/agents/*.toml`, `agents/*.md`), scripts, and hooks (`.codex/hooks.json` <-> canonical Antigravity `hooks.json`), then run `autotrigger()` and `validate()`. `scaffold_plugin()` creates a minimal, immediately valid starter harness for any supported surface.
- **Unified Reports & SARIF 2.1.0 (`report.py`)**: `render_markdown_report()` and `render_html_report()` consume the canonical `run_benchmark_suite()` `report` dict directly with dynamic mode columns (`html.escape()`, inline SVG bar charts, `KEEP_BASE` badges, light/dark CSS), and `export_sarif()` emits SARIF 2.1.0 JSON using `__version__`.
