---
name: pick-task
description: "Claim, specify, plan, implement or resume a Smart5 task. Enforces clean worktree, atomic remote claim, pre-reading of docs/code, mandatory human approval gates for SPEC and task plan, TDD implementation, and local task commit."
compatibility: "Requires Python 3.10+, git, and Smart5 multi-repo structure with smart5-docs."
---

# pick-task <TASK-ID>

**Portability:** This is a standard Agent Skills workflow skill. Resolve `<skill-root>` as the absolute directory containing this `SKILL.md`.
The command `pick-task <TASK-ID>` claims, verifies, specifies, plans, implements, or resumes the exact Smart5 task ID supplied by the user.

## Invocation Contract

```text
pick-task <TASK-ID>
# Example: pick-task TASK-E00-006
```

- Explicit invocation serves as user authorization to claim that exact task. No secondary claim prompt is needed.
- Resuming a paused or blocked task uses the identical command `pick-task <TASK-ID>`.
- The skill never invents a task or selects an alternate task. If the requested task is invalid, completed (`DONE`), blocked, or claimed by someone else, the skill stops immediately and reports the reason.

---

## 10-Step Workflow Lifecycle

### Step 1: Member Identity Resolution
1. Check for uncommitted local profile at `.agent/member.local.yaml`.
2. If missing, prompt the member once in chat:
   > "Chưa tìm thấy cấu hình danh tính cục bộ `.agent/member.local.yaml`. Bạn là ai trong team Smart5? (1: Billy - Backend/Tech Lead, 2: DuyTan - AI Engineer, 3: TanPhat - Frontend)"
3. Write `.agent/member.local.yaml` with `member_id`, `display_name`, and `role`. Never commit this file. Refer to `references/local-identity.md`.

### Step 2: Preflight Verification & Task Eligibility
1. Verify clean Git status across all repositories (`smart5-backend`, `smart5-frontend`, `smart5-gateway`, `smart5-docs`).
   - If any repository has unstaged changes, untracked files, conflicts, or ongoing Git operations, STOP immediately. Do NOT auto-stash or auto-reset.
2. Validate task existence and status using the validator helper:
   ```bash
   python3 <skill-root>/scripts/task_validator.py \
     --tasks-file smart5-docs/agent-work/TASKS.md \
     --task-id <TASK-ID> \
     --member-id <member_id> \
     --questions-file smart5-docs/agent-work/QUESTIONS.md
   ```
   - If task status is `DONE`, STOP: task is already completed.
   - If task is actively `IN_PROGRESS` by another claimant, STOP: double claims are prohibited.
   - If task is `BLOCKED`, STOP: resolve blockers in `QUESTIONS.md` before claiming.

### Step 3: Atomic Concurrency Claim
Prevent double claims across multiple clones or agents using atomic file creation:
```bash
python3 <skill-root>/scripts/atomic_claim.py \
  --claims-dir smart5-docs/agent-work/claims \
  --task-id <TASK-ID> \
  --member-id <member_id> \
  --action claim
```
If the lock already exists for another member, report the claimant and stop.

### Step 4: Repository & Branch Setup
1. Identify affected repositories from `smart5-docs/agent-work/TASKS.md` for this task.
2. In each affected repository, ensure latest local `main` is current, then create a task branch:
   ```bash
   git switch -c task/<lowercase-task-id>-<short-slug>
   ```
3. In `smart5-docs/agent-work/TASKS.md` and `CURRENT.md`:
   - Set `status: IN_PROGRESS`
   - Set `assignee: <member_id>`
   - Preserve domain `lead` (volunteers take `assignee` while `lead` remains accountable)
   - Record start timestamp.

### Step 5: Mandatory Pre-Implementation Reading (Token-Optimized Scoped Reading)
To conserve context window and prevent token bloat as tasks accumulate, NEVER load the entire backlog or historical logs into context. Prioritize Markdown structure and perform targeted reads:
1. **Target Epic in `TASKS.md`**: Read ONLY the specific Markdown section for the governing Epic (e.g. `## E00`, `## E01`) containing `<TASK-ID>` and its direct dependencies (`Depends on`). Do NOT read unrelated past or future Epics.
2. **Current state (`CURRENT.md`)**: Read the active sprint status table (~20 lines).
3. **Targeted Decisions & Questions**: In `DECISIONS.md` and `QUESTIONS.md`, read only entries relevant to the current Epic or affected repository.
4. **Latest Handoff (`HANDOFF.md`)**: Read only the most recent handoff entry or entries specifically mentioning `<TASK-ID>`.
5. **Governing Epic Specification**: Read only `smart5-docs/specs/SPEC-<EPIC>.md` for this task's Epic.
6. **Traced Requirements**: Read only the specific requirement file section referenced by the task.
7. **Codebase Context**: Read entrypoints, callers, API schemas, and existing tests in affected repositories.

### Step 6: Blocker Escalation
If any blocking ambiguity, contradictory requirement, or unsatisfied dependency is discovered during pre-reading:
1. Append the question to `smart5-docs/agent-work/QUESTIONS.md` with status `BLOCKING`.
2. Update task status to `BLOCKED` in `TASKS.md`, `CURRENT.md`, and `HANDOFF.md`.
3. Present the blocking question in the chat and **STOP**. Do not guess or proceed with code changes.

### Step 7: Specification Gate (Mandatory Human Sign-off)
1. If the governing epic specification `SPEC-<EPIC>.md` is missing, incomplete, or requires amendment:
   - Draft or update `smart5-docs/specs/SPEC-<EPIC>.md` following `references/spec-template.md`.
   - Compute the SHA-256 content hash of the draft.
   - Present the spec summary and hash in chat.
   - **MANDATORY GATE — STOP**: Wait for explicit human approval in chat (e.g. *"Duyệt SPEC-E00"*).
   - Record approval block: `approver_member_id`, UTC timestamp, and `spec_content_sha256`.

### Step 8: Implementation Plan Gate (Mandatory Human Sign-off)
1. Draft a detailed, testable task implementation plan at:
   `smart5-docs/agent-work/plans/<TASK-ID>.md` following `references/plan-template.md`.
2. Include ordered TDD steps (Red, Green, Refactor), affected files, and quality gates.
3. Check dependencies: If ANY new third-party dependency is required, record that Billy's approval is mandatory.
4. Compute the SHA-256 hash of the plan file.
5. Present the plan in chat and **MANDATORY GATE — STOP**:
   > Wait for the human assignee's explicit chat message (e.g. *"Duyệt plan <TASK-ID>"*).
6. Record approval block: `approver_member_id`, UTC timestamp, and `plan_content_sha256`.

### Step 9: TDD Implementation & Quality Gates
1. Implement changes in small test-driven batches:
   - Write failing automated test (Red).
   - Implement minimal code to pass test (Green).
   - Refactor and ensure all UI states (loading, empty, error), error envelopes, and a11y standards are satisfied.
2. If new dependencies are needed, verify Billy approved them before editing package manifests.
3. Run local quality gates:
   - Backend: `uv run ruff check .` && `uv run ruff format --check .` && `uv run pytest`
   - Frontend: `npm run lint` && `npm run typecheck` && `npm test` && `npm run build`
   - Gateway: `docker compose config --quiet`

### Step 10: Local Task Commit & Checkpoint
1. Stage only the intended files for this task.
2. Create one local commit mentioning `[TASK-ID]`:
   ```bash
   git commit -m "[<TASK-ID>] feat(<scope>): <concise description>"
   ```
3. Update task status in `TASKS.md` to `IMPLEMENTED_AWAITING_AUDIT`.
4. Record implementation commit SHA in `TASKS.md` and `CURRENT.md`.
5. Update `HANDOFF.md`.
6. **MANDATORY COMPLETION — STOP**:
   - Inform the user that implementation is complete and awaiting audit.
   - Instruct user to run: `audit-task <TASK-ID>`.
   - **NEVER PUSH TO REMOTE** in this skill.
