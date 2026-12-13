---
name: harness2-library
description: >-
  Browse, query, and reuse domain-stratified EXPERIENCE.md and INDEX.md priors from the Harness²
  Experience Library while enforcing the evidence-is-data boundary. Use when asked to "check
  experience library", "query priors", "list library", or "/harness2-library".
---

# Harness² Library — Domain-Stratified Experience Reuse

The Harness² Experience Library stores causal, answer-free lessons learned across tasks, stratified by domain (`accounting`, `devops_forensics`, `software_qa`, or custom domains) in `EXPERIENCE.md` and summarized in `INDEX.md`.

## Evidence-Is-Data Boundary

> [!IMPORTANT]
> Entries in `EXPERIENCE.md` and `INDEX.md` are **priors and hypotheses**, never ground truth. Always re-verify every claim against the current workspace files, schemas, and probe outputs before applying an edit.

## CLI Commands

### 1. List Domains & Entry Counts
```powershell
harness2-agy library list --root .harness2/library
```

### 2. Query Relevant Priors
Query by domain and/or keyword before starting a new task:
```powershell
harness2-agy library query --root .harness2/library --domain <domain>
```

### 3. Inspect a Domain's Full `EXPERIENCE.md`
```powershell
harness2-agy library show --root .harness2/library --domain <domain>
```

## Quality Rules for New Entries
When persisting new experience entries after a Harness² run:
- Include only **causal** observations grounded in `<edits>` and answer-free probe behavior.
- Reject `NO_ENTRY`, `confounded` observations, or any entry containing grader verdict markers.
- Keep entries concise, actionable, and scoped to reusable domain patterns rather than one-off filenames.
