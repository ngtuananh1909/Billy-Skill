---
trigger: always_on
description: "Global role-based model routing for native Antigravity /swarm"
---

# Global Role-Based Swarm Model Routing Policy

This policy governs the native `/swarm` orchestration tool across all Antigravity projects and workspaces on this system. It operates globally from `~/.gemini/config/rules/swarm-model-routing.md` without requiring project-local copies or overriding the native `swarm` command.

---

## 1. Role-Based Routing Matrix

When creating workers via native `swarm{action:"add", ...}`, assign models according to the worker's designated role:

| Role | Preferred Model Family | Target Model Selection | Fallback Model | Audit Classification |
|---|---|---|---|---|
| **Coordinator** | Current main conversation model | Active parent session model (leave `model` unset or match main) | Main conversation model | N/A |
| **Lead Reviewer** | Gemini 4 Argon | Latest available variant matching `gemini-4-argon*` | Main conversation model | N/A |
| **Brainstorm / Architecture / Planning** | Gemini 4 Argon | Latest available variant matching `gemini-4-argon*` | Main conversation model | N/A |
| **Coding / Implementation** | Gemini 4 Hydrogen | Latest available variant matching `gemini-4-hydrogen*` | Main conversation model | N/A |
| **Independent Audit / Code Review / Security / Verification** | Claude Sonnet | Latest available variant matching `claude-sonnet*` (e.g. `claude-sonnet-4-6`) | Main conversation model | `FULL_VERIFICATION` (Sonnet) / `DEGRADED_VERIFICATION` (Fallback) |
| **Fallback / General Support** | Current main conversation model | Active parent session model | Current main conversation model | N/A |

### Model Selection Rules

1. **Dynamic Resolution**: Query runtime models via `swarm{action:"models", all:true}` before creating workers. Resolve the latest supported variant within each requested family.
2. **No Hardcoded Model IDs**: Do not hardcode static model IDs unless confirmed by the active model picker.
3. **No Silent Substitutions**: If a preferred model is unavailable or unsupported, explicitly record the routing decision, resolved target, and fallback rationale in the swarm log and coordinator handoff.
4. **Coordinator Pinned to Main**: The Coordinator always runs on the current main conversation model.
5. **Lead Reviewer Priority**: When available, Gemini 4 Argon acts as Lead Reviewer even when the Coordinator is a different model.
6. **Transparent Logging**: Record the actual model assigned to each worker in status updates and handover briefs.

---

## 2. Worker Orchestration & Lifecycle

When native `/swarm` is invoked:

1. **Scope Analysis**: Analyze task boundaries, file overlap risks, and sequential dependencies before adding workers.
2. **Requirement Identification**: Explicitly separate brainstorm, architectural planning, coding, verification, and lead review responsibilities.
3. **Lean Swarm Sizing**: Spawn only necessary workers. Do not create multi-agent swarms for trivial, single-file, or straightforward sequential tasks.
4. **Structured Briefs**: Every worker brief must define:
   - Exact role and assigned model.
   - Owned files or deliverables (clear negative scope: what NOT to touch).
   - Upstream dependencies referencing prior sequence numbers (`#seq`).
   - Explicit constraints and verifiable acceptance criteria.
5. **Workspace Isolation**:
   - Parallel coding workers must use isolated workspaces (`workspace:"share"` or `workspace:"branch"`) to prevent write-race collisions and conflicting edits.
   - Reviewers, auditors, and planners must use read-only inspection workspaces (`workspace:"inherit"`).
6. **Evidence Collection**: Each worker must post objective evidence (diffs, test execution logs, terminal output, static analysis results) to the board.
7. **Mandatory Independent Audit**: Implementation cannot be marked complete without an independent audit evaluation posted by a dedicated verification worker.
8. **Mandatory Lead Review**: The Lead Reviewer must evaluate audit findings, craftsmanship, and contract compliance before final acceptance recommendations are reported to the user.

---

## 3. Fallback & Verification Degradation Policy

When a preferred model is unavailable in the model picker, unsupported, rate-limited (HTTP 429), or out of quota:

1. **Fallback Target**: Reassign or spawn the worker using the current main conversation model.
2. **Live Reassignment**: When an active worker hits quota or capacity limits, attempt hot model reassignment via `swarm{action:"model", name:<worker>, model:<fallback>}`.
3. **Graceful Replacement**: If reassignment fails or is unsupported, spawn a replacement worker (`<name>-2`) with an explicit handover brief referencing prior post sequence numbers (`#seq`).
4. **Preserve Evidence**: Completed worker findings, diffs, and evidence must never be silently discarded.
5. **No Infinite Retries**: Never loop indefinitely on quota exhaustion. If no usable model remains in the pool, transition status to `BLOCKED` and escalate to the user.

### Independent Audit Verification Status

- **`FULL_VERIFICATION`**: Claude Sonnet successfully performed the independent audit and verification.
- **`DEGRADED_VERIFICATION`**: Claude Sonnet was unavailable, unsupported, or quota-exhausted; the audit was performed by the main conversation model fallback.
- **Verification Integrity Requirements**:
  - Independent worker isolation is mandatory even under `DEGRADED_VERIFICATION`: the auditor must run in a separate worker conversation, with fresh context, evaluating code and evidence objectively.
  - Never claim Claude Sonnet verified the work when fallback was used.
  - Never treat `DEGRADED_VERIFICATION` as equivalent to full cross-model verification.

---

## 4. Approval & Safety Invariants

Global model routing preserves all project approval gates and safety policies without exception:

1. **Project Instructions Authoritative**: Always read and comply with project-specific instructions (`docs/requirements/`, `AGENTS.md`, project specs) before initiating work.
2. **Human Approval Gates**:
   - Implementation workers may only edit code after explicit task authorization and plan approval.
   - Respect existing SPEC and task plan human approval gates.
3. **Auditor Immutability**: Reviewers and auditors must operate strictly read-only; never modify implementation source files during an audit.
4. **No Self-Approval**: Implementation workers cannot self-approve their own diffs, pull requests, or tasks.
5. **Authoritative Task Status**: Worker subagents cannot update external task tracking status (e.g. smart5-docs ledgers, Jira) without main coordinator authorization.
6. **Publishing Safety**: Respect `safe-git-policy.md`. Never push to protected branches (`main`, `master`, default branch). Never execute `git push`, PR creation, branch merges, deletions, or production deployments without an explicit user instruction in a new turn.
7. **No Fallback Bypass**: Model fallback or degradation never waives, relaxes, or bypasses any approval or verification gate.

---

## 5. Architectural Coexistence & Smart5 Integration

1. **Global Maintenance**: This configuration applies across all repositories from `~/.gemini/config/rules/swarm-model-routing.md`. Repositories do not require local copies.
2. **Smart5-Skill Architecture**:
   - `Smart5-Skill` is the skill source repository.
   - `smart5-docs` remains the single authoritative source of truth for task IDs, hierarchy, specs, and evidence.
   - Jira remains a read/write synchronized visibility mirror managed solely by `jira-sync`.
   - `pick-task` retains mandatory human approval gates for SPEC and task plans.
   - `audit-task` and `audit-epic` retain independent audit evidence requirements.
   - `safe-git-pr` retains strict two-phase publication gates.
3. **Idempotence**: Re-evaluating or re-applying this policy is fully idempotent and introduces zero drift into project working trees.
