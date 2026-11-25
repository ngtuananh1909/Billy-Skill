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

## 4. Developer Craftsmanship & Conventions Checklist

| Check Item | Standard | Status | Notes |
|---|---|:---:|---|
| **Layering Rules** | `app/api/` (validation/DI) vs `app/modules/` (domain/service) | PASS / FAIL | Architecture separation respected |
| **Strict Typing** | No `Any` in Python or TypeScript | PASS / FAIL | Strict type contracts enforced |
| **Error Handling** | No bare `except:`, structured error envelopes | PASS / FAIL | Safe exception handling |
| **AI Attribution** | Zero AI generated signatures or co-authored headers | PASS / FAIL | Clean commit/source hygiene |
| **Relative APIs** | Frontend calls relative `/api/v1/...` | PASS / FAIL | Gateway reverse proxy transparent |

---

## 5. Risk-Scoped Audit Preflight Ledger

Selectively preflighted high-risk domains for this task (from the 22 expanded domains):

| # | Target Domain | Preflight Status | Risk Evaluation / Notes |
|---|---|:---:|---|
| 1 | Requirements & Traceability | **PREFLIGHT_PASS** | All planned acceptance criteria traced |
| 2 | Business Correctness | **PREFLIGHT_PASS** | Concurrency, state transitions validated |
| ... | [Relevant Domain] | **PREFLIGHT_PASS** | [Verification summary] |

---

## 6. Findings Ledger & Remediation

| Finding ID | Severity | Domain | Location | Description | Remediation Status |
|---|:---:|---|---|---|:---:|
| `F-001` | **P1** | [Domain] | `[repo:file:line]` | [Detailed issue description] | **RESOLVED** |

*Severity Guide:*
- **P0 (Blocker)**: Critical vulnerability, data loss, regression, or contract break. MUST REMEDIATE.
- **P1 (High)**: Incomplete error envelope, unhandled UI error state, strict typing violation (`any`). MUST REMEDIATE.
- **P2 (Major)**: Missing test for key edge case, architectural layering violation. MUST REMEDIATE.
- **P3 (Minor)**: Naming polish, cosmetic improvement. Permitted to proceed with suggestions noted.

---

## 7. Pre-Commit Gate Decision

- **Verdict**: `APPROVED_TO_COMMIT` (All P0–P2 resolved) | `REMEDIATION_REQUIRED` (P0–P2 open).
- **Gate Enforcement**: Commit is strictly forbidden if any P0, P1, or P2 finding remains OPEN.
- **Post-Commit Requirement**: `audit-task <TASK-ID>` remains mandatory as the final independent audit after commit.
```
