# Contributing to `harness2-antigravity`

Thank you for your interest in contributing to **harness2-antigravity**! We welcome bug reports, documentation improvements, new `TaskAdapter` benchmarks, and Antigravity surface enhancements.

## Development Setup

```bash
git clone https://github.com/VaskaMc/harness2-antigravity.git
cd harness2-antigravity
python -m venv .venv
# Linux / macOS:
source .venv/bin/activate
# Windows PowerShell:
# .venv\Scripts\Activate.ps1

python -m pip install -e ".[dev]"
```

## Core Design Principles

1. **Zero Runtime Dependencies**: `harness2_agy` uses only the Python 3.11+ standard library. Do not add third-party runtime dependencies to `pyproject.toml`.
2. **Antigravity Surface Discipline**:
   - `plugin.json` must contain only Antigravity's supported top-level keys (`name`, `displayName`, `version`, `description`, `logo`, `author`, `homepage`, `repository`, `suggestedPrompts`, `disabled`).
   - `hooks.json` must live at the plugin root (not inside `hooks/`) and emit valid Antigravity camelCase protojson on stdout while exiting `0`.
   - `rules/AGENTS.md` must stay under the `24,000` byte always-on cap and include verbatim trigger lines for every skill in `skills/*/SKILL.md`.
3. **Answer-Free & Leak-Free Optimization**: Never leak benchmark names, grader verdicts, or evaluation rubrics into proposer prompts or context trees (`BenchPrompts` and `context.py` enforce this).
4. **Budget Identity**: Every recursive run must satisfy `R = 4k` rollouts and `P = 3k` proposer sessions (`ledger.assert_identity()`).

## Verification Checklist

Before opening a pull request, run all local checks:

```bash
pytest -v
harness2-agy validate .
harness2-agy doctor --plugin-dir .
harness2-agy demo --output .tmp_demo --k 2
```

If you add or modify Python code, also check formatting and lints with `ruff`:

```bash
ruff check harness2_agy tests
```

## Pull Request Process

1. Fork the repository and create a feature branch from `main`.
2. Add or update tests in `tests/` covering your changes.
3. Update `CHANGELOG.md` and relevant `docs/` if user-facing behavior changes.
4. Ensure CI passes on both `ubuntu-latest` and `windows-latest`.
