# Audit Attempt Report: [TASK-ID] — Attempt [NNN]

| Audit Metadata | Details |
|---|---|
| **Task ID** | [TASK-ID] |
| **Attempt Number** | [NNN, e.g. 001] |
| **Audit Timestamp** | [UTC ISO-8601, e.g. 2026-11-14T12:00:00Z] |
| **Auditor Identity** | [Main Agent / Designated Subagents] |
| **Audited Commit SHA** | `[exact-commit-sha-7-to-40-chars]` |
| **Affected Repositories** | [`smart5-backend` \| `smart5-frontend` \| `smart5-gateway` \| `smart5-docs`] |
| **Security Skill Mode** | [Approved Skill Name \| `SECURITY_SKILL_FALLBACK`] |
| **Gate Verdict** | **[PASS \| PASS_WITH_LIMITED_COVERAGE \| AUDIT_FAIL \| BLOCKED]** |
| **Resulting Task State** | `[READY_TO_PUBLISH \| AUDIT_FAIL \| BLOCKED]` |

---

## 1. Executive Summary

[1-2 paragraphs summarizing the audit outcome, core changes inspected, and verdict rationale]

### Severity Breakdown
- **P0 (Critical / Blocker)**: [Count] (Any P0 causes AUDIT_FAIL)
- **P1 (High)**: [Count] (Any P1 causes AUDIT_FAIL)
- **P2 (Medium)**: [Count] (Any P2 causes AUDIT_FAIL)
- **P3 (Low / Informational)**: [Count] (Non-blocking unless violating acceptance criteria)
- **Pre-existing / Unrelated Findings**: [Count] (Logged for backlog; non-blocking)

---

## 2. 22-Domain Coverage Ledger

| # | Domain | Status | Key Files / Lines Audited | Findings / Notes |
|---|---|---|---|---|
| 1 | Requirements, Traceability & KB Drift | [COVERED \| LIMITED \| N/A] | `[path:lines]` | [SPEC/plan + KB Impact check] |
| 2 | Business Correctness | [COVERED \| LIMITED \| N/A] | `[path:lines]` | [Notes] |
| 3 | Authentication & Sessions | [COVERED \| LIMITED \| N/A] | `[path:lines]` | [Notes] |
| 4 | Authorization & RBAC | [COVERED \| LIMITED \| N/A] | `[path:lines]` | [Notes] |
| 5 | Input & Output Safety | [COVERED \| LIMITED \| N/A] | `[path:lines]` | [Notes] |
| 6 | Evidence & File Handling | [COVERED \| LIMITED \| N/A] | `[path:lines]` | [Notes] |
| 7 | Data & Privacy (PII) | [COVERED \| LIMITED \| N/A] | `[path:lines]` | [Notes] |
| 8 | AI & Model Security | [COVERED \| LIMITED \| N/A] | `[path:lines]` | [Notes] |
| 9 | AI Quality & Governance | [COVERED \| LIMITED \| N/A] | `[path:lines]` | [Notes] |
| 10 | RAG & Chatbot Provenance | [COVERED \| LIMITED \| N/A] | `[path:lines]` | [Notes] |
| 11 | API & Contract Compatibility | [COVERED \| LIMITED \| N/A] | `[path:lines]` | [Notes] |
| 12 | Database & Migrations | [COVERED \| LIMITED \| N/A] | `[path:lines]` | [Notes] |
| 13 | Frontend UI States | [COVERED \| LIMITED \| N/A] | `[path:lines]` | [Notes] |
| 14 | Accessibility (WCAG 2.1 AA) | [COVERED \| LIMITED \| N/A] | `[path:lines]` | [Notes] |
| 15 | Performance & Resilience | [COVERED \| LIMITED \| N/A] | `[path:lines]` | [Notes] |
| 16 | Observability & Audit Log | [COVERED \| LIMITED \| N/A] | `[path:lines]` | [Notes] |
| 17 | Infrastructure & Containers | [COVERED \| LIMITED \| N/A] | `[path:lines]` | [Notes] |
| 18 | CI & Supply Chain | [COVERED \| LIMITED \| N/A] | `[path:lines]` | [Notes] |
| 19 | Dependencies & Licenses | [COVERED \| LIMITED \| N/A] | `[path:lines]` | [Notes] |
| 20 | Testing Quality | [COVERED \| LIMITED \| N/A] | `[path:lines]` | [Notes] |
| 21 | Maintainability & Hygiene | [COVERED \| LIMITED \| N/A] | `[path:lines]` | [Notes] |
| 22 | Backup & Recovery | [COVERED \| LIMITED \| N/A] | `[path:lines]` | [Notes] |

*If PASS_WITH_LIMITED_COVERAGE is granted, every uninspected low-risk area must be listed above with exact justification.*

---

## 3. Actionable Task-Related Findings

*(If zero findings, state: "No task-related findings detected.")*

### [FINDING-ID]: [Brief Title]
- **Domain**: [Domain Name]
- **Severity**: `[P0 | P1 | P2 | P3]`
- **Status**: `[CONFIRMED | PROBABLE]`
- **Location**: `[repository/path/to/file:line]`
- **Affected Principal / Resource**: `[e.g. Unauthenticated user, Student PII]`
- **Trigger / Safe Reproduction**: `[Steps to trigger the issue]`
- **Observed Behavior**: `[What happens currently]`
- **Expected Behavior**: `[What should happen according to specification]`
- **Remediation**: `[Smallest effective fix proposal]`
- **Required Regression Test**: `[Specific test to add]`

---

## 4. Pre-Existing / Out-of-Scope Findings (Backlog Candidates)

*(Pre-existing findings in legacy unmodified files are recorded here and DO NOT cause this task audit to fail)*

| ID | Domain | Severity | Location | Summary & Recommended Task |
|---|---|---|---|---|
| PRE-01 | [Domain] | P2 | `[path:line]` | [Issue description -> Target backlog task] |

---

## 5. Automated Verification Evidence

| Quality Gate | Exact Command | Exit Code | Observed Result |
|---|---|---|---|
| Backend Lint & Format | `uv run ruff check . && uv run ruff format --check .` | 0 | All checks passed clean |
| Backend Unit Tests | `uv run pytest` | 0 | [N] passed in [X]s |
| Frontend Lint & Types | `npm run lint && npm run typecheck` | 0 | Clean, no errors or warnings |
| Frontend Tests & Build | `npm test && npm run build` | 0 | [N] tests passed; build succeeded |
| Gateway Compose Syntax | `docker compose config --quiet` | 0 | Configuration valid |

---

## 6. Security Skills Integration Log

- **Candidate Skills Discovered**: `[List from find-skill or 'None']`
- **Candidate Evaluation Gate Result**:
  - `Identity`: `[...]`
  - `License`: `[...]`
  - `Permissions`: `[...]`
  - `Approval`: `[APPROVED by member_id | UNAPPROVED]`
- **Execution Mode**: `[APPROVED_SKILL_EXECUTION | SECURITY_SKILL_FALLBACK]`
- **Fallback Justification** (if applicable): `[No third-party security skill approved; built-in 22-domain checklist used]`

---

## 7. Publishing Gate Notice

> **PUBLISHING POLICY ENFORCEMENT**:
> - An audit verdict of `PASS` or `PASS_WITH_LIMITED_COVERAGE` **NEVER** automatically pushes to a remote repository or creates a PR.
> - **DuyTan / TanPhat**: Must use task branch and pull request. Billy must review and approve every PR.
> - **Billy (Tech Lead)**: Direct push to main is permitted ONLY after a new explicit user command, verified commit SHA matching this audit, green CI on task branch, and clean synced main.
