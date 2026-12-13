# Security Policy

## Supported Versions

| Version | Supported |
| ------- | --------- |
| 1.0.x   | Yes       |

## Threat Model & Safety Boundaries

`harness2-antigravity` is designed with strict filesystem and execution boundaries:

- **Path Traversal Prevention**: `harness2_agy.tree.normalize_rel` and `is_allowed` reject absolute paths, `..` segments, and hidden/unlisted files outside the `SurfaceSpec` allowlist.
- **Anti-Leak Tripwires**: `harness2_agy.context.assert_no_leaks` and `assert_no_grader_verdicts` block grader verdicts (`PASS`/`FAIL`/`SCORE`), evaluation rubrics, and restricted files from entering proposer workspaces.
- **Hook Fail-Open & Stdout Hygiene**: `scripts/hook_guard.py` never executes arbitrary shell commands from tool payloads, validates paths safely, and fails open (`{}`) on malformed JSON stdin.
- **Zero-Credential Benchmarks**: Built-in `TaskAdapter` domains (`accounting`, `devops_forensics`, `software_qa`) run locally without network calls or external credentials.

## Reporting a Vulnerability

If you discover a security vulnerability (such as path traversal in `Tree` handling, command injection in hooks/scripts, or anti-leak bypasses):

1. **Do not** open a public GitHub issue with exploit details.
2. Report it privately via GitHub Security Advisories on `VaskaMc/harness2-antigravity` or contact the maintainer directly.
3. Include a minimal reproduction, affected version, and potential impact.

We aim to acknowledge reports within 48 hours and provide a fix or mitigation plan promptly.
