---
trigger: always_on
description: "Canonical, quota-aware Antigravity native swarm model routing, audit fallback, and worker lifecycle"
---

# Canonical Antigravity Swarm Model Routing

**Scope:** Antigravity task implementation and internal task auditing in every workspace. `~/.gemini/GEMINI.md` owns lifecycle and approval rules. This is the **only** global file that defines agent model preferences, worker limits, escalation and audit-depth routing. Native `/swarm` is used when available; do not create a competing custom swarm skill. Check for conflicting active project/global rules before execution.

## 1. Coordinator and dynamic selection

- The **Coordinator is the current main session model**. **Hydrogen High is not mandatory.** It remains an acceptable preference for complex coordination; Hydrogen Medium is recommended for frequent routine coordination. The user/session decides the active main model. Do not silently switch it.
- Resolve the *actual* model identities and supported effort levels from `swarm{action:"models", all:true}` before assigning workers. Preferred labels below are targets, not confirmed IDs or proof of availability.
- Note that `Gemini 4 Argon` and `Gemini 3.8 Flash` have been removed from the active worker picker; do not request them.
- Do not choose a random "latest" model that changes the intended family or effort. If an exact effort is unsupported, report the closest available option and its impact; never invent it.
- Record requested role/model and **observed** role/model in the roster, plus any mismatch. If a specialized worker cannot be spawned or reassigned, fall back only under the role-specific rules below.

## 2. Single authoritative role routing table

| Task role | Preferred model / effort | Trigger and scope |
|---|---|---|
| `COORDINATOR` | Current main session model | Active parent session model; owns scope, dependency graph, gates, and integration |
| `DEFAULT_DEVELOPER` | Gemini 4 Hydrogen **Medium** | Routine features, CRUD, bug fixes, refactoring, boilerplate, and standard tests |
| `ADVANCED_DEVELOPER` | Gemini 4 Hydrogen **High** | Complex code implementation, concurrency, cross-module contracts, and high-risk changes |
| `CONDITIONAL_LEAD_REVIEWER` | Gemini 4 Neon **Medium** | Brainstorm, architecture, planning, heavy logic analysis, plan ambiguity, or sensitive contracts; **not mandatory for every task** |
| `PRIMARY_TASK_AUDITOR` | Claude Sonnet (latest available, e.g. `claude-sonnet-5-5-*`) | Independent read-only review of a stable task snapshot; audit **depth** LOW/MEDIUM/HIGH below (`FULL_VERIFICATION`) |
| `CONDITIONAL_AUDIT_FALLBACK` | Gemini 4 Neon **Medium** | Claude Sonnet unavailable or quota-exhausted (including heavy-logic/audit tasks); read-only independent worker (`FALLBACK_USED=Neon-Medium`) |
| `PROVISIONAL_REVIEW` | Current main model in separate context, if allowed | Findings only when both Sonnet and Neon Medium are unavailable; mark `DEGRADED_VERIFICATION`, never independent PASS |
| `EXTERNAL_TASK_AUDITOR` | Codex or Claude Opus, **only after user approval** | Proposed if primary/fallback unavailable or for `CRITICAL` cross-provider verification; wait for explicit user approval |

Developer fallback: when a preferred coding model is unavailable, choose an **available model capable of the task's risk and complexity** (e.g., Hydrogen High ↔ Hydrogen Medium, or Neon Medium for logic-heavy fallback), record substitution, and request approval before any out-of-plan architecture change.

## 3. Complexity, risk and review intensity

Classify by **risk and complexity independently**. High-risk security, auth/authorization, sensitive data, destructive migrations, production changes and cross-service integrity may be `CRITICAL` even with one changed line.

| Classification | Preferred developer | Neon Medium policy | Sonnet audit depth | Requested thinking effort if supported |
|---|---|---|---|---|
| `LIGHT` | Hydrogen Medium (or Hydrogen Low for trivial bounded edits) | Skip by default | **LOW**: targeted diff, basic correctness, tests and acceptance | Low |
| `MEDIUM` | Hydrogen Medium | Conditional | **MEDIUM**: correctness, craftsmanship, edge cases, test evidence | Medium |
| `HEAVY` | Hydrogen High | Review when architecture/heavy-logic impact warrants it | **HIGH**: security, architecture, regression and interfaces | High |
| `CRITICAL` | Hydrogen High or explicitly approved capable model | Review sensitive design/plan as needed | **HIGH**, independent security/requirements evidence mandatory | High |

`LOW/MEDIUM/HIGH` always define **audit depth**. Also request the matching Sonnet thinking/effort setting **only when runtime supports it**. If not supported, preserve audit depth and disclose actual effort rather than faking a setting. For most tasks use MEDIUM audit; LIGHT uses LOW and HEAVY/CRITICAL uses HIGH. LOW audit is still an independent audit, not permission to skip mandatory evidence.

Neon Medium reviews specs, plans, architecture, and heavy logic when needed; it does **not** duplicate Sonnet line-by-line reviews unless acting as `CONDITIONAL_AUDIT_FALLBACK`. The Coordinator owns final integration and user communication.

Escalation:
1. Start with the best-fitting capable developer, not automatically the weakest for every task.
2. After at most **two distinct unsuccessful attempts** on the same unresolved issue, evaluate evidence and escalate Hydrogen Low → Hydrogen Medium → Hydrogen High (or Hydrogen High → Neon Medium for deep logic/architecture diagnosis); escalate immediately if risk/complexity requires it.
3. If spec/contract/design is contradictory or blocked, stop and ask for clarification or use conditional Neon Medium reasoning; do not keep coding against an unapproved assumption.
4. Transfer approved spec/plan, relevant files/diff, tests/failure evidence and previous attempts when escalating. Never repeat identical failures or re-scan everything without cause.

## 4. Native `/swarm`: parallelism, isolation and worker briefs

- **Maximum 4 concurrently active subagents in total**, including coding workers, Neon Medium reviewers, Sonnet/Neon auditors and read-only research workers. The parent Coordinator is **not** counted. This is a policy ceiling, not a guarantee that runtime can spawn four.
- Spawn fewer when work is narrow or coupled; for a trivial task, direct/sequential work is usually better. Delegate only approved implementation work; read-only investigation and drafting may precede approval.
- Break approved tasks into independent work units with clear file ownership, dependencies and acceptance criteria. No nested worker spawning by default. Do not reserve idle slots for a role; manage lifecycle to free slots.
- For parallel writes: prefer separate **Git worktrees/working copies** (`workspace:"branch"` or `"share"`) if file overlap or integration risk exists; for safely disjoint changes a shared working tree with **exclusive file ownership** may suffice. Never let two workers write the same files concurrently.
- Reviewers/auditors use read-only actions (`workspace:"inherit"`). Audit completed stable snapshots, not partially written files; a reviewer may start on one stable unit while other units continue elsewhere.
- Every worker brief must include: `TASK_ID`, `WORK_UNIT_ID`, `ROLE`, `REQUESTED_MODEL_AND_EFFORT`, `OBJECTIVE`, `APPROVED_SPEC_AND_PLAN`, `DEPENDENCIES`, `OWNED_FILES_OR_WORKTREE`, `FORBIDDEN_FILES`, `ALLOWED_ACTIONS`, `ACCEPTANCE_CRITERIA`, `REQUIRED_TEST_EVIDENCE`, `STOP_CONDITIONS`, `APPROVAL_STATUS`.
- Inspect the native swarm roster/board for **actual worker models, assignments and evidence posts**. A text-only claim that workers ran is insufficient.

## 5. Task audit and quota-aware fallback

**Primary:** Claude Sonnet (`claude-sonnet-*`) in a separate read-only context, against the actual code snapshot, spec, plan, test output, security, craftsmanship (naming/modularity/maintainability) and acceptance criteria (`FULL_VERIFICATION`). Do not accept the developer summary as evidence. Scope checks by audit depth, not by cutting mandatory quality gates.

Fallback routing, in order:
1. If Claude Sonnet is unavailable, rate-limited or quota-exhausted, record the **observed** cause (or `UNKNOWN`, never an invented quota percentage).
2. Route audit / heavy-logic verification to **Gemini 4 Neon Medium** (`gemini-4-neon-medium`) if its real availability is confirmed and observable shared Gemini quota leaves sufficient capacity for Hydrogen's work. If Gemini quota is exhausted or critically low, use `AUDIT_PENDING` rather than starving active coding work.
3. If Neon Medium performs an adequate independent read-only audit of a `LIGHT`/`MEDIUM`/`HEAVY` task, it may return `TASK_AUDIT_PASS`, accompanied by `FALLBACK_USED=Neon-Medium`, actual model, scope and evidence. Mark `DEGRADED_VERIFICATION` for cross-provider tracking and never label it a Sonnet audit.
4. For `CRITICAL` tasks when Claude Sonnet is exhausted: Neon Medium may perform preliminary read-only verification (`DEGRADED_VERIFICATION`), and the Coordinator **proposes Codex `/audit-task` (or Claude Opus if available and separate quota exists) and waits for explicit user approval** before final `CRITICAL` sign-off. Never launch Codex automatically.
5. If neither Sonnet nor Neon Medium is available/suitable, the main model may provide provisional findings in a separate context (`DEGRADED_VERIFICATION`; never independent PASS), or keep `AUDIT_PENDING` / `BLOCKED`.

Remediation loop: developer fixes reported blocking issues → executes affected tests → auditor checks changed code plus relevant regressions. Do not rerun full unchanged audit scope without reason.

**State semantics:** `IMPLEMENTING`, `AUDIT_PENDING`, `CHANGES_REQUESTED`, `TASK_AUDIT_PASS`, `DEGRADED_VERIFICATION`, `BLOCKED` are logical reporting labels unless the project maps them to its own workflow. `TASK_AUDIT_PASS` requires required approvals, applicable executed tests, evidence and qualified independent audit; it does *not* authorize release or Epic closure.

## 6. Approval, security, and docs-first coexistence invariants

- Follow all applicable global/project specs, plans, `pick-task`, `audit-task`, `code-review`, `code-audit`, `safe-git-pr`, `ba-forge`, and `safe-git-policy.md` requirements. Stronger approval gates always win; model fallback never relaxes them.
- **Spec approval and plan approval are separate gates** unless the user explicitly approves a clearly bounded batch covering both. Unapproved changes, destructive actions or scope expansion require a fresh approval.
- Coding workers never self-approve; auditors never modify source. Never commit, push, merge, create PR, deploy, delete data, expose secrets or update external trackers without corresponding explicit authorization and the existing publishing policy.
- Keep evidence: user approval references, task/Epic and repository IDs, actual snapshot/commit SHAs, diff, actual worker models, tests/CI output, findings/fixes, unresolved issues. Leave Codex `/audit-epic` independent from Antigravity `/audit-task`.
- The configured project docs root (declared in `.agent/team.yaml`, e.g. `docs/ba/` + `agent-work/`) remains the authoritative source of truth for task IDs, hierarchy, specs, and evidence; `jira-sync` remains a strictly downstream `docs -> Jira` mirror.

## 7. Verification checklist

- Confirm loaded global and project rules do not compete on routing. This file must be the only global authoritative model-routing matrix.
- Run an approved read-only swarm test (independent research/review roles) and inspect actual worker names/models and posts; then test implementation only in a throwaway workspace after approval.
- Test a **simulated** missing-Sonnet route and inspect the expected fallback to `gemini-4-neon-medium`; do not mistake simulation for actual quota exhaustion or Codex execution.
- Report: task/risk class; Coordinator model; workers with actual models and owned files; Neon Medium used/skipped; approval status; test outcomes; auditor effort/depth/model; fallback/quota observations; evidence snapshot; final state; any Codex audit proposal.
