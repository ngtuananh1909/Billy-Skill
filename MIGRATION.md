# Migration Guide: Docs-First Jira Mirror

This document outlines the transition from legacy task workflows to the approved **Docs-First Jira Mirror** model.

---

## 1. Key Changes from Legacy Architecture

1. **Authority Inversion Removed**:
   - In legacy proposals, Jira was considered the source of task state.
   - **Current Model**: `<docs-repo>` (declared in `.agent/team.yaml`) is the sole source of truth for task ID, explicit hierarchy (`E00`–`E17`), planned owner, and evidence. Jira is downstream.
2. **Consolidation of Reconciliation**:
   - Legacy proposals had a separate `jira-reconcile` skill.
   - **Current Model**: Reconciliation is a native mode of `jira-sync`:
     ```text
     jira-sync reconcile
     ```
   - No separate `jira-reconcile` skill is retained.
3. **Complete Skill Isolation**:
   - Development skills (`pick-task`, `audit-task`, `safe-git-pr`, etc.) do not interact with Jira.
   - Jira unavailability never interrupts coding or testing.
4. **Token-Optimized Scoped Reading**:
   - `pick-task` reads only the governing Epic section and direct dependencies in `TASKS.md` rather than loading the full 150-task ledger.

---

## 2. Status Mapping Reference

| `<docs-repo>` Status | Jira Kanban Status | Notes |
| :--- | :--- | :--- |
| `BACKLOG` | `Backlog` | Identified, not yet active |
| `BLOCKED` | `Blocked` | Blocked on ambiguity or dependency |
| `READY` | `Ready` | Approved and implementable |
| `SPEC_DRAFT` | `Spec Review` | Specification under preparation |
| `AWAITING_APPROVAL`| `Spec Review` | Specification awaiting sign-off |
| `APPROVED` | `Ready` | Spec and plan approved |
| `IN_PROGRESS` | `In Progress` | Active development |
| `IMPLEMENTED_AWAITING_AUDIT` | `Audit` | Code committed, pending audit |
| `AUDIT_FAIL` | `Changes Requested` | Audit failed, rework needed |
| `READY_TO_PUBLISH` | `Ready for Acceptance` | Audit passed, ready for PR |
| `DONE` | `Done` | Work completed and merged |
| `PAUSED` | `Paused` | Deferred intentionally |

Any unmapped or unrecognized status is treated as `SKIPPED/BLOCKED`.
