---
task_id: [TASK-ID]
classification: [LIGHT | MEDIUM | HEAVY | CRITICAL]   # from classify_change.py; may be raised, never lowered
repos: [comma-separated repository directories]
declared_files: [repo:path or repo:glob, comma-separated; every production file the task will change]
kb_impact: [NONE | VERIFY_ONLY | UPDATE_REQUIRED]
kb_files: [repo:path, comma-separated, or empty]
new_dependencies: [none | package names]
pg_container: [not_needed | allowed]
---

# Implementation Plan: [TASK-ID] — [Task Title]

| Task Metadata | Details |
|---|---|
| **Task ID** | [TASK-ID] |
| **Epic** | [E00…E16] |
| **Domain Lead** | [Billy \| DuyTan \| TanPhat] |
| **Assignee** | [member_id] |
| **Support** | [Named members or None] |
| **Target Repositories** | [`smart5-backend` \| `smart5-frontend` \| `smart5-gateway` \| `smart5-docs`] |
| **Task Branch** | `task/<lowercase-task-id>-<short-slug>` |
| **Governing Spec** | `SPEC-E[XX]` (Approved SHA: `[spec_hash]`) |
| **Status** | [DRAFT \| AWAITING_APPROVAL \| APPROVED] |

---

## 1. Pre-Implementation Investigation Evidence

### Documents Consulted
- [x] `smart5-kb/START_HERE.md` + Core Pack + Domain Pack (`KB_READ_RECEIPT` emitted)
- [x] Base `main` branch synchronized and pulled from remote `origin` via `sync_main.py`
- [x] `smart5-docs/agent-work/TASKS.md` (Status confirmed, dependencies met)
- [x] `smart5-docs/agent-work/CURRENT.md` (No concurrent blocking task)
- [x] `smart5-docs/agent-work/DECISIONS.md` (Relevant architectural decisions reviewed)
- [x] `smart5-docs/agent-work/QUESTIONS.md` (Confirmed zero open blockers for this task)
- [x] `smart5-docs/agent-work/HANDOFF.md` (Prior task handoff context integrated)
- [x] `smart5-docs/requirements/...` (Traced requirements verified)
- [x] `smart5-docs/specs/SPEC-E[XX].md` (Governing specification verified)

### Codebase Entrypoints & Callers Inspected
- `[repo/path/to/entrypoint:line]` — [Role and relevance]
- `[repo/path/to/caller:line]` — [Consumer of this API or component]

### Identified Invariants to Protect
- [e.g. Traefik /api routing prefix preservation]
- [e.g. Strict network isolation: frontend never accesses internal_net]
- [e.g. No plaintext passwords or tokens in code/logs]

---

## 2. Step-by-Step TDD Implementation Plan (with Micro-Reviews)

### Step 1: Test Scaffolding (Red Phase)
- **Objective**: Write failing automated tests specifying the desired behavior.
- **Files to create/modify**:
  - `[repo]/tests/...`
- **Expected failure**: `[Explain what will fail before implementation]`
- **Verification**: `[test command]` fails with expected error.

### Step 2: Core Implementation (Green Phase)
- **Objective**: Implement minimal compliant logic to make tests pass.
- **Files to create/modify**:
  - `[repo]/src/...`
- **Logic**:
  - [Describe specific functions, classes, models, or components]
- **Verification**: `[test command]` passes.
- **Micro-Review Checkpoint**: Verify contract assertiveness, zero facade tests, strict typing (no `Any`), and clean code.

### Step 3: Integration & UI States / Contracts (Refactor Phase)
- **Objective**: Wire up components, verify error envelopes, ensure all UI states (loading, error, empty) and edge cases are handled.
- **Verification**: Integration test suite passes.
- **Micro-Review Checkpoint**: Verify architectural layering (`app/api/` vs `app/modules/`), error envelope fidelity (`X-Correlation-ID`), and accessibility.

---

## 3. Task-Scoped Code Review & Risk Audit Preflight Plan

Before creating the local commit, execute task-scoped review and risk preflight via `task_reviewer.py`:
- **Scoped Diff Targets**: `[List exact files and repositories to inspect]`
- **Craftsmanship Invariants**:
  - [x] Zero AI attribution in code comments or commit messages
  - [x] Strict typing: zero `Any` in Python / TypeScript
  - [x] Safe error envelopes (`Smart5ApiError`, `X-Correlation-ID`)
  - [x] Architectural layering respected
- **Targeted Audit Domains (Risk Preflight)**:
  - [e.g. Authentication & Sessions / Frontend UI States / Data & Privacy]
- **Review Evidence Location**:
  `smart5-docs/agent-work/reviews/[TASK-ID]/review-attempt-001.md`
- **Remediation Gate**: Zero open P0, P1, or P2 findings required to achieve `APPROVED_TO_COMMIT`.

---

## 4. Dependencies, Tooling & KB Impact Check

- **New Third-Party Dependencies Required**: [NONE | List of packages]
  - *Note*: If ANY new package is needed, STOP and obtain explicit Billy approval before modifying `pyproject.toml` or `package.json`.
- **Approved by Billy**: [YES / N/A]

```text
KB Impact: NONE | VERIFY_ONLY | UPDATE_REQUIRED
Affected KB IDs/files: <list or none>
Reason: <why>
Evidence required: <tests, approved decision, source commit, audit result>
```

---

## 5. Local Quality Gates Execution Plan

Before creating the local task commit, the following quality gates must pass cleanly:
```bash
# Backend (if affected):
uv run ruff check .
uv run ruff format --check .
uv run pytest

# Frontend (if affected):
npm run lint
npm run typecheck
npm test
npm run build

# Gateway (if affected):
docker compose config --quiet
```

---

## 6. Commit Specification

- **Target Branch**: `task/<lowercase-task-id>-<short-slug>`
- **Commit Message Format**:
  `[TASK-ID] feat(scope): concise description of changes`
- **Publishing Rule**: LOCAL COMMIT ONLY. Do NOT push or create pull requests in this phase.

---

## 7. Plan Approval Record (Mandatory Gate)

> **GATE RULE**: The developer/agent CANNOT edit source code until the human assignee explicitly approves this plan in chat.

```yaml
approval_record:
  task_id: [TASK-ID]
  approver_member_id: [billy | duytan | tanphat]
  approver_role: [Tech Lead | AI Engineer | Frontend]
  approval_timestamp: [UTC ISO-8601, e.g. 2026-11-14T12:00:00Z]
  plan_content_sha256: [SHA-256 hash of this plan at approval time]
  approval_chat_message: "[Exact quote of user approval, e.g. 'Duyệt plan TASK-EXX-XXX']"
  status: APPROVED
```
