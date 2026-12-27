---
name: safe-git-pr
version: "2.1.0"
description: "Safe two-phase Git publish. Intent /safe-git-pr [source-branch] [PR-base-branch]. Defaults: CURRENT branch for commit/push and main as PR base. NEVER commit or push main/master/default/base. Phase 1 commits and pushes ONLY a feature branch, REPORTS success and STOPS. Phase 2 creates GitHub PR ONLY after a NEW explicit user approval message. Reads repo knowledge-base and commit conventions; records pushed SHA and revalidates before PR."
compatibility: "Requires git, Python 3 and a configured remote; GitHub CLI gh for PR creation."
---


# /safe-git-pr [source-branch] [base-branch]

**Portability:** This is an Agent Skills standard skill. Commands written as `/name ...` describe the intent; invocation syntax varies by agent. Resolve `<skill-root>` as the absolute directory containing this `SKILL.md`, and invoke bundled scripts by absolute path (not from an assumed workspace CWD). If the agent lacks a shell or repository access, report this limitation and do not claim an operation completed. Never invoke a vendor-specific tool unless it satisfies the documented task and safety gates.

## Step 0: Skill Version Gate (Mandatory)

Verify this skill matches `MANIFEST.json` (and `origin/main` when online):
```bash
python3 <smart5-skill-repo>/resources/scripts/check_skill_version.py --skill safe-git-pr --installed-skill-md <skill-root>/SKILL.md
```
On mismatch, **STOP** and ask the user in plain Vietnamese to run `./update.sh` (or `.\update.ps1` on Windows; `git pull && ./update.sh` when `origin/main` is newer). On `OFFLINE_WARNING` after Tier 1 passes, continue and disclose it.
- **Communication & Questions**: Follow [`resources/references/communication-and-questions.md`](../../resources/references/communication-and-questions.md) — Phase 1 push report and Phase 2 PR questions use plain Vietnamese (**Đã chốt gì?** / **Sắp làm gì tiếp theo?** / **Cần bạn duyệt / Rủi ro?**).

## Argument contract — positional, exact

| Invocation | Source to commit/push | PR target |
|---|---|---|
| `/safe-git-pr` | current branch | `main` |
| `/safe-git-pr feat/login` | `feat/login` | `main` |
| `/safe-git-pr feat/login develop` | `feat/login` | `develop` |

- **Branch names are NOT repository names.** Resolve the selected Git checkout from the editor/context/CWD. In a multi-repository workspace with no clearly selected repo, STOP and ask which repo; do not commit across multiple repos or guess from names.
- `main` is the default PR base. If remote has no `main`, **STOP and ask for a base**, even when its default is `master`/`develop`. Never silently change PR destination.
- Empty first argument means *current branch* **unless protected**: if current is protected/default/base, create a descriptive new feature branch before committing and state that deviation. Never commit or push protected branches.
- Explicit source branch differs from current: if it is new, carefully create it after worktree inspection; if it already exists, only switch on a clean worktree without uncommitted changes and after confirming commit scope. Never automatically move changes across existing branches. Never delete/reset/rebase/merge to make the switch succeed.

## Permanent safety constraints

- **NEVER commit to or push `main`, `master`, `trunk`, verified remote default, or PR target base**, case-insensitively. Never force push, force-with-lease, push wildcard/all/mirror, remote branch deletion, alter branch protection, or auto-merge. Do not bypass hooks (`--no-verify`).
- **Git publish is 2 distinct user turns:** First invocation authorizes a scoped commit and feature-branch push. **REPORT the result and STOP. Do not invoke ANY PR creation tool in the same turn**, even if the initial message mentions PR creation. A **subsequent explicit user approval** (e.g. `Duyệt, tạo PR`) is required before phase 2.
- If push fails, show that clearly and **do not** create PR. If a user approves before a successful reported push, approval is invalid for PR creation.
- The mandatory pause is an agent instruction; no local script can cryptographically prove the user approved in chat. For enforcement independent of AI, enable GitHub Rulesets on `main` and limit token permissions.
- Do not publish secrets or unrelated files; no automatic `git add .` / `git add -A`, installation, deployment, DB migrations or destructive Git operations.

### Team Publishing Policy (Role Governance)
- Member identity and project context are resolved from `.agent/team.yaml` and uncommitted `.agent/member.local.yaml` (if missing, scan workspace and ask the user to record them rather than assuming defaults).
- **Standard Team Members**: Publish via task branch and pull request (`branch_and_pr_only: true`). Direct push to `main` is prohibited. Pull requests require peer/Tech Lead review and approval.
- **Tech Lead**: May merge approved pull requests. Direct push to `main` is permitted ONLY if project rules explicitly allow it and the exact commit SHA has a valid `PASS` audit report plus green CI on a clean, synced `main`. Otherwise always use the pull request workflow.

## Phase 1 — inspect, commit, push, **STOP**

1. Select **exactly one** Git repository; verify `git rev-parse --show-toplevel`. Read its `AGENTS.md`/`GEMINI.md` and applicable `knowledge-base`, ADRs, branch/commit conventions. Read `references/knowledge-base.md` if available.
2. Inspect `git status --porcelain=v1`, `git branch --show-current`, `git remote -v`, HEAD, upstream, `git diff`, `git diff --cached`, and untracked files; check for ongoing operations/conflicts. Decide source/base from positional arguments. Verify remote base exists. Don't stage/commit any unrelated or suspect files. Existing staged changes must be disclosed.
3. If current branch is protected, use `git switch -c feat/<meaningful-slug>` or `fix/<slug>` BEFORE committing; explicitly report new branch. If source differs from current, follow argument safety above. Check source is not base/default.
3.5. **Task Status Transition to DONE**: Before creating the publish commit, transition the active task in `<docs_root>/agent-work/TASKS.md` and `CURRENT.md` to `✅ DONE` using:
   ```bash
   python3 <skill-root>/scripts/mark_task_done.py --repo <exact-git-root>
   ```
   This ensures the task completion state is included in the commit and pushed directly to remote.
4. Stage **only intended explicit file paths** (`git add -- path1 path2`), run `git diff --cached --check` and review entire staged patch for secrets, generated files, large binaries, unintended changes. Use repo-prescribed lint/tests when safe. Honor knowledge-base conventions.
5. If staged patch is nonempty, create a focused Conventional Commit following `smart5-kb/core/CODING_AND_GIT_CONVENTIONS.md` (`<type>(<scope>): <imperative lowercase English> [AI]`, max 72 chars including ` [AI]`, no trailing period; put task/ticket ID in footer `Refs: TASK-E??-???`, never `[TASK-E??-???]` in the title; still forbid `Co-authored-by:` AI trailers and `Generated by AI` comments); don't amend or overwrite others' commits. Keep branch naming as `<member>-<YYYYMMDD>-<task_id>`. If there's no new change but unpushed commits exist, do **not** invent an empty commit: report that you are publishing existing commits. If no changes/commits to publish, STOP with status `NOTHING_TO_PUBLISH`.
6. Push **using the only allowed guarded helper** (never raw `git push`):

   ```bash
   python3 <skill-root>/scripts/safe_push.py --repo <exact-git-root> --base <base> --expected-branch <source> --expected-sha <HEAD-SHA> --dry-run
   python3 <skill-root>/scripts/safe_push.py --repo <exact-git-root> --base <base> --expected-branch <source> --expected-sha <HEAD-SHA>
   ```

   The script checks remote default and base, pushes only `HEAD:refs/heads/<current-feature-branch>` and records a push receipt containing repository, source, base, and confirmed remote SHA. It prints `RECEIPT=...`. If helper unavailable/blocked, STOP; never substitute a raw push.

7. **MANDATORY GATE — SEND A REPORT THEN STOP THIS TURN** using `references/push-report.md`. Include exact repo/source/base/commit SHA, files & commit message, tests, push confirmation and receipt path, proposed PR title/body/risks, and status `AWAITING_PR_APPROVAL`. Ask for approval. **Absolutely no `gh pr create`, GitHub connector PR creation, or other PR write in this phase.**

## Phase 2 — only on a NEW explicit user message approving PR

1. Confirm the new user message explicitly authorizes creating this PR for the reported repository/source/base/SHA. If target or commit changed, do not reuse approval; re-validate and report.
2. Load the original push receipt from the prior report; if missing, **do not assume pushed**. Reconcile the actual remote state and require a new safe-push receipt if needed.
3. Run read-only check (no approval flag needed):

   ```bash
   python3 <skill-root>/scripts/safe_pr.py --receipt <receipt-file> --check
   ```

4. Prepare a temporary PR body following the Vietnamese Section 9.2 template in `references/pr-template.md`. Include verified `Ticket:`, changes, repro/test steps, impact/rollback, screenshots/sample responses if UI/API changed, and the 6-item checklist. Match the PR title to Conventional Commits (max 72 chars, no trailing period); if any commit in the PR ends with `[AI]`, the PR title **must** also end with `[AI]`. Warn if the PR exceeds ~400 changed lines (excluding generated files). Double-check intended base branch.
5. **Only now** run PR creator with the approval flag:

   ```bash
   python3 <skill-root>/scripts/safe_pr.py --receipt <receipt-file> --approved --title '<descriptive title>' --body-file <path-to-reviewed-pr-body>
   ```

   The helper re-verifies local HEAD, remote SHA, default/base, GitHub repo identity, and duplicate open PRs. Never merge/approve PR automatically.
6. Return actual PR URL or blocker in chat response for user review. No additional notes or manual edits in `TASKS.md` table are required.

## Failure cases

- Multiple Git repos and none selected -> STOP, identify candidates.
- On `main` -> create feature branch before commit; **never push main**.
- No `main` for PR base -> STOP; don't silently target default.
- Source=base or source=remote default -> BLOCK.
- Dirty worktree while switching to an existing branch -> STOP; don't stash/reset automatically.
- Conflicts, detached HEAD, wrong remote, missing auth, Git hooks/tests fail, secret detected -> STOP and report.
- Server updated head SHA while awaiting approval -> STOP, get fresh scoped push receipt, ask for new PR approval.

**Server-side protection:** Global Rule and scripts are defense-in-depth, not absolute. Require PR to merge, CI/checks, restricted force push and bypass rights on GitHub.

## v4 additional enforcement

- The guarded helper **requires a completely clean worktree** (tracked and untracked) after staging/committing. If `.agent-context` files or other untracked files remain, disclose and resolve them intentionally; do not add them indiscriminately or use a blanket `git add -A`.
- It also rejects common protected families (`develop`, `release/*`, `support/*`, `production/*`, etc.) and optional repository policy `.agents/git-safety.json` with `protected_branches` glob patterns, for example `{ "protected_branches": ["qa", "preprod/*"] }`. An invalid policy blocks publish.
- Such local rules **cannot prove** all server-side branch rulesets or prevent the agent from ignoring the helper. Configure host-enforced protections and least-privilege credentials.
- Before announcing success, verify the worktree is clean, remote SHA matches and receipt exists. `safe_pr.py --check` repeats these assertions before PR creation.
