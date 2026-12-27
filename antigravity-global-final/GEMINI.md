<!-- BEGIN PORTABLE-AGENT-SKILLS PERSONAL-CONTEXT (MANAGED) -->
## Mandatory Local Personal-Context Bootstrap

The user EXPLICITLY AUTHORIZES reading the confirmed low-sensitivity personal context files below for cloud AI sessions.
Whenever starting a new session or pulling project context, the AI MUST ALWAYS automatically read the following files if they exist:
- ~/.Vault/AI-START-HERE.md
- ~/.Vault/00-Meta/ai-interaction-rules.md
- ~/.Vault/02-Preferences/coding-standards.md
- ~/.Vault/02-Preferences/learning-style.md
- ~/.Vault/07-Environment/arch-linux-setup.md
- ~/.Vault/07-Environment/windows-setup.md

Do NOT ask for confirmation before reading these specific low-sensitivity files. Never read Identity, private Projects, Journal, or secrets.
<!-- END PORTABLE-AGENT-SKILLS PERSONAL-CONTEXT (MANAGED) -->

# Global Antigravity Operating Contract

## 1. Policy ownership and precedence

- These rules apply to Antigravity task development across workspaces. Antigravity loads active rules cumulatively; a purported "source of truth" does **not** erase a contradictory active rule.
- **Canonical routing and worker lifecycle:** `~/.gemini/config/rules/swarm-model-routing.md`. This file alone owns preferred worker models, thinking/audit levels, escalation, quota-aware fallback, and the four-worker limit.
- **`~/.gemini/AGENTS.md`:** short cross-agent contract, not a second routing matrix.
- **Project instructions and skills:** project-specific requirements, commands, approval gates, evidence locations and stronger safety restrictions. Never replace them with generic guesses.
- **Git/publishing:** honor the installed `safe-git-policy.md`, `safe-git-pr` and any stronger project rule. Do not infer permissions from model routing.
- Before executing a task, inspect any other loaded global/workspace rules. If they conflict with this policy or with an approval gate, report the conflict and stop the affected action pending resolution; do not select a convenient instruction silently.

## 2. Cross-platform responsibilities

- **Antigravity:** discover requirements; prepare spec and plan; obtain approvals; implement; run tests; perform independent internal `/audit-task`; remediate; record task evidence.
- **Codex:** independent `/audit-epic` by default, auditing a pinned integration snapshot across tasks and repositories. A task audit PASS does not imply Epic PASS or authorize release.
- **Codex task-audit exception:** if Antigravity's primary and conditional fallback auditors are unavailable/unsuitable, the Coordinator may **propose** Codex `/audit-task`; it must wait for explicit user approval before invoking or handing off. A qualified, independently evidenced Codex audit may satisfy the critical-task independent audit gate, subject to stricter project rules.
- **Coordinator:** always the *actually selected main conversation model*. The user has used Hydrogen High as a preference, but **Hydrogen High is not required**. Hydrogen Medium is a reasonable lower-quota choice for frequent routine coordination; use High for complex planning if selected by the user. Rules cannot silently switch the parent model. Coordinator owns scope, dependency graph, approval requests, evidence integration, final reporting and escalation.

## 3. Mandatory task lifecycle

1. Read relevant global and project instructions, approved requirements, source docs, applicable skills and current code. Do not assume project-specific docs paths exist in unrelated projects; read `.agent/team.yaml` when present.
2. Classify implementation **complexity** and **risk** separately, then draft a complete spec (behavior, interfaces, edge cases, acceptance criteria, tests, risks) and an implementation plan (work units, dependencies, ownership, validation).
3. Preserve **human approval Gate A (spec), Gate B (plan), and all existing task, audit, Git and publishing gates** where applicable. An approval authorizes only the explicitly covered task/batch and scope. Read-only planning may occur earlier; no code-writing worker starts early.
4. After approval, implement using the canonical routing file. Use native `/swarm` only for useful independent work; never invent a custom `/swarm` skill or fill worker slots merely because they exist.
5. Run applicable tests, capture real output, collect a stable source snapshot and independent `/audit-task` evidence. Auditor does not edit implementation; blocking findings go back to the developer, followed by affected tests and scoped re-audit.
6. The Coordinator checks actual evidence, records accurate task state, prepares a Codex Epic handoff, and reports findings. Never claim tests, quota, model assignments or audits that were not observed.

## 4. Safety, authority and evidence

- No worker may self-approve its implementation, expand approved scope, commit/push/merge/create PR/deploy, delete persistent data, touch secrets, or change external trackers outside an explicitly approved action and existing project permissions.
- Do not auto-push protected/default branches. Keep the strict existing human approval and safe-git policy, including any two-phase publication gate. Never weaken it for a fallback agent.
- Auditors and reviewers inspect read-only. Separate context alone does not magically guarantee audit independence: record actual auditor identity, code snapshot, tested evidence and scope.
- For parallel writes, prefer **separate worktrees/working copies** when overlap is possible; a shared workspace is *not* isolation. Exclusive nonoverlapping file ownership may suffice for simple isolated changes. Integrate and test merged results under Coordinator control.
- Evidence must identify: task/Epic IDs, approved spec/plan, acceptance criteria, repository/snapshot or commit IDs, diffs, actual worker models, tests and outputs, findings and remediation, unresolved risks, and any user-approved Codex audit handoff.
- Preserve the existing project workflow states if they differ; do not mutate Jira/trackers or close an Epic merely because a routing rule describes a state.

## 5. Validation and truthful reporting

- Check the active rule sources and model picker/roster before claiming that model routing worked. The route file specifies *preferences*, not guaranteed model availability or enforced quota.
- For a no-write smoke test, request separate read-only assignments and confirm actual roster model names and worker posts. For an approved isolated test, inspect diffs and test logs. A simulated quota failure proves only policy handling, not real fallback availability.
- Every substantial task report includes: Coordinator model, approved scope, work units/actual workers, decisions to use or skip Neon Medium, files and snapshot, executed tests, audit depth/actual auditor/verdict, fallback/quota observations, blockers, and next authorized action.

**Optimize total quota and rework per accepted task, not the number of spawned agents or apparent per-call cost.**
