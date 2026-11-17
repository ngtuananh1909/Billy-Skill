# Audit Attempt Report: [TASK-ID] — Attempt [NNN]

| Audit Metadata | Details |
|---|---|
| **Task ID** | [TASK-ID] |
| **Attempt Number** | [NNN, e.g. 002] |
| **Schema Version** | `2` |
| **Audit Timestamp** | [UTC ISO-8601, e.g. 2026-11-17T08:00:00Z] |
| **Auditor Identity** | [Main Agent / Designated Subagents] |
| **Audited Commit SHA** | `[exact-commit-sha-7-to-40-chars]` |
| **Affected Repositories** | [`smart5-backend` \| `smart5-frontend` \| `smart5-gateway` \| `smart5-docs`] |
| **Security Skill Mode** | [Approved Skill Name \| `SECURITY_SKILL_FALLBACK`] |
| **Gate Verdict** | **[PASS \| PASS_WITH_WARNINGS \| AUDIT_FAIL \| BLOCKED \| INVALID_STATE \| STALE]** |
| **Resulting Task State** | `[READY_TO_PUBLISH \| AUDIT_FAIL \| BLOCKED]` |

---

## 1. Executive Summary

[1-2 paragraphs summarizing the audit outcome, core changes inspected, and verdict rationale]

### Severity Breakdown
- **P0 (Critical)**: [Count] (Any P0 causes AUDIT_FAIL)
- **P1 (High)**: [Count] (Any P1 causes AUDIT_FAIL)
- **P2 (Medium)**: [Count] (Any P2 causes AUDIT_FAIL)
- **P3 (Low / Suggestion)**: [Count] (Non-blocking unless violating acceptance criteria)
- **Pre-existing / Out-of-Scope Findings**: [Count] (Logged for backlog; non-blocking)

---

## 2. 22-Domain Coverage Ledger

| # | Domain | Status | Evidence References / Applicability Reason | Notes |
|---|---|---|---|---|
| 1 | Requirements, Traceability & KB Drift | [COVERED \| N/A \| BLOCKED] | `[repo:path:line / CMD-ID / reason]` | [SPEC/plan + KB check] |
| 2 | Business Correctness | [COVERED \| N/A \| BLOCKED] | `[repo:path:line / CMD-ID / reason]` | [State machine & invariants] |
| 3 | Authentication & Sessions | [COVERED \| N/A \| BLOCKED] | `[repo:path:line / CMD-ID / reason]` | [Notes] |
| 4 | Authorization & RBAC | [COVERED \| N/A \| BLOCKED] | `[repo:path:line / CMD-ID / reason]` | [Notes] |
| 5 | Input & Output Safety | [COVERED \| N/A \| BLOCKED] | `[repo:path:line / CMD-ID / reason]` | [Notes] |
| 6 | Evidence & File Handling | [COVERED \| N/A \| BLOCKED] | `[repo:path:line / CMD-ID / reason]` | [Notes] |
| 7 | Data & Privacy (PII) | [COVERED \| N/A \| BLOCKED] | `[repo:path:line / CMD-ID / reason]` | [Notes] |
| 8 | AI & Model Security | [COVERED \| N/A \| BLOCKED] | `[repo:path:line / CMD-ID / reason]` | [Notes] |
| 9 | AI Quality & Governance | [COVERED \| N/A \| BLOCKED] | `[repo:path:line / CMD-ID / reason]` | [Notes] |
| 10 | RAG & Chatbot Provenance | [COVERED \| N/A \| BLOCKED] | `[repo:path:line / CMD-ID / reason]` | [Notes] |
| 11 | API & Contract Compatibility | [COVERED \| N/A \| BLOCKED] | `[repo:path:line / CMD-ID / reason]` | [Notes] |
| 12 | Database & Migrations | [COVERED \| N/A \| BLOCKED] | `[repo:path:line / CMD-ID / reason]` | [Notes] |
| 13 | Frontend UI States | [COVERED \| N/A \| BLOCKED] | `[repo:path:line / CMD-ID / reason]` | [5 UI states verified] |
| 14 | Accessibility (WCAG 2.1 AA) & UX | [COVERED \| N/A \| BLOCKED] | `[repo:path:line / CMD-ID / reason]` | [Notes] |
| 15 | Performance & Resilience | [COVERED \| N/A \| BLOCKED] | `[repo:path:line / CMD-ID / reason]` | [Notes] |
| 16 | Observability & Audit Log | [COVERED \| N/A \| BLOCKED] | `[repo:path:line / CMD-ID / reason]` | [Correlation ID check] |
| 17 | Infrastructure & Containers | [COVERED \| N/A \| BLOCKED] | `[repo:path:line / CMD-ID / reason]` | [Notes] |
| 18 | CI & Supply Chain | [COVERED \| N/A \| BLOCKED] | `[repo:path:line / CMD-ID / reason]` | [Notes] |
| 19 | Dependencies & Licenses | [COVERED \| N/A \| BLOCKED] | `[repo:path:line / CMD-ID / reason]` | [Notes] |
| 20 | Testing Quality | [COVERED \| N/A \| BLOCKED] | `[repo:path:line / CMD-ID / reason]` | [Notes] |
| 21 | Maintainability & Hygiene | [COVERED \| N/A \| BLOCKED] | `[repo:path:line / CMD-ID / reason]` | [Notes] |
| 22 | Backup & Recovery | [COVERED \| N/A \| BLOCKED] | `[repo:path:line / CMD-ID / reason]` | [Notes] |

*Rule: Every domain marked COVERED must provide verifiable evidence refs. Every domain marked N/A must state an explicit applicability reason. Zero default passes.*

---

## 3. Developer Craftsmanship Gate Ledger

| Craftsmanship Dimension | Status | Key Evidence / Observations | Findings |
|---|---|---|---|
| A. Naming & Semantic Clarity | [PASS \| WARN \| FAIL \| N/A] | `[observations]` | [None \| F-01] |
| B. Function & Method Design | [PASS \| WARN \| FAIL \| N/A] | `[observations]` | [None \| F-02] |
| C. Frontend Component Boundaries | [PASS \| WARN \| FAIL \| N/A] | `[observations]` | [None] |
| D. Frontend State & Type Safety | [PASS \| WARN \| FAIL \| N/A] | `[observations]` | [None] |
| E. Backend Layering & Async | [PASS \| WARN \| FAIL \| N/A] | `[observations]` | [None] |
| F. Security Craftsmanship | [PASS \| WARN \| FAIL \| N/A] | `[observations]` | [None] |
| G. Duplication & Abstraction | [PASS \| WARN \| FAIL \| N/A] | `[observations]` | [None] |
| H. Documentation & Comments | [PASS \| WARN \| FAIL \| N/A] | `[observations]` | [None] |

---

## 4. Actionable Task-Related Findings

*(If zero findings, state: "No task-related findings detected.")*

### [FINDING-ID]: [Brief Title]
- **Domain**: [Domain Name]
- **Severity**: `[P0 | P1 | P2 | P3]`
- **Status**: `[CONFIRMED | PROBABLE]`
- **Scope Classification**: `[INTRODUCED_BY_TASK | EXPOSED_BY_TASK | REQUIRED_DEPENDENCY]`
- **Location**: `[repository/path/to/file:line]`
- **Rule / Requirement**: `[e.g. NFR-SEC-004 / SPEC-E01 Section 3]`
- **Trigger / Safe Reproduction**: `[Steps to trigger the issue]`
- **Observed Behavior**: `[What happens currently]`
- **Expected Behavior**: `[What should happen according to specification]`
- **Remediation**: `[Smallest effective fix proposal]`
- **Required Regression Test**: `[Specific test to add]`

---

## 5. Pre-Existing / Out-of-Scope Findings (Backlog Candidates)

*(Pre-existing findings in legacy unmodified files are recorded here and DO NOT cause this task audit to fail)*

| ID | Domain | Severity | Location | Summary & Recommended Task |
|---|---|---|---|---|
| PRE-01 | [Domain] | P2 | `[path:line]` | [Issue description -> Target backlog task] |

---

## 6. Automated Verification Evidence

| Command ID | Repository | Exact Command | Exit Code | Result | Pass/Fail/Skip |
|---|---|---|---|---|---|
| [CMD-ID] | [repo] | `[command]` | [0/1] | [EXECUTED / NOT_RUN / BLOCKED] | [N pass / N fail / N skip] |

---

## 7. Security Skills Integration Log

- **Candidate Skills Discovered**: `[List from find-skill or 'None']`
- **Execution Mode**: `[APPROVED_SKILL_EXECUTION | SECURITY_SKILL_FALLBACK]`
- **Fallback Status**: `[Active (SECURITY_SKILL_FALLBACK) - Full 22-domain built-in checklist enforced]`

---

## 8. Publishing Gate Notice

> **PUBLISHING POLICY ENFORCEMENT**:
> - An audit verdict of `PASS` or `PASS_WITH_WARNINGS` **NEVER** automatically pushes to a remote repository or creates a PR.
> - **DuyTan / TanPhat**: Must use task branch and pull request. Billy must review and approve every PR.
> - **Billy (Tech Lead)**: Direct push to main is permitted ONLY after a new explicit user command, verified commit SHA matching this audit, green CI on task branch, and clean synced main.
