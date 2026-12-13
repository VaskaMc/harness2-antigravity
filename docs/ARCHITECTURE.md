# Architecture Deep Dive

`harness2-antigravity` implements the **Harness² (Harness-Squared)** recursive agent-harnessing architecture from [*Harnessing Agents at Scale: Recursive Agent Harnessing* (arXiv:2610.14224)](https://arxiv.org/abs/2610.14224) as a pure-stdlib Python 3.11+ engine (`harness2_agy`) paired with a native Antigravity plugin bundle.

---

## 1. Two-Level Recursion: Harnessing & Harness

Harness² separates **how an agent is configured** from **how a task is solved**:

1. **Harness-Level Recursion (Within-Task)**:
   Given a base harness `Tree` and a task, the engine runs $k$ parallel or sequential **Propose–Probe–Compose** iterations:
   - **Propose**: Split the search across two orthogonal axes—**Invariants (`inv`)** (rules, verification discipline, edge-case guards) and **Domain (`dom`)** (domain-specific workflows, scripts, schemas).
   - **Probe**: Execute each proposed harness on the task environment and collect observable evidence (`RunView`).
   - **Compose**: Synthesize the strongest invariant and domain improvements into a candidate harness, then run **anonymized blind selection** (`select_final`) to choose the winning tree without grader bias.
2. **Harnessing-Level Recursion (Cross-Task)**:
   After a task concludes, **Experience Reflection** (`reflect_experience`) performs causal attribution between the base harness and the selected harness, emitting a generalized `<experience>` entry into the domain-stratified **Experience Library** (`Library`). Subsequent tasks in the same domain retrieve relevant entries via `Library.query(...)`.

---

## 2. `SurfaceSpec` & Cross-Harness Abstraction

`harness2_agy/surface.py` models each target agent runtime as a frozen `SurfaceSpec` dataclass rather than hardcoding paths:

| Field | `ANTIGRAVITY_SURFACE` | `OPENCODE_SURFACE` | `CODEX_SURFACE` |
| --- | --- | --- | --- |
| `always_on` | `("rules/AGENTS.md",)` | `("AGENTS.md",)` | `("AGENTS.md",)` |
| `always_on_max` | `24_000` bytes | — | — |
| `skill_dir` | `"skills"` | `"skills"` | `"skills"` |
| `subagent_dir` | `"agents"` | `"agents"` | `"agents"` |
| `hooks_file` | `"hooks.json"` | — | `"hooks/hooks.json"` |
| `hooks_schema` | `"antigravity"` | — | `"codex"` |
| `manifest_file` | `"plugin.json"` | — | — |

In Antigravity (`ANTIGRAVITY_SURFACE`):
- **Always-on byte cap**: `rules/AGENTS.md` is strictly capped at `24,000` bytes (`reject_empty_always_on=True`) to prevent context bloat.
- **Skill matching**: `skill_name_rule="must_match"` requires every `skills/<name>/SKILL.md` to declare YAML frontmatter `name: <name>` and `description: ...`, and `autotrigger_file="rules/AGENTS.md"` requires a verbatim trigger line:
  ```markdown
  - When <situation>, load the `<name>` skill.
  ```
- **Hook events**: `hook_events` allows `SessionStart`, `PreToolUse`, `PostToolUse`, `PreInvocation`, `PostInvocation`, and `Stop`.

---

## 3. `Tree` Validation & Security

`harness2_agy/tree.py` represents any harness configuration as `Tree = dict[str, str]` (relative POSIX path $\rightarrow$ UTF-8 content).

`validate(surface, tree)` enforces:
1. **Path Normalization & Allowlist**: `normalize_rel` and `is_allowed` reject absolute paths, `..` traversal segments, and any path outside the surface's declared directories (`rules/`, `skills/`, `agents/`, `scripts/`, `assets/`, `hooks.json`, `plugin.json`).
2. **Always-On Cap & Non-Empty Check**: `always_on_bytes(surface, tree) <= surface.always_on_max` and non-empty.
3. **Skill & Subagent Frontmatter**: Every `skills/<name>/SKILL.md` and `agents/<stem>.md` must include valid YAML frontmatter with matching `name` and non-empty `description`.
4. **Verbatim Autotrigger**: Every skill must be referenced in `rules/AGENTS.md` via `autotrigger(surface, tree)`.
5. **Script Compilation & Reference Integrity**: Every `.py` file is syntax-checked via Python's `compile()`, and `python`/`python3` invocations in markdown/scripts are checked against existing files in the `Tree` (respecting `RESERVED_SCRIPTS`).
6. **Strict `plugin.json` & `hooks.json` Checks**: `check_manifest` allows only Antigravity's 10 supported top-level keys, relative `logo` paths (`.png`, `.svg`, `.jpg`, `.jpeg`, `.webp`), and $\le 3$ non-empty `suggestedPrompts`. `check_hooks` validates the top-level hook-name-to-events mapping for `"antigravity"` (or `{"hooks": {...}}` for `"codex"`).

---

## 4. Budget Identity: `R = 4k` and `P = 3k`

`harness2_agy/ledger.py` guarantees exact compute accounting for every run with branching factor $k$:

$$\text{Rollouts } R = 4k, \qquad \text{Proposer Sessions } P = 3k$$

For each round $i \in \{1, \dots, k\}$:
- **4 Rollouts**:
  1. `inv` probe rollout
  2. `dom` probe rollout
  3. `compose` probe rollout
  4. `base` / candidate comparison rollout
- **3 Proposer Sessions**:
  1. `inv` proposal session
  2. `dom` proposal session
  3. `compose` / aggregation session

`Ledger.assert_identity(k)` checks for **duplicate labels before checking counts**, raising `BudgetError` if any rollout or session label is duplicated or if $R \neq 4k$ or $P \neq 3k$.

During `run_mode` (`harness2_agy/recursion.py`), if a proposer produces an invalid `Tree`, the engine grants **1 retry** with verbatim validation errors before falling back to the base tree so the `4k` / `3k` budget identity is never violated.

---

## 5. Anti-Leak Tripwires

To prevent overfitting or reward hacking during harness optimization, `harness2_agy/spec.py` and `harness2_agy/context.py` enforce three layers of anti-leak protection:

1. **Prompt Guard (`BenchPrompts`)**: Rejects any `work`, `inv_levers`, `dom_levers`, `yardstick`, `domain_guidance`, or `selection_checks` string containing forbidden evaluation words (`benchmark`, `evaluation`, `grader`, `rubric`, `score`).
2. **Context Isolation (`ContextTree` & `assert_no_leaks`)**: Strips any files matching `leak_globs` before materializing the proposer's `context_dir`.
3. **Grader Verdict Scanner (`GRADER_VERDICT_MARKERS`)**: `assert_no_grader_verdicts` and `assert_tree_has_no_grader_verdicts` scan both on-disk context directories and candidate `Tree` dictionaries (as well as `<experience>` reflections in `selection.py`) to ensure grader verdicts never leak into harness artifacts.

---

## 6. Blind Selection & Experience Library Transfer

- **Deterministic Anonymized Selection (`selection.py`)**: Candidate trees (base + composed candidates) are shuffled with a deterministic SHA-1 seed and assigned opaque labels (`A..Z`, `AA..`) via `assign_ids`. `select_final` picks the winner purely from observable `RunView` evidence (`ANSWER_FREE`, `EVIDENCE_BOUNDARY`).
- **Causal Experience Library (`library.py`)**: `Library` stores domain-stratified `EXPERIENCE.md` entries and maintains `INDEX.md`.
  - `Library.add(...)` persists a generalized pattern, confidence level, and causal diff.
  - `Library.query(task_text, top_k=5, min_confidence="low")` performs deterministic token-overlap + confidence-weighted ranking so future tasks in the same domain (`accounting`, `devops_forensics`, `software_qa`, etc.) bootstrap from verified prior lessons without copying workspace-specific assumptions.
