---
name: auto-task
version: "2.0.0"
description: "Scan tasks owned by the local member (.agent/member.local.yaml) whose dependencies are DONE, and orchestrate pick-task -> independent audit-task -> safe-git-pr. Pauses between tasks by default; --auto loops after PR merge confirmation while preserving Gate A, Gate B, and 2-turn PR gates. Supports --dry-run and --epic <E??>."
compatibility: "Requires Python 3.10+, git, and a project workspace configured via .agent/team.yaml."
---

# auto-task — Member-Scoped Task Loop Orchestrator

**Portability:** Resolve `<skill-root>` as the absolute directory containing this `SKILL.md`, and run bundled scripts by absolute path.

`/auto-task` scans `<docs_root>/agent-work/TASKS.md` (resolved via `.agent/team.yaml`) for the member configured in `.agent/member.local.yaml`, filters out tasks with unmet dependencies or active blockers, and drives each chosen task through `pick-task` $\rightarrow$ independent `audit-task` $\rightarrow$ `safe-git-pr`.

## Invocation Contract

```text
/auto-task                  # Scan, pick 1 task, run pick -> audit -> PR, then STOP
/auto-task --auto           # Same per-task gates; after PR merges to main, pull & advance automatically
/auto-task --dry-run        # Read-only scan report (Eligible / Needs Check / Blocked); zero mutations
/auto-task --epic E07       # Scope scan to one Epic (combinable with --auto or --dry-run)
```

## Non-Negotiable Safety Gates

1. **Per-task gates stay intact (even with `--auto`):** Never auto-approve Gate A (`SPEC-<EPIC>.md`), Gate B (`plans/<TASK-ID>.md`), new third-party dependencies, or Phase 2 PR creation (`safe-git-pr` always stops after pushing and waits for explicit approval in a new turn).
2. **Dependencies must be `DONE`:** Never pick a task whose formal dependencies (`TASK-*`, `E??-???`, `SPEC-E??`, `E??`, `E??–E??`) are not `✅ DONE`. For free-text dependencies (`needs_check`), verify against preceding tasks in the same Epic; if uncertain, treat as blocked and ask.
3. **Wait for PR merge before advancing:** Under `--auto`, after Task A's PR is created, report the PR URL and pause until the user confirms the PR has merged into `main`, then fast-forward `main` before scanning for Task B.
4. **Independent audit:** Always execute `audit-task` in a fresh read-only subagent context. Never self-audit in the implementing context.

---

## Workflow

### Step 0: Skill Version Gate & Project/Team Config Gate (No Silent Fallback)
0. **Version Gate (v2.0.0)**: Verify this skill matches `MANIFEST.json` (and `origin/main` when online):
   ```bash
   python3 <skill-repo>/resources/scripts/check_skill_version.py --skill auto-task --installed-skill-md <skill-root>/SKILL.md
   ```
   On mismatch, **STOP** and ask the user in plain Vietnamese to run `./update.sh` (or `.\update.ps1` on Windows; `git pull && ./update.sh` when `origin/main` is newer). On `OFFLINE_WARNING` after Tier 1 passes, continue and disclose it.
   - **Communication & Questions**: Follow [`resources/references/communication-and-questions.md`](../../resources/references/communication-and-questions.md) for plain-Vietnamese 3-part updates and **Vấn đề → 3 hướng A/B/C → Đề xuất** questions.
   - Supports `--epic ADHOC` to scan ad-hoc tasks (`TASK-{AD,BUG,HF,CH}-YYYYMMDD-<hex4>`) created via `create-task`.
1. Check `<workspace-root>/.agent/team.yaml`.
2. If `.agent/team.yaml` is missing (or `scan_tasks.py` returns `MISSING_TEAM_CONFIG`):
   - **STOP** and NEVER silently fall back to hardcoded project defaults.
   - Run `python3 <skill-root>/scripts/workspace_state.py --scan --workspace <workspace-root>` to inspect repos and docs on disk.
   - Ask the user to confirm `project_name`, `docs_root`, `kb_root` (optional), `topology`, `repositories` (`name`, `path`, `role`, `gates`), and `members` (`member_id`, `display_name`, `role`, `ai_agents`), then write `.agent/team.yaml` immediately.

### Step 1: Parse Flags & Resolve Identity & Project
1. Parse optional flags: `--auto`, `--dry-run`, and `--epic <E??>`.
2. Check `<workspace-root>/.agent/member.local.yaml`. If missing (or missing `project_name` / `member_id`), read `project_name` and the `members` roster from `.agent/team.yaml` and ask the user once to select/confirm their member profile and active `ai_agent`. Write the gitignored `.agent/member.local.yaml` per `pick-task/references/local-identity.md` before scanning.

### Step 2: Sync Docs State & Run Scanner
1. Inspect the `<docs_root>` Git state (`git status --porcelain`, `git branch --show-current`):
   - If clean and on `main`, run `git -C <docs-repo> fetch origin && git -C <docs-repo> pull --ff-only origin main` (stop and report if diverged).
   - If on an active task branch (mid-flight work) or dirty, leave the working tree untouched and note the branch.
2. Run the deterministic scanner:
   ```bash
   python3 <skill-root>/scripts/scan_tasks.py --workspace <workspace-root> [--epic <E??>] --json
   ```
3. Present a concise summary table of **Mid-Flight**, **Eligible**, **Needs Check**, and **Blocked** (with reasons).
4. If `--dry-run` is set, **STOP here**.

### Step 3: Semantic Dependency Gate & Task Selection
1. For any candidate in `needs_check` that would outrank or join `eligible`, inspect the referenced preceding tasks in that Epic (and `SPEC-<EPIC>.md` if present). Promote only if every implied prerequisite is `✅ DONE`; otherwise keep it excluded and state why.
2. Check actionable candidates (`mid_flight` first, then `eligible`):
   - **0 candidates:** Report why remaining owned tasks are blocked and **STOP**.
   - **Normal mode (no `--auto`) and $\ge 2$ candidates:** Prompt via `ask_question` with the #1 priority candidate first and prefixed `(Recommended)`.
   - **`--auto` mode (or exactly 1 candidate):** Select the #1 priority candidate automatically and announce it.

### Step 4: Execute Task Lifecycle by Entry Status
Consult `references/workflow-state-machine.md` for exact transitions:

1. **Implementation / Remediation (`READY`, `BACKLOG`, `IN_PROGRESS`, `PAUSED`, `SPEC_DRAFT`, `AWAITING_APPROVAL`, `APPROVED`, `AUDIT_FAIL`):**
   - Execute the full `pick-task <TASK-ID>` workflow (Gate A, Gate B, TDD, local quality gates, task-scoped pre-commit review, local commit, `audit_preflight.py --run-gates`).
   - Wait at every required human gate inside `pick-task` before proceeding.
   - Once `pick-task` reaches `IMPLEMENTED_AWAITING_AUDIT`, continue directly to **Substep 2** below.
2. **Independent Audit (`IMPLEMENTED_AWAITING_AUDIT`):**
   - Dispatch a fresh read-only subagent (`invoke_subagent`) to run the `audit-task <TASK-ID>` 7-phase verification against HEAD (strictly no production code edits by the auditor).
   - Record the immutable attempt directory (`audit_runner.py` -> `<docs-repo>/agent-work/audits/<TASK-ID>/attempt-<NNN>/`) and commit the `<docs-repo>` audit checkpoint if required by `audit-task`.
   - **On `AUDIT_FAIL`:** Loop back to **Substep 1** (`pick-task <TASK-ID>` remediation), which drafts a focused remediation plan and **STOPS at Gate B** for human approval.
   - **On `BLOCKED` or `STALE`:** Report the blocker/state mismatch and **STOP**.
   - **On `PASS` or `PASS_WITH_WARNINGS` (`READY_TO_PUBLISH`):** Continue to **Substep 3**.
3. **Publish (`READY_TO_PUBLISH`):**
   - Execute `safe-git-pr` across the task's affected repositories:
     - Phase 1: `mark_task_done.py`, stage scoped files, run `safe_push.py --dry-run` and `safe_push.py`, report push receipt, and **STOP the turn** (`AWAITING_PR_APPROVAL`).
     - Phase 2 (after explicit user approval in a new message): run `safe_pr.py --check` and `safe_pr.py --approved ...`, then report the created PR URL(s).

### Step 5: Between-Task Loop Gate
- **Without `--auto`:** Report the completed PR URL(s) and **STOP**.
- **With `--auto`:** Report the completed PR URL(s) and pause with a clear prompt asking the user to confirm once the PR(s) are merged into `main`.
  - After the user confirms merge: verify `main` is updated (`git fetch origin && git checkout main && git pull --ff-only origin main` on `<docs-repo>` and affected clean code repos), then return to **Step 2** for the next task.
