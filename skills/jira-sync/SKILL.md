---
name: jira-sync
version: "2.0.0"
description: "Docs-first Jira mirror and synchronization. smart5-docs is the authoritative source for task ID, hierarchy, status, and evidence; Jira is an idempotent mirror. Direction is strictly smart5-docs -> Jira. Dry-run by default; write requires explicit 'apply <approved-run-id>'."
compatibility: "Cross-platform. Operates via runtime Atlassian MCP or Antigravity TWG CLI. Does not block normal development skills when offline."
---

# jira-sync

**Portability:** Standard Agent Skills workflow skill.  
`jira-sync` maintains synchronization between **`smart5-docs`** (the single canonical source of truth for task ID, state, hierarchy, planned owner, and evidence) and **Jira `SMART5`** (a downstream synchronized mirror).

Direction is **strictly smart5-docs $\rightarrow$ Jira**. Jira edits are never imported into `smart5-docs`.

---

## Step 0: Skill Version Gate (Mandatory)

Verify this skill matches `MANIFEST.json` (and `origin/main` when online):
```bash
python3 <smart5-skill-repo>/resources/scripts/check_skill_version.py --skill jira-sync --installed-skill-md <skill-root>/SKILL.md
```
On mismatch, **STOP** and ask the user in plain Vietnamese to run `./update.sh` (or `.\update.ps1` on Windows; `git pull && ./update.sh` when `origin/main` is newer). On `OFFLINE_WARNING` after Tier 1 passes, continue and disclose it.
- **Communication & Questions**: Follow [`resources/references/communication-and-questions.md`](../../resources/references/communication-and-questions.md) for plain-Vietnamese approval summaries before `apply <approved-run-id>`.

## Semantic Invocation Interface

```text
jira-sync
jira-sync all
jira-sync <TASK-ID>
jira-sync reconcile
jira-sync apply <approved-run-id>
```

### Operational Modes
1. `jira-sync` / `jira-sync all`:
   - Evaluates all canonical tasks in `smart5-docs/agent-work/TASKS.md`.
   - Generates an immutable dry-run plan with a unique Run ID.
   - **Never writes to Jira or modifies docs.**
2. `jira-sync <TASK-ID>` (e.g. `jira-sync TASK-E00-006`):
   - Scoped dry-run for exactly one canonical task.
   - Generates an immutable dry-run plan for that task.
   - **Never writes to Jira.**
3. `jira-sync reconcile`:
   - Computes diffs and mismatches between `smart5-docs` and remote Jira state.
   - Reports drifts without proposing mutations or altering either side.
4. `jira-sync apply <approved-run-id>`:
   - **The only command permitted to perform Jira writes.**
   - Requires an exact, unexpired, previously generated Run ID explicitly approved by the human in chat.
   - Refuses stale operations, executes sequentially, verifies every write with immediate read-after-write, and stops immediately on first failure.

---

## Non-Negotiable Operational Invariants

1. **`smart5-docs` is Authoritative**:
   - Task ID, summary, explicit hierarchy, status, planned owner, and evidence originate in `smart5-docs`.
   - Direction is strictly `smart5-docs -> Jira`. Jira is a downstream mirror only and must never write to `smart5-docs` or `smart5-kb/`.
   - Normal development skills (`pick-task`, `audit-task`, `safe-git-pr`, `code-audit`, `code-review`, `project-orchestrator`, `project-init`, `project-skill-creator`) work independently and are never blocked when Jira or its connector is unavailable.
2. **Main Agent Only Writer**:
   - Subagents are strictly read-only.
   - Only the main agent may apply a Jira plan, commit code, or request user approvals.
3. **No Automatic Invocations**:
   - No development skill invokes `jira-sync` automatically. Synchronization is explicitly triggered by the user.
4. **Controlled Mirror Fields**:
   - Jira mirrors only: canonical task ID, summary, explicit issue type and parent, mapped status, planned owner, verified assignee, priority/evidence summary, generated Description, and source labels (`smart5-task`, `source-task-<id>`, `epic-<id>`).
   - Do NOT copy full SPECs, plans, or audit reports into Jira.
   - `jira-sync` fully owns the generated Description; human discussions and notes belong in Jira comments.
5. **Hierarchy and Status Mapping**:
   - Evaluated strictly against `config/smart5-docs-jira-status-map.json`.
   - Unknown status = `SKIPPED/BLOCKED`, never an invented transition.
   - Explicit docs hierarchy only (e.g. `## E00` section). Never infer an Epic solely from an E-code; missing or ambiguous parents are skipped and reported.
   - Docs `DONE` maps to Jira `Done`. If evidence appears incomplete, warn without substituting status or modifying docs.
6. **Owner Resolution**:
   - Planned Owner mirrors docs directly.
   - Billy may map to "Nguyễn Tuấn Anh" (or verified account ID) after verified lookup.
   - DuyTan and TanPhat remain Unassigned until verified identities exist.
   - Never create fake users or infer identities.
7. **Immutable Plans & Expiration**:
   - Every dry-run produces a timestamped plan with Run ID and 1-hour expiration.
   - Refuses stale operations if Jira state changed between dry-run and apply.
8. **Sequential Apply with Read-After-Write**:
   - Applies operations one by one.
   - Reads back state from Jira immediately to verify each write.
   - Updates `smart5-docs/agent-work/jira-mapping.json` and `TRACEABILITY.md` ONLY after verified writes.
   - Halts immediately on any write or verification failure.
   - Never auto-rolls back or deletes Jira issues. Reports exact partial state and remaining operations.
   - Appends audit entry to `smart5-docs/agent-work/jira-sync/audit.log`.

---

## Helper Execution

To run the dry-run engine:

```bash
# Dry-run all tasks
python3 <skill-root>/scripts/jira_sync.py all

# Dry-run a single task
python3 <skill-root>/scripts/jira_sync.py TASK-E00-006

# Reconcile mode
python3 <skill-root>/scripts/jira_sync.py reconcile

# Apply approved plan (Main agent only, after explicit approval)
python3 <skill-root>/scripts/jira_sync.py apply <approved-run-id>
```
