# auto-task Workflow State Machine & Subagent Contracts

## 1. Status-to-Action Routing Table

| Ledger Status | Priority Tier | Entry Skill | Expected Exit Status | Next Step |
|---|---|---|---|---|
| `🚀 READY_TO_PUBLISH` | Mid-flight #1 | `safe-git-pr` | `✅ DONE` (on PR branch) | Create PR (2-turn), then Step 5 |
| `🧪 IMPLEMENTED_AWAITING_AUDIT` | Mid-flight #2 | `audit-task` (read-only subagent) | `🚀 READY_TO_PUBLISH` or `❌ AUDIT_FAIL` | `safe-git-pr` on PASS; `pick-task` on FAIL |
| `❌ AUDIT_FAIL` | Mid-flight #3 | `pick-task <TASK-ID>` | `🧪 IMPLEMENTED_AWAITING_AUDIT` | Independent `audit-task` |
| `🆗 APPROVED` / `⏳ AWAITING_APPROVAL` / `📝 SPEC_DRAFT` / `🔄 IN_PROGRESS` / `⏸️ PAUSED` | Mid-flight #4–8 | `pick-task <TASK-ID>` | `🧪 IMPLEMENTED_AWAITING_AUDIT` | Independent `audit-task` |
| `🟢 READY` | New #1 (by Epic) | `pick-task <TASK-ID>` | `🧪 IMPLEMENTED_AWAITING_AUDIT` | Independent `audit-task` |
| `📥 BACKLOG` | New #2 (by Epic) | `pick-task <TASK-ID>` | `🧪 IMPLEMENTED_AWAITING_AUDIT` | Independent `audit-task` |
| `⛔ BLOCKED` | Excluded | — | — | Clear `QUESTIONS.md` / blockers first |

## 2. Independent Subagent Audit Contract

When dispatching `invoke_subagent` for `audit-task <TASK-ID>`:
1. **Fresh Context & Read-Only Scope:** The subagent must not be the same context that wrote the implementation, and must not edit any production code.
2. **Inputs Passed to Subagent:** `<TASK-ID>`, `<workspace-root>`, `<audit-task skill path>`, and the target repository commit SHAs from `TASKS.md`.
3. **Subagent Deliverable:** Executes `audit_preflight.py`, `resolve_task_scope.py`, 22-domain & Developer Craftsmanship A–H inspection, quality-gate capture (`capture_command_evidence.py`), `validate_audit_evidence.py`, `derive_verdict.py`, and `render_audit_report.py`.
4. **Main Agent Finalization:** Main agent runs (or verifies) `audit_runner.py --task-id <TASK-ID> --workspace <workspace-root> ...` to write the immutable `smart5-docs/agent-work/audits/<TASK-ID>/attempt-<NNN>/` directory and update `TASKS.md`.

## 3. `--auto` Merge-Wait Protocol

Because `mark_task_done.py` marks `TASKS.md` as `✅ DONE` on the task's feature branch and `sync_main.py` always branches from `main`:
1. After `safe-git-pr` Phase 2 returns the PR URL(s), pause and ask:
   > "Đã tạo PR cho `<TASK-ID>`. Khi anh merge PR vào `main` xong, nhắn em `tiếp tục` (hoặc `đã merge`) để em pull `main` và chạy task kế tiếp nhé."
2. When the user confirms merge:
   - Verify affected clean code repos and `smart5-docs` can switch to `main` and `git pull --ff-only origin main`.
   - Confirm `<TASK-ID>` is `✅ DONE` in `smart5-docs/agent-work/TASKS.md` on `main` (if not yet merged, report and keep waiting rather than proceeding on stale state).
   - Re-run `scan_tasks.py` and continue the loop.
