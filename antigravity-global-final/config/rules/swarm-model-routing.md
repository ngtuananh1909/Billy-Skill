---
trigger: always_on
description: "Canonical, quota-aware Antigravity native swarm model routing, audit fallback, and worker lifecycle"
---

# Canonical Antigravity Swarm Model Routing

**Scope:** Antigravity task implementation and internal task auditing in every workspace. `~/.gemini/GEMINI.md` owns lifecycle and approval rules. This is the **only** global file that defines agent model preferences, worker limits, escalation and audit-depth routing. Native `/swarm` is used when available; do not create a competing custom swarm skill. Check for conflicting active project/global rules before execution.

## 1. Coordinator and dynamic selection

- The **Coordinator is the current main session model**. **Hydrogen High is not mandatory.** It remains the user's acceptable preference for complex coordination. For a large volume of ordinary tasks, recommend Hydrogen Medium to reduce reasoning overhead; the user/session decides the active main model. Do not silently switch it.
- Resolve the *actual* model identities and supported effort levels from the current runtime model picker/capabilities before assigning workers. Preferred labels below are targets, not confirmed IDs or proof of availability.
- Do not choose a random "latest" model that changes the intended family or effort. If an exact effort is unsupported, report the closest available option and its impact; never invent it.
- Record requested role/model and **observed** role/model in the roster, plus any mismatch. If a specialized worker cannot be spawned or reassigned, fall back only under the role-specific rules below.

## 2. Single authoritative role routing table

| Task role | Preferred model / effort | Trigger and scope |
|---|---|---|
| `LIGHT_DEVELOPER` | Gemini 3.8 Flash **High** | Simple, well-specified, bounded, low-risk implementation, repetitive code or tests |
| `DEFAULT_DEVELOPER` | Gemini 4 Hydrogen **Medium** | Most routine features, CRUD, bug fixes, refactoring and tests |
| `ADVANCED_DEVELOPER` | Gemini 4 Hydrogen **High** | Complex logic, concurrency, cross-module contracts and high-risk changes |
| `CONDITIONAL_LEAD_REVIEWER` | Gemini 4 Argon **High** | Architectural decisions, plan ambiguity, sensitive contracts or meaningful deviations; **not mandatory for every task** |
| `PRIMARY_TASK_AUDITOR` | Claude Sonnet **Thinking** (prefer user's available Sonnet release) | Independent read-only review of a stable task snapshot; audit **depth** LOW/MEDIUM/HIGH below |
| `CONDITIONAL_AUDIT_FALLBACK` | Gemini 4 Neon **High** | Sonnet unavailable; Gemini quota demonstrably sufficient for Hydrogen coding; read-only independent worker |
| `PROVISIONAL_REVIEW` | Current main model in separate context, if allowed | Findings only; mark `DEGRADED_VERIFICATION`, never independent PASS |
| `EXTERNAL_TASK_AUDITOR` | Codex, **only after user approval** | Proposed if primary/fallback unavailable or unsuitable; a full independent Codex audit may satisfy critical-task gate |

Developer fallback: when a preferred coding model is unavailable, choose an **available model capable of the task's risk and complexity**, record substitution, and request approval before any out-of-plan architecture change. Never silently route critical development to Flash or an unqualified fallback.

## 3. Complexity, risk and review intensity

Classify by **risk and complexity independently**. High-risk security, auth/authorization, sensitive data, destructive migrations, production changes and cross-service integrity may be `CRITICAL` even with one changed line.

| Classification | Preferred developer | Argon policy | Sonnet audit depth | Requested thinking effort if supported |
|---|---|---|---|---|
| `LIGHT` | Flash High | Skip by default | **LOW**: targeted diff, basic correctness, tests and acceptance | Low |
| `MEDIUM` | Hydrogen Medium | Conditional | **MEDIUM**: correctness, craftsmanship, edge cases, test evidence | Medium |
| `HEAVY` | Hydrogen High | Review when design impact warrants it | **HIGH**: security, architecture, regression and interfaces | High |
| `CRITICAL` | Hydrogen High or explicitly approved capable model | Review sensitive design/plan as needed | **HIGH**, independent security/requirements evidence mandatory | High |

`LOW/MEDIUM/HIGH` always define **audit depth**. Also request the matching Sonnet thinking/effort setting **only when runtime supports it**. If not supported, preserve audit depth and disclose actual effort rather than faking a setting. For most tasks use MEDIUM audit; LIGHT uses LOW and HEAVY/CRITICAL uses HIGH. LOW audit is still an independent audit, not permission to skip mandatory evidence.

Argon reviews specs/plans and architecture when needed; it does **not** duplicate Sonnet line-by-line reviews. If Orchestrator (Argon) already covered a particular design decision, don't spend another Argon worker on an identical review. The Coordinator owns final integration and user communication.

Escalation:
1. Start with the best-fitting capable developer, not automatically the cheapest for every task.
2. After at most **two distinct unsuccessful attempts** on the same unresolved issue, evaluate evidence and escalate Flash → Hydrogen Medium → Hydrogen High; escalate immediately if risk/complexity requires it.
3. If spec/contract/design is contradictory or blocked, stop and ask for clarification or use conditional Argon reasoning; do not keep coding against an unapproved assumption.
4. Transfer approved spec/plan, relevant files/diff, tests/failure evidence and previous attempts when escalating. Never repeat identical failures or re-scan everything without cause.

## 4. Native `/swarm`: parallelism, isolation and worker briefs

- **Maximum 4 concurrently active subagents in total**, including coding workers, Argon reviewers, Sonnet/Neon auditors and read-only research workers. The parent Coordinator is **not** counted. This is a policy ceiling, not a guarantee that runtime can spawn four.
- Spawn fewer when work is narrow or coupled; for a trivial task, direct/sequential work is usually better. Delegate only approved implementation work; read-only investigation and drafting may precede approval.
- Break approved tasks into independent work units with clear file ownership, dependencies and acceptance criteria. No nested worker spawning by default. Do not reserve idle slots for a role; manage lifecycle to free slots.
- For parallel writes: prefer separate **Git worktrees/working copies** if file overlap or integration risk exists; for safely disjoint changes a shared working tree with **exclusive file ownership** may suffice. A shared workspace or separate branch name **alone is not isolated filesystem state**. Never let two workers write the same files concurrently.
- Reviewers/auditors use read-only actions. Audit completed stable snapshots, not partially written files; a reviewer may start on one stable unit while other units continue elsewhere.
- Every worker brief must include: `TASK_ID`, `WORK_UNIT_ID`, `ROLE`, `REQUESTED_MODEL_AND_EFFORT`, `OBJECTIVE`, `APPROVED_SPEC_AND_PLAN`, `DEPENDENCIES`, `OWNED_FILES_OR_WORKTREE`, `FORBIDDEN_FILES`, `ALLOWED_ACTIONS`, `ACCEPTANCE_CRITERIA`, `REQUIRED_TEST_EVIDENCE`, `STOP_CONDITIONS`, `APPROVAL_STATUS`.
- Inspect the native swarm roster/board for **actual worker models, assignments and evidence posts**. A text-only claim that workers ran is insufficient.

## 5. Task audit and quota-aware fallback

**Primary:** Sonnet in a separate read-only context, against the actual code snapshot, spec, plan, test output, security, craftsmanship (naming/modularity/maintainability) and acceptance criteria. Do not accept the developer summary as evidence. Scope checks by audit depth, not by cutting mandatory quality gates.

Fallback routing, in order:
1. If Sonnet is unavailable, rate-limited or quota-exhausted, record the **observed** cause (or `UNKNOWN`, never an invented quota percentage).
2. Consider **Neon High** only if its real availability is confirmed and observable shared Gemini quota leaves sufficient capacity for Hydrogen's work. If quota is unknown or scarce, use `AUDIT_PENDING` by default rather than silently consuming developer quota.
3. If Neon performs an adequate independent audit of an ordinary task, it may return `TASK_AUDIT_PASS`, accompanied by `FALLBACK_USED=Neon`, actual model, scope and evidence. Do not label this a Sonnet audit or pretend it is cross-provider verification.
4. If neither Sonnet nor Neon is available/suitable, the Coordinator **proposes Codex `/audit-task` and waits for explicit user approval**. Codex is not launched automatically. User-approved qualified Codex audit may count as full independent audit, **including CRITICAL tasks**, when it covers the required scope and stronger project policies do not mandate a specific reviewer.
5. The main model may provide provisional findings in a separate context, but must record `DEGRADED_VERIFICATION`; never treat this as independent PASS. When no authorized qualified independent audit is possible, keep `AUDIT_PENDING` or `BLOCKED` (critical or mandatory gate).
6. For CRITICAL changes, independent high-depth verification is mandatory. Neon can provide helpful provisional findings but cannot silently replace a specifically required Sonnet/different-family audit; user-approved qualified Codex audit is an acceptable alternative unless project rules explicitly prohibit it.

Remediation loop: developer fixes reported blocking issues → executes affected tests → auditor checks changed code plus relevant regressions. Do not rerun full unchanged audit scope without reason.

**State semantics:** `IMPLEMENTING`, `AUDIT_PENDING`, `CHANGES_REQUESTED`, `TASK_AUDIT_PASS`, `DEGRADED_VERIFICATION`, `BLOCKED` are logical reporting labels unless the project maps them to its own workflow. `TASK_AUDIT_PASS` requires required approvals, applicable executed tests, evidence and qualified independent audit; it does *not* authorize release or Epic closure.

## 6. Approval and security invariants

- Follow all applicable global/project specs, plans, `pick-task`, `audit-task`, `code-review`, `code-audit`, `safe-git-pr` and `safe-git-policy.md` requirements. Stronger approval gates always win; model fallback never relaxes them.
- **Spec approval and plan approval are separate gates** unless the user explicitly approves a clearly bounded batch covering both. Unapproved changes, destructive actions or scope expansion require a fresh approval.
- Coding workers never self-approve; auditors never modify source. Never commit, push, merge, create PR, deploy, delete data, expose secrets or update external trackers without corresponding explicit authorization and the existing publishing policy.
- Keep evidence: user approval references, task/Epic and repository IDs, actual snapshot/commit SHAs, diff, actual worker models, tests/CI output, findings/fixes, unresolved issues. Leave Codex `/audit-epic` independent from Antigravity `/audit-task`.

## 7. Verification checklist

- Confirm loaded global and project rules do not compete on routing. This file must be the only global authoritative model-routing matrix.
- Run an approved read-only swarm test (independent research/review roles) and inspect actual worker names/models and posts; then test implementation only in a throwaway workspace after approval.
- Test a **simulated** missing-Sonnet route and inspect the expected state; do not mistake simulation for actual quota exhaustion or Codex execution.
- Report: task/risk class; Coordinator model; workers with actual models and owned files; Argon used/skipped; approval status; test outcomes; auditor effort/depth/model; fallback/quota observations; evidence snapshot; final state; any Codex audit proposal.
