# Developer Code Review & Risk Audit Report Template

Path: `smart5-docs/agent-work/reviews/<TASK-ID>/review-attempt-<NNN>.md`, with a JSON sidecar `review-attempt-<NNN>.json` next to it.

`task_reviewer.py evaluate` writes both files; this template documents the layout. The report lists committed and uncommitted files, the classification and audit depth, the plan and content fingerprints, an independent-semantic-review section (required for `HEAVY` and `CRITICAL`), and a domain table whose treatment is `SEMANTIC_REVIEW`, `MECHANICAL_ONLY` or `NOT_APPLICABLE`. It has no unconditional `PREFLIGHT_PASS` rows.

```markdown
# Developer Code Review & Risk Audit Report: [TASK-ID] — Attempt [NNN]

| Review Metadata | Details |
|---|---|
| **Task ID** | `[TASK-ID]` |
| **Attempt Number** | `[NNN]` |
| **Review Mode** | `TASK_SCOPED_DEV_REVIEW` (Scoped Diff & Targeted Preflight) |
| **Reviewer Identity** | `[member_id / Lead Developer / Autonomous Reviewer]` |
| **Timestamp (UTC)** | `[YYYY-MM-DDTHH:MM:SSZ]` |
| **Affected Repositories** | `[smart5-backend, smart5-frontend, ...]` |
| **Pre-Commit Verdict** | **`[APPROVED_TO_COMMIT | REMEDIATION_REQUIRED]`** |
| **Commit Permission** | **`[PERMITTED | BLOCKED (Must resolve P0-P2 findings)]`** |

---

## 1. Executive Summary

Brief summary of the scoped review, task objectives verified, and overall quality assessment.

### Findings Severity Breakdown
- **P0 (Critical Blocker)**: [Count]
- **P1 (High Severity)**: [Count]
- **P2 (Medium Severity)**: [Count]
- **P3 (Minor / Suggestion)**: [Count]
- **Resolved Remediation Items**: [Count]

---

## 2. Scoped Files Inspected

List of exact files modified for this task in target repositories (strictly avoiding full-repo scan):

### `[repository-name]`
- `[path/to/modified_file_1]`
- `[path/to/modified_file_2]`

---

## 3. TDD Micro-Review Log

| Batch # | Phase | Target Module | Contract Asserted | Micro-Review Result |
|:---:|:---:|:---|:---|:---:|
| 1 | `Red -> Green` | `[Module / Service]` | [Contract or behavioral oracle verified] | **PASS** |
| 2 | `Refactor` | `[Component / Schema]` | [Error envelope, a11y, or type safety] | **PASS** |

---

## 4. Scripted Craftsmanship Checks
| Check | Standard | Status |
|---|---|:---:|
| **Layering** | `app/api/` holds no raw queries | PASS / FAIL |
| **Strict typing** | No `Any` in Python, no `any` in TypeScript | PASS / FAIL |
| **Error handling** | No bare `except:` | PASS / FAIL |
| **Attribution** | No AI attribution in code or comments | PASS / FAIL |
| **Relative API paths** | Frontend calls `/api/v1/...` | PASS / FAIL |
---
## 5. Independent Semantic Review
Required for `HEAVY` and `CRITICAL`. Reviewer, model, mode (`independent` or `DEGRADED_VERIFICATION`), domains reviewed and summary, as given in `--semantic-review-json`. Its `content_fingerprint` equals this report's content fingerprint.
## 6. Domain Treatment
| # | Domain | Treatment | Basis |
|---|---|:---:|---|
| 1 | [Domain] | **SEMANTIC_REVIEW** / **MECHANICAL_ONLY** / **NOT_APPLICABLE** | [Rule that makes the domain apply or not] |
`MECHANICAL_ONLY` means only the scripted checks looked at the domain; `audit-task` performs the full domain audit.
---
## 7. Findings Ledger & Remediation
| Finding ID | Severity | Domain | Location | Description | Status |
|---|:---:|---|---|---|:---:|
| `F-001` | **P1** | [Domain] | `[repo:file:line]` | [Detailed issue description] | **RESOLVED** |
*Severity Guide:*
- **P0 (Blocker)**: Critical vulnerability, data loss, regression, or contract break. MUST REMEDIATE.
- **P1 (High)**: Incomplete error envelope, unhandled UI error state, strict typing violation (`any`). MUST REMEDIATE.
- **P2 (Major)**: Missing test for key edge case, architectural layering violation. MUST REMEDIATE.
- **P3 (Minor)**: Naming polish, cosmetic improvement. Permitted to proceed with suggestions noted.
A finding classified `PRE_EXISTING_OUT_OF_SCOPE` is listed as "(pre-existing)" and does not block.
---
## 8. Pre-Commit Gate Decision
- **Verdict**: `APPROVED_TO_COMMIT` (no open task-related P0-P2) | `REMEDIATION_REQUIRED` (task-related P0-P2 open).
- **Binding**: this review covers one content fingerprint; `audit_preflight.py` compares it with HEAD.
- **Post-Commit Requirement**: `audit-task <TASK-ID>` remains mandatory as the final independent audit after commit.
```
