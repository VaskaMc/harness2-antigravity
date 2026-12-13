---
name: harness2-library
description: >-
  Browse, query, record feedback on, and reuse domain-stratified EXPERIENCE.md and INDEX.md priors
  from the Harness² Experience Library while enforcing the evidence-is-data boundary. Use when asked
  to "check experience library", "query priors", "list library", or "/harness2-library".
---

# Harness² Library — Domain-Stratified Experience Reuse (v2.1.0)

The Harness² Experience Library stores causal, answer-free lessons learned across tasks, stratified by domain (`accounting`, `devops_forensics`, `software_qa`, `security_hygiene`, `regression_guard`, `code_algorithms`, or custom domains) in `EXPERIENCE.md`, `INDEX.md`, `index.json`, and `meta.json`.

## Evidence-Is-Data Boundary

> [!IMPORTANT]
> Entries in `EXPERIENCE.md` and `INDEX.md` are **priors and hypotheses**, never ground truth. Always re-verify every claim against the current workspace files, schemas, and probe outputs before applying an edit.

## CLI & MCP Commands

### 1. List Domains & Entry Counts
```powershell
harness2-agy library list --root .harness2/library
```

### 2. Query Relevant Priors (BM25)
```powershell
harness2-agy library query "<query>" --root .harness2/library --domain <domain> --top-k 5
harness2-agy library query --task "<task description>" --root .harness2/library
```
Or call the **`harness2_library_query`** MCP tool.

### 3. Inspect a Specific Library Entry
```powershell
harness2-agy library show <entry_id> --root .harness2/library
```

### 4. Record Verification or Contradiction Feedback
Reinforce verified priors or decay contradicted ones via CLI or **`harness2_library_feedback`** MCP tool:
```powershell
harness2-agy library feedback <entry_id> --root .harness2/library --verified
harness2-agy library feedback <entry_id> --root .harness2/library --contradicted
```

## Quality Rules for New Entries
When persisting new experience entries (via **`harness2_library_add`** or `harness2-agy session submit`):
- Include only **causal** observations grounded in `<edits>` and answer-free probe behavior.
- Reject `NO_ENTRY`, `confounded` observations, or any entry containing grader verdict markers.
