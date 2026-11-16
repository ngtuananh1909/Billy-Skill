---
name: audit-task
description: "Manually audit the exact local task commit SHA across every affected repository and documentation before publishing. Evaluates against 22 expanded domains, classifies findings P0-P3, integrates security skills via find-skill with fallback, and generates immutable attempt reports."
compatibility: "Requires Python 3.10+, git, and Smart5 multi-repo structure with smart5-docs."
---

# audit-task <TASK-ID>

**Portability:** This is a standard Agent Skills verification skill. Resolve `<skill-root>` as the absolute directory containing this `SKILL.md`.
The command `audit-task <TASK-ID>` performs a thorough, evidence-led, manual audit of the exact local task commit SHA before code is published or merged.

## Invocation Contract

```text
audit-task <TASK-ID>
# Example: audit-task TASK-E00-006
```

- **Auditor Role**: Executed by the AI agent (with support from autonomous read-only audit subagents) operating on the local checkouts.
- **Audit Target**: The exact local commit SHA produced during `pick-task` implementation — NOT an uncommitted working tree or ephemeral chat memory.
- **Scope**: Every repository affected by the task (`smart5-backend`, `smart5-frontend`, `smart5-gateway`) plus `smart5-docs` changes. High-risk paths are inspected first.

---

## 22 Expanded Audit Domains

Audits evaluate the changes against the comprehensive 22-domain checklist documented in `references/audit-domains.md`:

1. **Requirements, Traceability & KB Drift**: SPEC and plan alignment; acceptance criteria coverage; `KB Impact` (`NONE` | `VERIFY_ONLY` | `UPDATE_REQUIRED`) verified and KB drift checked against `smart5-kb/`; no scope creep.
2. **Business Correctness**: State machine transitions, invariants, deadlines, idempotency, retries, concurrency.
3. **Authentication & Sessions**: OTP entropy, expiry (<= 5m), replay protection, rate limits, token rotation, cookies.
4. **Authorization & RBAC**: Capability and scope enforcement, IDOR defense, multi-tenant isolation, existence leakage.
5. **Input & Output Safety**: Pydantic validation, SQLi/XSS/SSRF/path traversal defense, safe generic error envelopes.
6. **Evidence & File Handling**: Magic byte MIME sniffing, 20 MB/file default (`DEC-011`, 200 MB/application, admin-adjustable to 100 MB with audit), presigned MinIO URLs with TTL, filename sanitization.
7. **Data & Privacy (PII)**: Student data minimization, masking in logs, current + 2 previous evidence versions + appeal legal hold (`DEC-012`), 14-day chat retention (`DEC-013`), synthetic test fixtures.
8. **AI & Model Security**: Direct/indirect prompt injection defense, system prompt leakage, model version pinning.
9. **AI Quality & Governance**: Five-Good Student evaluation rubric calibration, confidence bounds, human override, token budgets.
10. **RAG & Chatbot Provenance**: Authorized retrieval sources, chunk provenance citations, missing-source refusal.
11. **API & Contract Compatibility**: Traefik `/api` prefix preservation, `SPEC-E00` error envelope (`correlation_id` + `X-Correlation-ID`), OpenAPI drift.
12. **Database & Migrations**: Alembic forward/downgrade migration tests, indexes, constraints, optimistic locking.
13. **Frontend UI States**: Complete handling of Loading, Empty, Error (with correlation ID), Permission Denied, and Stale Version states; zero `any`.
14. **Accessibility (WCAG 2.1 AA) & UX**: Keyboard navigation, ARIA attributes, Academic Trust palette (`smart5-docs/DESIGN.md` v2.0.0: `#003870`, `#10BCD4`), no emoji clutter.
15. **Performance & Resilience**: Elimination of N+1 queries, pagination on lists, memory management, p95 < 2s target for 300 concurrent users (`NFR-PERF-001`).
16. **Observability & Audit Log**: Correlation ID propagation (`X-Correlation-ID`), structured logging, immutable audit trail.
17. **Infrastructure & Containers**: Network boundaries (`gateway_net` vs `internal_net`), internal ports unpublished, Traefik syntax.
18. **CI & Supply Chain**: Least privilege workflow tokens, pinned actions, verified lockfiles (`uv.lock`, `package-lock.json`).
19. **Dependencies & Licenses**: Inventory, vulnerability scan, license compatibility, mandatory Billy approval for additions.
20. **Testing Quality**: 100% pass on co-located unit/integration tests, negative edge cases, isolated test fixtures.
21. **Maintainability & Hygiene**: Ruff clean, ESLint clean, TypeScript clean, architectural layering respected.
22. **Backup & Recovery**: Database migration rollback verified, disaster recovery documentation intact.

---

## Security Skills Integration & Fallback Policy

1. When auditing security-sensitive domains (auth, RBAC, RAG, MinIO), the agent may discover candidate third-party security skills using `find-skill` (e.g. `security-best-practices`, `security-audit`, `owasp-llm`).
2. **10-Point Candidate Gate**: Candidate skills must be evaluated against Identity, Ownership, License, Contents, Permissions, Dependencies, Side Effects, Security Status, Compatibility, and Decision.
3. **Human Approval Gate**: Third-party skills CANNOT be executed or installed without explicit human assignee approval.
4. **Fallback Rule**: When no third-party skill is approved or installed, the audit executes the integrated 22-domain checklist and records:
   ```text
   Security Skill Mode: SECURITY_SKILL_FALLBACK
   ```

---

## Severity Classification & Verdict Gates

Findings are classified into 4 standardized tiers:
- **P0 (Critical)**: Exploitable vulnerability, secrets in code/logs, container isolation breach, data loss migration.
- **P1 (High)**: Missing auth/RBAC checks, contract breaks, unhandled runtime crashes, missing acceptance criteria.
- **P2 (Medium)**: Missing rate limiting, N+1 queries, unapproved dependencies, missing UI loading/empty states.
- **P3 (Low / Informative)**: Code style suggestions, cosmetic UI improvements, minor documentation typos.

### Gate Verdicts
| Verdict | Condition | Resulting Task State | Next Step |
|---|---|---|---|
| `PASS` | Full 22-domain coverage verified; zero task-related P0/P1/P2 findings. | `READY_TO_PUBLISH` | Stop and present report to user. |
| `PASS_WITH_LIMITED_COVERAGE` | Acceptance criteria and all high-risk paths pass; zero task-related P0/P1/P2; non-critical low-risk omissions explicitly enumerated. | `READY_TO_PUBLISH` | Stop and present report to user. |
| `AUDIT_FAIL` | At least one task-related P0, P1, or P2 finding, or missing required acceptance evidence. | `AUDIT_FAIL` | Stop. Return to `pick-task` for remediation. |
| `BLOCKED` | Missing required environment, test fixtures, or authority to verify claims. | `BLOCKED` | Record blocker in report and stop. |

*Pre-existing unrelated findings in unmodified legacy files are recorded separately for the project backlog and DO NOT fail the current task.*

---

## Immutable Audit Attempt Report

Every audit execution generates a new immutable report using the helper script:
```bash
python3 <skill-root>/scripts/audit_runner.py \
  --task-id <TASK-ID> \
  --commit-sha <HEAD-SHA> \
  --audits-dir smart5-docs/agent-work/audits \
  --security-skill SECURITY_SKILL_FALLBACK
```

The report is written to:
```text
smart5-docs/agent-work/audits/<TASK-ID>/attempt-<NNN>.md
```
The summary table in `smart5-docs/agent-work/TASKS.md` is updated with the latest verdict and attempt link.

---

## Remediation Loop on `AUDIT_FAIL`

If an audit fails:
1. Task state transitions to `AUDIT_FAIL`.
2. To remediate, the assignee re-invokes:
   ```text
   pick-task <TASK-ID>
   ```
3. The assignee reviews findings, renews SPEC and plan approvals for the fix, implements corrections, and creates a new task commit.
4. Any source modification completely invalidates prior audit verdicts and requires a full new audit attempt (`attempt-<NNN+1>.md`).

---

## Publishing Policy Enforcement

> **PERMANENT SAFETY GATE — ZERO AUTO-PUBLISH**:
> - An audit verdict of `PASS` or `PASS_WITH_LIMITED_COVERAGE` **NEVER** pushes to remote or creates a pull request automatically.
> - **DuyTan / TanPhat**: Must use task branch and pull request. Billy must review and approve every PR.
> - **Billy (Tech Lead)**: Direct push to main is permitted ONLY after a new explicit user command, audited exact commit SHA, green CI on task branch, and clean synced main.
