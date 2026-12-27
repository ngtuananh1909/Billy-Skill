---
name: pick-task
version: "2.1.0"
description: "Claim, specify, plan, implement or resume a project task. Enforces project config discovery (.agent/team.yaml), clean worktree, atomic claim, pre-reading of docs/code, mandatory human approval gates for SPEC and task plan, TDD implementation with micro-reviews, task-scoped pre-commit code review and risk audit, and local task commit."
compatibility: "Requires Python 3.10+, git, and a project task ledger configured in .agent/team.yaml."
---

# pick-task <TASK-ID>

**Portability:** This is a standard Agent Skills workflow skill. Resolve `<skill-root>` as the absolute directory containing this `SKILL.md`.
The command `pick-task <TASK-ID>` claims, verifies, specifies, plans, implements, or resumes the exact task ID supplied by the user.

## Invocation Contract

```text
pick-task <TASK-ID>
# Example: pick-task TASK-E00-006
```

- Explicit invocation serves as user authorization to claim that exact task. No secondary claim prompt is needed.
- Resuming a paused or blocked task uses the identical command `pick-task <TASK-ID>`.
- The skill never invents a task or selects an alternate task. If the requested task is invalid, completed (`DONE`), blocked, or claimed by someone else, the skill stops immediately and reports the reason.

---

## 11-Step Workflow Lifecycle

### Step 0: Skill Version Gate, Project & Team Discovery (Mandatory — No Hardcoded Defaults)
0. **Version Gate (v2.0.0)**: Verify this skill matches `MANIFEST.json` (and `origin/main` when online):
   ```bash
   python3 <skill-repo>/resources/scripts/check_skill_version.py --skill pick-task --installed-skill-md <skill-root>/SKILL.md
   ```
   On mismatch, **STOP** and instruct the user in plain Vietnamese to run `./update.sh` (or `.\update.ps1` on Windows; `git pull && ./update.sh` when `origin/main` is newer). On `OFFLINE_WARNING` after Tier 1 passes, continue and disclose the warning.
   - **Communication & Questions**: Follow [`resources/references/communication-and-questions.md`](../../resources/references/communication-and-questions.md) (technical artifacts in English; chat updates in plain Vietnamese with **Đã chốt gì?** / **Sắp làm gì tiếp theo?** / **Cần bạn duyệt / Rủi ro?**; every dev question uses **Vấn đề → 3 hướng A/B/C → Đề xuất**).
   - **Selective BMAD Pairing**: Consult [`resources/references/bmad-pairing.md`](../../resources/references/bmad-pairing.md) — `bmad-spec` (Gate A), `bmad-architecture` + `bmad-testarch-atdd` (`HEAVY`/`CRITICAL`), `bmad-build` + `bmad-walkthrough` (`MEDIUM`+ impl & plain-language dev review).
1. Check `<workspace-root>/.agent/team.yaml`.
2. **If `.agent/team.yaml` is missing (or incomplete):**
   - **STOP** and NEVER silently fall back to hardcoded project defaults or assume repository names.
   - Run the workspace scanner to discover git repos, docs folders, and tech stacks:
     ```bash
     python3 <skill-root>/scripts/workspace_state.py --scan --workspace <workspace-root>
     ```
   - Present the scan findings and **ask the user** to confirm/supply: `project_name`, `project_slug`, `docs_root`, `kb_root` (optional), `topology` (`monorepo` | `multi-repo`), `repositories` (`name`, `path`, `role`, `gates`), and `members` (`member_id`, `display_name`, `role`, `ai_agents`).
   - Write `.agent/team.yaml` immediately before continuing.
3. Let `<docs_root>` and `<repositories>` resolve from `.agent/team.yaml` for all subsequent steps.

### Step 1: Member Identity & Project Resolution
1. Check for uncommitted local profile at `.agent/member.local.yaml`.
2. If missing (or missing `project_name` / `member_id`):
   - Read `project_name`, `project_slug`, and the `members` list from `.agent/team.yaml` and ask the user once to select/confirm their member profile and active `ai_agent` (and confirm `project_name` if empty).
   - **Never silently hardcode a project name or member.**
3. Write `.agent/member.local.yaml` with `project_name`, `project_slug`, `member_id`, `display_name`, `role`, and `ai_agent`. Never commit this file. Refer to `references/local-identity.md`.

### Step 2: Preflight Verification & Task Eligibility
1. Verify clean Git status across all `<repositories>` declared in `.agent/team.yaml`.
   - If any repository has unstaged changes, untracked files, conflicts, or ongoing Git operations, STOP immediately. Do NOT auto-stash or auto-reset.
2. Validate task existence and status using the validator helper:
   ```bash
   python3 <skill-root>/scripts/task_validator.py \
     --tasks-file <docs_root>/agent-work/TASKS.md \
     --task-id <TASK-ID> \
     --member-id <member_id> \
     --questions-file <docs_root>/agent-work/QUESTIONS.md
   ```
   - If task status is `DONE`, STOP: task is already completed.
   - If task is actively `IN_PROGRESS` by another claimant, STOP: double claims are prohibited.
   - If task is `BLOCKED`, STOP: resolve blockers in `QUESTIONS.md` before claiming.

### Step 3: Atomic Concurrency Claim
Prevent double claims across multiple clones or agents using atomic file creation:
```bash
python3 <skill-root>/scripts/atomic_claim.py \
  --claims-dir <docs_root>/agent-work/claims \
  --task-id <TASK-ID> \
  --member-id <member_id> \
  --action claim
```
If the lock already exists for another member, report the claimant and stop.

### Step 4: Repository & Branch Setup (Automated Main Pull & Task Branch Creation)
1. **AUTOMATED REMOTE MAIN PULL & BRANCH SETUP**:
   Before drafting specifications (Step 7), implementation plans (Step 8), or writing any code (Step 9), run the integrated synchronization and branch creation helper:
   ```bash
   python3 <skill-root>/scripts/sync_main.py \
     --workspace <workspace-root> \
     --task-id <TASK-ID>
   ```
   This command automatically:
   - Verifies worktree cleanliness across all configured repositories.
   - Fetches and fast-forwards `main` from `origin` across affected repositories (and `<kb_root>` if configured).
   - Creates and checkouts the standardized task branch:
     `<member>-<YYYYMMDD>-<task_id>` (e.g. `<member>-20261119-task-e01-006`).
     - If the task already had an existing branch in `TASKS.md`, it branches off from that existing branch into the standardized format.
     - If starting fresh, it branches directly from the updated `main`.
   - Automatically updates `<docs_root>/agent-work/TASKS.md`:
     - Sets `Status: 🔄 IN_PROGRESS`
     - Sets `Assignee: <member_id>`
     - Sets `Branch: <branch_name>`
   - Updates `<docs_root>/agent-work/CURRENT.md` only when that file exists.
   - If local `main` has diverged or cannot be fast-forwarded (`git pull --ff-only`), the script stops immediately and reports to the user.

### Step 5: Mandatory Pre-Implementation Reading (Context Pack & Optional KB Gate)
Build a bounded reading pack for the task:
```bash
python3 <skill-root>/scripts/context_pack.py --task-id <TASK-ID> --workspace <workspace-root> --output context-pack.md
```
- Read the pack, the governing `SPEC-<EPIC>.md`, and the requirement section (`PRD.md` / `FRD.md` / `TRACEABILITY.md`) the task traces to.
- If `<kb_root>` is configured in `.agent/team.yaml`, read the KB core pack + domain routes and emit `KB_READ_RECEIPT`. If no KB is configured, verify only the spec, decisions, questions, and code context.
- Read the codebase context: entrypoints, callers, API schemas, and existing tests in the affected repositories.
- If the receipt says `ASK_USER` (blocking question, stale KB, or SPEC conflict), go to Step 6.

### Documentation commits: one per gate
Each approval gate leaves exactly one `<docs-repo>` commit, made when the gate is passed, not one commit per edited file:
- Gate A: the SPEC and its `DECISIONS.md` entry.
- Gate B: the plan, its `DECISIONS.md` entry (with `plan_content_sha256`) and the claim row in `TASKS.md`.
- Checkpoint (Step 11): `TASKS.md` status and SHAs, and the review report and sidecar. `HANDOFF.md` is local-only (gitignored): update it, but it is not part of the commit.
- **Decision ID generation**: Never manually number `DEC-AW-<n>`. Always generate a conflict-free hash ID (`DEC-AW-YYYYMMDD-<hex4>`) with:
  ```bash
  python3 <skill-root>/scripts/new_decision_id.py --decisions-file <docs_root>/agent-work/DECISIONS.md
  ```
  Existing legacy numeric records (`DEC-AW-001`..) remain read-only; hash IDs always require `spec_content_sha256` (Gate A) or `plan_content_sha256` (Gate B).
This keeps the docs history readable (in the first 35 tasks the docs repository received more commits than the code repositories).

### Step 6: Blocker Escalation
If any blocking ambiguity, missing/stale KB entry, or contradictory requirement is discovered during pre-reading:
1. Follow `<kb-repo>/governance/CONFLICT_RESOLUTION.md` (never reconcile conflicts silently).
2. Append the question to `<docs-repo>/agent-work/QUESTIONS.md` with status `BLOCKING`.
3. Update task status to `BLOCKED` in `TASKS.md` and `HANDOFF.md` (and `CURRENT.md` when it exists).
4. Present the blocking question in the chat and **STOP**. Do not guess or proceed with code changes.

### Step 7: Specification Gate (Mandatory Human Sign-off)
1. If the governing epic specification `SPEC-<EPIC>.md` is missing, incomplete, or requires amendment:
   - Draft or update `<docs-repo>/specs/SPEC-<EPIC>.md` following `references/spec-template.md`.
   - Compute the SHA-256 content hash of the draft.
   - Present the spec summary and hash in chat.
   - **MANDATORY GATE — STOP**: Wait for explicit human approval in chat (e.g. *"Duyệt SPEC-E00"*).
   - Record approval block: `approver_member_id`, UTC timestamp, and `spec_content_sha256`.

### Step 8: Implementation Plan Gate (Mandatory Human Sign-off)
1. Draft a testable task implementation plan at `<docs-repo>/agent-work/plans/<TASK-ID>.md`. `classify_change.py` (below) names the template and the size budget: `references/plan-template-light.md` (3 KB) for documentation-only changes, `references/plan-template.md` for the rest (MEDIUM 8 KB, HEAVY and CRITICAL 15 KB). `Review Focus` and `Invariants and rollback` are filled for HEAVY and CRITICAL only. `audit_preflight.py` warns when a plan is over budget.
2. Include `KB_READ_RECEIPT`, ordered TDD steps (Red, Green, Refactor), affected files, quality gates, and a mandatory `KB Impact` block (`NONE` | `VERIFY_ONLY` | `UPDATE_REQUIRED`; if `UPDATE_REQUIRED`, list exact `<kb-repo>` files and supporting evidence).
3. **Classify the change** the plan declares, and write the result into the plan header (`classification:`):
   ```bash
   python3 <skill-root>/scripts/classify_change.py --paths <repo>:<path> [<repo>:<path> ...]
   ```
   The output gives the class (`LIGHT`, `MEDIUM`, `HEAVY`, `CRITICAL`), the audit depth (`LOW`, `MEDIUM`, `HIGH`) and whether PostgreSQL evidence is required. The header may declare a higher class than the script computes, never a lower one. Re-run it with `--repos ... --include-worktree` before the commit; `audit_preflight.py` warns when the real diff computes higher than the header.
4. Check dependencies: If ANY new third-party dependency is required, record that Tech Lead approval is mandatory.
5. Compute the SHA-256 hash of the plan file.
6. Present the plan in chat and **MANDATORY GATE — STOP**:
   > Wait for the human assignee's explicit chat message (e.g. *"Duyệt plan <TASK-ID>"*).
7. Record approval block: `approver_member_id`, UTC timestamp, and `plan_content_sha256`.

### Step 9: TDD Implementation & Micro-Reviews
1. Implement changes in small test-driven batches:
   - **Red**: Write failing automated test asserting observable external contracts (opaque-box, no trivial facade).
   - **Green**: Implement minimal compliant production code to pass test.
   - **Refactor**: Clean up, adhere to architectural layering, and ensure all UI states (loading, empty, error), error envelopes, and a11y standards are satisfied.
2. **Micro-Review after each batch**:
   - Verify test oracle validity (does the test fail if logic is broken?).
   - Verify strict typing (zero `Any` / `: any`).
   - Verify clean error envelopes and no bare exceptions.
3. If new dependencies are needed, verify Tech Lead approved them before editing package manifests.
4. Run local quality gates, one command at a time (parallel runs made `npm run lint` fail in earlier audits):
   - Backend: `uv run ruff check .` && `uv run ruff format --check .` && `uv run pytest`
   - Frontend: `npm run lint` && `npm run typecheck` && `npm test` && `npm run build`
   - Gateway: `docker compose config --quiet`
5. **PostgreSQL evidence** when `classify_change.py` reports `requires_pg_evidence` (migrations, models, row locks, PostgreSQL-only SQL, or the PostgreSQL-gated test files). A SQLite run skips about 40 tests and proves nothing:
   ```bash
   python3 <skill-root>/scripts/pg_test_run.py --backend <workspace-root>/<backend-repo> --start-container
   ```
   It must exit 0 with zero skipped tests. Exit 3 means Docker is not running or no `MIGRATION_DATABASE_URL` is set: ask the human to start Docker. Never start the Docker daemon or use `sudo` yourself.

### Step 10: Task-Scoped Code Review & Preflight Risk Audit (Pre-Commit Gate)
Before creating the local commit, perform an independent developer-grade code review and risk-scoped audit preflight on the task diff:

1. **Scoped Diff Generation**:
   - Inspect ONLY the files modified for this task across affected repositories using:
     ```bash
     python3 <skill-root>/scripts/task_reviewer.py \
       --task-id <TASK-ID> \
       --repos <affected-repos> \
       --action diff
     ```
   - **TOKEN EFFICIENCY RULE**: Do NOT invoke full-repo `/code-review` or `/code-audit`. The review is strictly bounded to the task diff.
2. **Developer Craftsmanship & Conventions Review**:
   - **Backend**: Architectural layering (`app/api/` does not run raw DB queries; logic in `app/modules/`), strict typing, no bare excepts.
   - **Frontend**: Feature-sliced structure (`src/features/<feature>/`), TanStack Query server state, 5 standard UI states, zero `any`, relative API calls (`/api/v1/...`).
   - **Gateway**: Network isolation (`gateway_net` vs `internal_net`), zero host-published internal ports.
   - **All Repos**: Conventional commits (`<type>(<scope>): <description> [AI]`, max 72 chars, no trailing dot, `Refs: TASK-E??-???` footer; trailing `[AI]` required when AI generated code). Still forbidden: `Co-authored-by:` AI trailers or `"Generated by AI"` source comments/headers. Keep warning-only inspection thresholds (`> 40` lines/function, `> 3` nesting levels, `> 4` parameters).
3. **Risk-Scoped Audit Preflight**:
   - Classify the diff: `python3 <skill-root>/scripts/classify_change.py --workspace <workspace-root> --repos <affected-repos> --include-worktree --declared <class from the plan header> --with-domains > classification.json`.
   - **`HEAVY` or `CRITICAL`**: run the independent semantic review in `references/semantic-review.md` (a fresh read-only subagent) and keep its JSON. `evaluate` refuses to approve these tasks without it.
   - **`MEDIUM` or `LIGHT`**: the scripted checks are the review; the audit performs the domain audit.
4. **Execute Review Evaluation & Generate Evidence**:
   ```bash
   python3 <skill-root>/scripts/task_reviewer.py \
     --task-id <TASK-ID> \
     --reviewer "<member_id> (developer review)" \
     --repos <affected-repos> \
     --classification-json classification.json \
     [--semantic-review-json semantic.json] [--findings-json extra.json] [--micro-reviews-json micro.json] \
     --action evaluate
   ```
   - The command reads committed and uncommitted work, so run it before or after the commit.
   - `--repos` may be left out: the repositories then come from the task's ledger row (plus <docs-repo>, and <kb-repo> when the plan updates it). A repository that cannot be read, a misspelled name, malformed JSON, a missing classification, a missing semantic review or no changed files exit 2 and write nothing. It never approves on an input it could not read.
   - The class is the highest of the plan header(s), `classification.json` and the class computed from the diff.
   - `--action diff` prints `Content fingerprint: <hex>`. The semantic reviewer echoes it as `content_fingerprint`; a review without it, or with the fingerprint of older code, exits 2. Edit the code after the review and the review must be run again.
   - Generates immutable evidence at `<docs-repo>/agent-work/reviews/<TASK-ID>/review-attempt-<NNN>.md` and `review-attempt-<NNN>.json` (plan digest, per-repository head and merge base, content fingerprints). `audit_preflight.py` compares those fingerprints with HEAD.
5. **Enforce P0–P2 Remediation Gate**:
   - **P0 (Blocker)** / **P1 (Critical)** / **P2 (Major)**: results in `REMEDIATION_REQUIRED` when the finding is task-related. A finding marked `PRE_EXISTING_OUT_OF_SCOPE` is recorded for the backlog and does not block (`REQUIRED_DEPENDENCY` always blocks).
   - **MANDATORY GATE — COMMIT BLOCKED**: The developer CANNOT commit code while any P0, P1, or P2 finding remains OPEN. Remediate issues immediately, re-run quality gates, and re-execute review evaluation until verdict is `APPROVED_TO_COMMIT`.
   - **P3 (Minor / Suggestion)**: Non-blocking; noted for future polish.

### Step 11: Local Task Commit & Checkpoint
1. Stage only the intended files for this task.
2. Verify that pre-commit review verdict is `APPROVED_TO_COMMIT`.
3. Create one local commit mentioning `[TASK-ID]`:
   ```bash
   git commit -m "[<TASK-ID>] feat(<scope>): <concise description>"
   ```
4. Update task status in `TASKS.md` to `IMPLEMENTED_AWAITING_AUDIT`.
5. Record the implementation commit SHA of every code repository in the `Test evidence` cell as `backend=<sha>`, `frontend=<sha>`, `gateway=<sha>`, `ai=<sha>` (<ai-repo>), `kb=<sha>`, `skill=<sha>` (and in `CURRENT.md` when it exists).
6. Update the local-only `HANDOFF.md` (it is gitignored, so it is not committed), then commit the `<docs-repo>` checkpoint (`TASKS.md`, the review report and sidecar).
7. **Audit preflight**: run it now, so an audit is never spent on a precondition a script can check:
   ```bash
   python3 <skill-root>/scripts/audit_preflight.py --workspace <workspace-root> --task-id <TASK-ID> --run-gates
   ```
   `--run-gates` re-runs each repository's gates at HEAD, one at a time, and the PostgreSQL suite when the diff needs it. It also compares the real diff with the plan header: production files outside `declared_files` (`PLAN_SCOPE`), KB entries that pin a changed file (`KB_PINS`, which follows the plan's `KB Impact`), and `validate_kb.py` (`KB_VALID`). Fix every `FAIL` before handing over: a plan without a `plan_content_sha256` entry in `DECISIONS.md`, a SPEC changed after approval, a dirty tree, a ledger SHA that is not HEAD, or missing runtime tools. `WARN` lines go into the hand-over message.
8. **MANDATORY COMPLETION — STOP**:
   - Inform the user that implementation, pre-commit review and preflight are complete and awaiting audit.
   - Instruct user to run the final independent audit: `audit-task <TASK-ID>`.
   - **NEVER PUSH TO REMOTE** in this skill.
