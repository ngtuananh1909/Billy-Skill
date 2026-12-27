---
name: project-orchestrator
version: "2.0.0"
description: "Orchestrate a durable end-to-end engineering goal across coding agents. Delegates task lifecycle and human approval gates to pick-task <TASK-ID>, and pre-publishing verification to audit-task <TASK-ID>. Coordinates project-init, code-audit, project-skill-creator, code-review, safe-git-pr, available BMAD workflows, and available Superpowers skills without bypassing approval gates."
---

# Project orchestrator

Execute one engineering goal from verified requirements to tested results while keeping repository state sufficient for another agent to resume without chat history.

## Step 0: Skill Version Gate (Mandatory)

Verify this skill matches `MANIFEST.json` (and `origin/main` when online):
```bash
python3 <skill-repo>/resources/scripts/check_skill_version.py --skill project-orchestrator --installed-skill-md <skill-root>/SKILL.md
```
On mismatch, **STOP** and ask the user in plain Vietnamese to run `./update.sh` (or `.\update.ps1` on Windows; `git pull && ./update.sh` when `origin/main` is newer). On `OFFLINE_WARNING` after Tier 1 passes, continue and disclose it.
- **Communication & Questions**: Follow [`resources/references/communication-and-questions.md`](../../resources/references/communication-and-questions.md) (technical docs in English; chat updates in plain Vietnamese with 3 parts; questions use **Vấn đề → 3 hướng A/B/C → Đề xuất**).
- **Selective BMAD Pairing**: Consult [`resources/references/bmad-pairing.md`](../../resources/references/bmad-pairing.md) instead of loading all BMAD skills at once.

## Invocation contract

Interpret these portable intents even when the host does not support slash commands:

- `/project-orchestrator <goal>`: initialize or continue the named goal.
- `/project-orchestrator --resume`: resume the current approved task from repository state.
- `/project-orchestrator --status`: report state only; do not edit source.
- `/project-orchestrator --task <TASK-ID>`: focus an existing unblocked task without skipping its approvals.

Use the user's language for questions and reports. Keep code, APIs, identifiers, and file names in the project's established language.

## Non-negotiable rules

1. Treat the latest explicit user decision as highest priority. Treat `<docs-repo>/requirements/` as the authoritative product baseline unless a recorded decision supersedes it. Treat repository source and local agent instructions as the technical baseline, verified against actual code. Treat `<kb-repo>/` as the curated cross-project knowledge and routing layer (never overriding `<docs-repo>` or verified code).
2. Read `<kb-repo>/START_HERE.md`, the Core Pack, relevant domain pack(s) from `<kb-repo>/KNOWLEDGE_MAP.json`, and every relevant Markdown file under `<docs-repo>/requirements/` before planning implementation. Emit `KB_READ_RECEIPT` before drafting a SPEC or plan, pass bounded context packs to read-only subagents (subagents never write `<kb-repo>` or task state), and verify `KB Impact` (`NONE` | `VERIFY_ONLY` | `UPDATE_REQUIRED`) before completion.
3. Reach at least 95 percent confidence in scope, acceptance criteria, affected repositories, security impact, and test strategy before implementation. Ask blocking questions when below this threshold.
4. Do not implement an epic or feature until its `<docs-repo>/specs/SPEC-*.md` is explicitly approved by the user. An approval for one spec does not approve another.
5. Persist all useful state in the repository. Do not make chat history the only record of tasks, decisions, tests, questions, or next steps.
6. Never claim a skill, test, build, audit, review, migration, deployment, push, or PR ran unless its actual result was observed.
7. Inspect scripts before running them. Local tests, lint, type checks, and builds are allowed only when safe and isolated. Dependency installation, data migration, deployment, production access, destructive operations, and external side effects require fresh explicit approval.
8. Never commit or push a protected branch. Never force-push, auto-merge, or create a PR early. Preserve the two-turn approval protocol of `safe-git-pr`.
9. Preserve unrelated user changes. Do not reset, delete, stash, overwrite, or reformat them merely to simplify the goal.
10. Do not invoke every skill mechanically. Route work to the appropriate skill while ensuring every bundled skill participates at its required lifecycle point.

## Canonical repository layout

Use these shared paths (or canonical `<docs-repo>` when declared in `workspace.yaml`) so coding agents can resume the same work:

```text
<docs-repo>/ (or docs/)
├── requirements/               # Authoritative approved requirements; read all relevant files
├── specs/                      # SPEC-E00.md, SPEC-E01.md, or feature specs
└── agent-work/
    ├── claims/                 # Concurrency locks (<TASK-ID>.json)
    ├── plans/                  # Approved task plans (<TASK-ID>.md)
    ├── audits/                 # Immutable attempt reports (<TASK-ID>/attempt-<NNN>.md)
    ├── GOAL.md                 # Stable goal, scope, sources, constraints, success criteria
    ├── CURRENT.md              # Exactly one active or paused task and the next action
    ├── TASKS.md                # Canonical backlog and task status ledger
    ├── DECISIONS.md            # Append-only approved decisions and supersession links
    ├── QUESTIONS.md            # Open, answered, and blocking questions
    ├── TESTS.md                # Exact commands, environment, result, and evidence
    ├── TRACEABILITY.md         # Requirement → spec → task → code → test mapping
    └── HANDOFF.md              # Append-only session handoffs
```

Create missing state files non-destructively. When `<docs-repo>` exists as a sibling repository via `workspace.yaml`, treat it as the authoritative documentation root. Do not duplicate ledgers into individual code checkouts.

## State contract

### GOAL.md

Record goal ID, outcome, in-scope and out-of-scope items, source precedence, repositories, constraints, success metrics, owner approvals, and the current baseline revision. Change scope only after explicit user approval; append a change note instead of silently rewriting history.

### CURRENT.md

Keep this short and overwrite it at each checkpoint. Include:

```yaml
goal: GOAL-001
task: TASK-E00-001
status: AWAITING_APPROVAL
owner_agent: claude|gemini|codex|other
branch: feature-branch-or-null
spec: docs/specs/SPEC-E00.md
last_verified_commit: sha-or-null
updated_at_utc: ISO-8601
next_action: one exact action
blocked_by: []
```

Use only these task states: `BACKLOG`, `BLOCKED`, `READY`, `SPEC_DRAFT`, `AWAITING_APPROVAL`, `APPROVED`, `IN_PROGRESS`, `IN_REVIEW`, `DONE`, `PAUSED`.

### TASKS.md

Maintain a Markdown table with: task ID, epic, description, repository, dependencies, spec, acceptance criteria, status, owner agent, branch, test evidence, and last update. Keep IDs from the approved implementation breakdown. Add a new ID only when no approved task covers necessary work; explain the reason and request approval if it changes scope.

Allow only one owner for an active task. Before claiming a task owned by another agent, require `PAUSED` or a handoff entry. If two agents may be working concurrently, select independent tasks and separate branches or worktrees; never edit the same task silently.

### DECISIONS.md

Never manually number `DEC-AW-<n>` or `DEC-###`. Generate a conflict-free decision ID (`DEC-AW-YYYYMMDD-<hex4>`) using:
```bash
python3 <skill-repo>/resources/scripts/new_decision_id.py --decisions-file <docs_root>/agent-work/DECISIONS.md
```
Record date, question, considered options, decision, reason, affected requirements/specs/tasks, approver, digest (`spec_content_sha256` / `plan_content_sha256`), and superseded decision. Never rewrite an old legacy `DEC-AW-001`.. decision to hide a change.

### QUESTIONS.md

Record each question as `Q-###` with status, blocking flag, context, options, recommendation, impact, answer, and linked task/spec. Resolve answered questions before implementation when blocking.

### TESTS.md

Append the exact command, repository, safe environment, timestamp, commit or worktree state, result, failures, skipped checks, and evidence. `Not run`, `failed`, and `blocked` are valid results; never convert them into success.

### TRACEABILITY.md

Maintain one row per acceptance path: requirement ID, business rule, use case, acceptance criterion, spec, task, source files, test IDs, result, and evidence location. A task cannot become `DONE` without its applicable rows.

### HANDOFF.md

Append one entry before changing agents or ending an unfinished session. Include agent, task, branch and commit, files changed, exact tests and results, decisions, open questions, risks, current status, next command or action, and approvals still required.

## Capability discovery and routing

At the beginning of a new goal, inventory available skills and commands without installing anything. Record availability in `GOAL.md`. Use this routing order:

| Need | Preferred capability | Required behavior |
|---|---|---|
| Workspace and source understanding | `project-init --deep` | Read instructions, requirements, knowledge bases, source, contracts, and tests; create or refresh verified context without overwriting authored notes. |
| Baseline risk discovery | `code-audit` | Run read-only after initialization and again at major epic or release boundaries; record confirmed findings and unknowns across 22 domains. |
| Product clarification and artifacts | Available BMAD analyst or product workflows | Reconcile with `docs/requirements/`; never replace approved requirements with generated content. |
| Architecture and epic/story planning | Available BMAD architect, epics, stories, and sprint workflows | Produce implementation-ready artifacts linked to requirement IDs and existing specs. |
| Ambiguity and design exploration | Superpowers `brainstorming` when available | Explore options before committing to a design; convert the result into questions or decisions. |
| Task claim, planning and implementation | `pick-task <TASK-ID>` | Claim exact task ID, bootstrap local member identity, enforce SPEC and plan approval gates, implement with TDD, create local task commit. |
| Independent work streams | Superpowers `subagent-driven-development` when supported | Use only for independent tasks with separate ownership and no conflicting files; persist every result. |
| Failure investigation | Superpowers `systematic-debugging` when available | Reproduce, isolate, form hypotheses, test them, then fix; do not guess-patch. |
| Repetitive project workflow | `project-skill-creator` | Discover and propose project-local skills; enforce candidate security review; stop for explicit approval before creating or installing any. |
| Pre-completion proof and audit | `audit-task <TASK-ID>` | Manually audit exact local commit SHA against 22 domains; evaluate P0-P3 severity, output immutable attempt report. |
| Change review | `code-review` | Review the exact diff plus affected contracts after each implementation batch; keep it read-only. |
| Commit, push, and PR | `safe-git-pr` | Use only when the user explicitly requests publishing; enforce team publishing policy configured in `.agent/team.yaml` and repository branch rules. |

If BMAD or a Superpowers skill is unavailable, perform the equivalent disciplined workflow manually and record `FALLBACK_USED`; do not pretend the skill ran. If commands differ by installed version, discover the local names and map by capability instead of guessing command names.

## Goal lifecycle

### Phase 0 — resume safely

1. Resolve the exact workspace and Git roots.
2. Read root and repository `AGENTS.md`, `GEMINI.md`, `CLAUDE.md`, applicable skill instructions, and existing `docs/agent-work/` state.
3. Check Git branch, HEAD, dirty files, ongoing operations, and whether another agent owns the current task.
4. If state is consistent, resume from `CURRENT.md`. If state conflicts with code or Git, stop, present the conflict, and request direction.
5. For `--status`, report only; do not modify files or run state-changing commands.

### Phase 1 — bootstrap a new goal

1. Read every relevant file under `docs/requirements/`, including the business requirements, functional requirements, rules, workflows, permissions, data requirements, AI requirements, non-functional requirements, traceability, decisions, implementation brief, and task breakdown.
2. Invoke `project-init --deep` or follow its workflow manually. Verify architecture and commands against actual source.
3. Initialize the canonical state files and import approved tasks without altering their IDs or gates.
4. Invoke `code-audit` read-only for a baseline. Convert confirmed blockers into linked tasks; do not silently expand product scope.
5. Invoke `project-skill-creator` discovery. Record its proposals and stop only the skill-creation branch for approval; the main goal may continue when no proposed skill is a blocker.
6. Discover BMAD and Superpowers capabilities and record the chosen mapping or fallback.
7. Produce a short readiness report: coverage, conflicts, unanswered questions, risks, first eligible task, and required approval.

### Phase 2 — clarify to 95 percent

For every blocking uncertainty:

1. Search requirements, decisions, source, tests, and existing context before asking.
2. Ask at most five focused questions per round.
3. For each question include the missing fact, why it matters, mutually exclusive options when possible, recommendation, default assumption, and effect on scope, data, security, UX, or testing.
4. Write the question to `QUESTIONS.md`, set the task to `BLOCKED`, and stop implementation for that task.
5. After an answer, update `QUESTIONS.md`, `DECISIONS.md`, affected traceability, and confidence. Do not reinterpret the answer silently.

Do not ask questions that can be answered safely from the repository. Non-blocking assumptions may be recorded in the spec with a validation plan.

### Phase 3 — specification gate

1. Select the next eligible task from `TASKS.md` and invoke `pick-task <TASK-ID>`.
2. `pick-task` resolves local member identity from `.agent/member.local.yaml` (matching `.agent/team.yaml`) and checks concurrency claims in `<docs-repo>/agent-work/claims/`.
3. If the governing `SPEC-<EPIC>.md` is missing or requires amendment, draft/update it.
4. Present the spec summary and content hash in chat, and **STOP for explicit human approval** (recorded with approver member ID, timestamp, and hash).

### Phase 4 — plan, implement, and local commit

1. `pick-task <TASK-ID>` drafts an implementation plan at `<docs-repo>/agent-work/plans/<TASK-ID>.md`.
2. Present the plan in chat and **STOP for explicit human assignee approval**.
3. Any new third-party dependency requires explicit approval from the Tech Lead (`<tech-lead>`) before manifest edits.
4. Execute test-driven implementation (Red, Green, Refactor) and satisfy sub-repository quality gates.
5. Create a local commit mentioning `[TASK-ID]`, transition status to `IMPLEMENTED_AWAITING_AUDIT`, and stop without pushing.

### Phase 5 — audit and pre-publishing verification

1. Trigger pre-publishing verification manually via `audit-task <TASK-ID>`.
2. `audit-task` inspects the exact local commit SHA across all affected checkouts against the 22 expanded audit domains.
3. If third-party security skills are discovered via `find-skill`, evaluate via the 10-point gate and require assignee approval; otherwise fallback to built-in checklist and record `SECURITY_SKILL_FALLBACK`.
4. Verdict determination:
   - Any task-related P0, P1, or P2 finding triggers `AUDIT_FAIL`, returning the task to `pick-task` for remediation.
   - Zero P0-P2 findings and full coverage yield `PASS` (or `PASS_WITH_LIMITED_COVERAGE` if low-risk exclusions are enumerated), transitioning the task to `READY_TO_PUBLISH`.
5. An immutable report is written to `<docs-repo>/agent-work/audits/<TASK-ID>/attempt-<NNN>.md`.
6. `code-review` may be run on the diff for supplemental static analysis. Do not mark `DONE` without audited evidence.

### Phase 6 — report, hand off, and continue

After each task or working session, report:

1. Outcome and task status.
2. Files and behavior changed.
3. Requirement and acceptance IDs covered.
4. Tests run with exact results.
5. Review or audit findings and disposition.
6. Decisions, assumptions, risks, and unresolved questions.
7. Exact next task or command.
8. Approval required before continuing.

Append the same facts to `HANDOFF.md` and update `CURRENT.md`. Select the next task only after dependencies and approval gates are satisfied.

### Phase 7 — publish only on request

Do not publish merely because implementation is complete. When the user explicitly requests commit and push, invoke `safe-git-pr` for exactly one repository and feature branch. After a successful guarded push, report repository, source, base, SHA, tests, receipt, and proposed PR, set `CURRENT.md` to `AWAITING_PR_APPROVAL`, and end the turn. Create the PR only after a new explicit user message approves the reported state. Never merge automatically.

## Definition of done

Mark a task `DONE` only when all applicable conditions hold:

- The approved spec and acceptance criteria are implemented without unauthorized scope changes.
- Required tests were executed and passed in a safe environment.
- Quality gates passed and exact evidence is recorded.
- `code-review` has no unresolved blocking finding for the reviewed scope.
- Documentation, decisions, task ledger, traceability, current state, and handoff are current.
- No secret, personal data, debug artifact, fake production data, or unapproved dependency is introduced.
- Any migration, rollout, rollback, operational impact, and residual limitation is documented.
- Completion is demonstrated with evidence, not asserted from memory.

## First response behavior

On the first `/project-orchestrator` invocation, do not start coding immediately. Report:

- detected repositories and instruction files;
- requirement files read and any conflicts;
- current source and test baseline;
- available bundled, BMAD, and Superpowers capabilities;
- state files created or resumed;
- baseline audit coverage and blockers;
- open questions needed to reach 95 percent confidence;
- proposed first task and spec path;
- the exact approval needed next.

If an approved spec and valid handoff already exist, explicitly state that evidence and resume the approved task instead of restarting discovery.
