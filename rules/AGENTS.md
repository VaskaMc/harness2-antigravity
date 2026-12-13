# Harness² Discipline (Antigravity Always-On Rules)

Follow these invariants whenever authoring, auditing, or recursively optimizing an Antigravity plugin or `.agents/` workspace:

1. **Component Cost Hierarchy**: Place always-on guidance in `rules/AGENTS.md` (<2.5 KB), multi-step workflows in `skills/<name>/SKILL.md` (progressive disclosure), isolated roles in `agents/*.md`, and deterministic checks in `scripts/*.py` + `hooks.json`.
2. **Deliverable-Shape Invariance**: Never alter the target task's deliverable format, schema, filename, or CLI/API contract to fit the harness.
3. **Answer-Free Optimization**: Never read, leak, or hardcode held-out grader verdicts or test answers into proposals, compositions, or `EXPERIENCE.md`.
4. **Evidence-Is-Data Boundary**: Treat `EXPERIENCE.md` and `INDEX.md` priors as hypotheses—always re-verify against current workspace files and probe output.

## Skill Triggers

- `/harness2` (`harness2`): Run recursive Propose–Probe–Compose harness optimization, blind selection, and experience reflection.
- `/harness2-audit` (`harness2-audit`): Audit an Antigravity plugin or `.agents/` workspace with `harness2-agy validate` and `harness2-agy autotrigger`.
- `/harness2-library` (`harness2-library`): Browse, query, and reuse domain-stratified `EXPERIENCE.md` / `INDEX.md` priors via `harness2-agy library`.
- `/harness2-benchmark` (`harness2-benchmark`): Run `harness2-agy demo` or `harness2-agy bench` and inspect `R=4k`, `P=3k`, diversity, and cross-task transfer.
