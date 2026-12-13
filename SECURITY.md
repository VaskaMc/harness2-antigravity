# Security Policy

## Supported Versions

| Version | Supported |
| --- | --- |
| 2.0.x | Yes |
| 1.0.x | Security fixes only |

## Threat Model & Safety Boundaries

`harness2-antigravity` enforces defense-in-depth across harness trees, proposer contexts, benchmark sandboxes, and Antigravity hooks:

- **Isolated Subprocess Sandbox (`_exec_script_sandboxed`)**: Benchmark script execution runs in an isolated subprocess (`python -I` with `scrub_env()`, temporary `cwd`, and strict `timeout`), preventing in-process state mutation, secret leakage via environment variables, or runaway infinite loops.
- **Path Traversal Prevention**:
  - `harness2_agy.tree.normalize_rel` and `is_allowed(tree_path, surface)` reject absolute paths, `..` traversal segments, Windows drive letters/backslashes, and unlisted files outside the `SurfaceSpec` allowlist.
  - `harness2_agy.tree.check_manifest` rejects Windows backslash and drive-letter traversal (`\`, `:`, `..`) in `plugin.json` `logo` paths.
  - `harness2_agy.library.Library.context_dir` and `forget` validate `entry_id` via `normalize_rel` and enforce `resolved.is_relative_to(self.root.resolve())` before any read or `shutil.rmtree()`.
  - `harness2_agy.context.build` sanitizes `task_id` and note filenames (`_safe_filename` + `resolve().is_relative_to(...)`).
- **Word-Boundary Anti-Leak Tripwires & Canary Tokens**:
  - `BenchPrompts` enforces word-boundary matching (`\b(benchmark|evaluation|grader|rubric|score)\b`).
  - `context.py` scans trees, context directories, and `<experience>` reflections for structured `GRADER_VERDICT_MARKERS` (line-anchored `PASS`/`FAIL`/`SCORE` verdicts, `deterministic_eval_*`, `pass_rate`, etc.) and optional `BenchSpec.canary_tokens`, without false-triggering on self-hosting documentation.
  - `BenchSpec.leak_globs` strips ground-truth or oracle files before materializing `context/source/`.
- **Hook Fail-Open & UTF-8 Hygiene**: `scripts/hook_guard.py` decodes stdin explicitly as UTF-8, handles Windows `file://C:/...` and UNC URIs safely, never executes shell commands from tool payloads, and fails open (`{}`) on malformed JSON stdin.

## Reporting a Vulnerability

If you discover a security vulnerability (such as path traversal, sandbox escape, secret leakage, or anti-leak bypass):

1. **Do not** open a public GitHub issue with exploit details.
2. Report it privately via GitHub Security Advisories on `VaskaMc/harness2-antigravity` or contact the maintainer directly.
3. Include a minimal reproduction, affected version, and potential impact.

We aim to acknowledge reports within 48 hours and provide a fix or mitigation plan promptly.
