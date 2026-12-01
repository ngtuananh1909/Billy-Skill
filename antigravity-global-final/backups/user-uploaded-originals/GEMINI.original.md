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

# Global Antigravity Task Orchestration

> **Source of truth** for task routing. `~/.gemini/AGENTS.md` is a brief summary. Model names are preferences: rules cannot select models, control quota, or prove that subagents ran. Verify runtime assignments. Do **not** create a custom skill named `/swarm`; use Antigravity’s native `/swarm` when appropriate.

## 1. Ownership and Coordinator

- **Antigravity:** task specs/plans, approval gates, implementation, tests, internal `/audit-task`, remediation and task evidence.
- **Codex:** independent `/audit-epic` against exact repo snapshots. Do not duplicate every task audit in Codex or mark an Epic ready from task PASS reports alone.
- **Coordinator:** the **current main conversation model**; prefer **Gemini 4 Hydrogen Medium** for high-volume routine coordination **if explicitly selected and available**. If an Orchestrator mode or a different main model is selected, respect its actual operation. Coordinator owns dependency planning, approvals, delegation, integration and final acceptance; it must not pretend its own review is independent.

## 2. Cost-aware model routing

| Role / class | Preferred model | Scope |
|---|---|---|
| `LIGHT_DEV` | **Gemini 3.8 Flash High** | Mechanical changes, boilerplate, isolated scripts/tests with clear acceptance criteria |
| `DEFAULT_DEV` | **Gemini 4 Hydrogen Medium** | Standard APIs, features, localized bugs, routine refactoring and tests |
| `ADVANCED_DEV` | **Gemini 4 Hydrogen High** | Complex logic, concurrency, cross-module integration, high-risk code |
| `LEAD_REVIEWER` | **Gemini 4 Argon High**, conditional | Architecture, dependency design, plans, security-sensitive contracts, ambiguous requirements |
| `TASK_AUDITOR` | **Claude Sonnet 5.5 Thinking**, primary | Independent read-only task audit of stable implementation |
| `AUDIT_FALLBACK` | **Gemini 4 Neon High**, conditional | Only when Sonnet unavailable **and** Gemini quota reserve for Hydrogen is safe |
| `LAST_RESORT` | Current main model | Provisional findings; mark **`DEGRADED_VERIFICATION`**, not independent audit PASS |

Resolve exact offered model and thinking level before spawning. Workers commonly inherit the coordinator model unless explicitly assigned. **Record observed worker model IDs** from the swarm roster; never report planned assignments as successful executions. Quota state is `UNKNOWN` unless observed.

**Classify by complexity AND risk.** Any auth/authorization, secrets, destructive migration, data integrity, production change, or sensitive cross-service contract escalates immediately to advanced implementation and stronger review regardless of line count.

## 3. Adaptive review and economical escalation

- **LIGHT:** Flash High if bounded and low-risk; otherwise Hydrogen Medium. No swarm for trivial edits.
- **MEDIUM:** Hydrogen Medium by default; Sonnet audit is the normal independent quality gate. Argon **not** routinely called.
- **HEAVY:** Hydrogen High; request Argon plan/architecture review when warranted; Sonnet audit and relevant tests mandatory.
- **CRITICAL:** approved plan, sufficiently capable developer (normally Hydrogen High), justified Argon architecture review, and qualified independent audit. Do not use weaker fallback to silently bypass mandatory security review.
- **Argon is not a permanent reviewer.** Do not duplicate Sonnet’s line-by-line audit. Avoid redundant Argon review when Orchestrator (Argon) already covers the same design decision.
- **Flash → Hydrogen Medium** after at most two *different* unresolved attempts, or immediately if task exceeds Flash scope. **Hydrogen Medium → High** after at most two unresolved attempts or new complexity. **Hydrogen High → Argon** for design/spec blockers. Escalate sensitive risks immediately.
- Each escalation carries approved spec, exact failure/test evidence, relevant diff and attempts made. Do not repeat the same failed action or re-scan the entire repo without cause.

## 4. `/pick-task` approval and implementation lifecycle

1. Read project `AGENTS.md`/`GEMINI.md`, relevant source of truth, skills, dependencies and current code.
2. Prepare **spec**: behavior, interface, edge cases, acceptance criteria, tests and risks.
3. Prepare **plan**: bounded work units, dependencies, file/worktree ownership, model/risk routing and validation commands.
4. Obtain **human approval** at existing spec/plan gates before changing implementation. Read-only discovery and proposal may occur earlier; approvals never transfer to unrelated tasks.
5. Execute approved code/test work. If there is a new design choice, dangerous operation, scope expansion or blocker, stop and request relevant approval.
6. Have Sonnet independently audit a stable diff/snapshot; request Neon fallback only under the quota rules below. Return blocking findings to developer and recheck affected code and regressions.
7. Coordinator verifies actual evidence and produces task handoff data; no automatic commit, push, merge, PR creation, deployment or Epic closure.

Preserve all stricter project skills and gates including `pick-task`, `project-orchestrator`, `code-review`, `code-audit`, `safe-git-pr`, and project-specific security requirements. Routing rules never override these.

## 5. Native `/swarm` (only useful parallelism)

Use native `/swarm` only where work splits safely into independent files/packages/tasks. Prefer fewer workers; **up to four Hydrogen coding workers** is a historical soft ceiling, not a requirement. Do not spawn Argon workers solely to fill slots. Separate write ownership or use isolated worktrees; **`workspace: share` is not isolation**. Run tightly coupled changes sequentially.

Every worker brief contains:

```text
TASK_ID / WORK_UNIT_ID:
ROLE / REQUESTED_MODEL_AND_EFFORT:
OBJECTIVE / APPROVED_SPEC_AND_PLAN:
DEPENDENCIES / OWNED_FILES_OR_WORKTREE:
FORBIDDEN_FILES / ALLOWED_ACTIONS:
ACCEPTANCE_CRITERIA / REQUIRED_TEST_EVIDENCE:
STOP_CONDITIONS / APPROVAL_STATUS:
```

Do not start writing workers before approval. Assign model/effort explicitly and check actual roster. Keep coordinator available. Independent completed units may enter audit while other units continue, but only on **stable snapshots**. Native swarm verifiers/monitors do **not** automatically count as a Sonnet task audit. Reviewers/auditors work read-only. Workers cannot independently authorize Git operations, destructive actions, or deployments.

## 6. `/audit-task` and quota-aware fallback

**Sonnet 5.5 Thinking is primary auditor.** It independently inspects code, diff, approved spec, acceptance criteria, test evidence, correctness, craftsmanship (naming, modularity, maintainability), security, validation, API contracts and regressions. It does not modify code or trust developer summaries as proof.

Fallback order:

1. If Sonnet unavailable, record the observed reason (not a guessed quota value).
2. Consider **Neon High** only if observed Gemini quota leaves enough capacity for Hydrogen development. If quota is unknown or insufficient, prefer **`AUDIT_PENDING`** to sacrificing coding capacity.
3. Neon must audit in an isolated read-only context. Record `FALLBACK_USED=Neon`, model, findings and test evidence; **never claim Sonnet was used**.
4. If only the main Coordinator can review, mark **`DEGRADED_VERIFICATION`**. This is **not** independent PASS.
5. For **CRITICAL** changes or any task whose policy specifically requires Sonnet/different-family review, missing mandatory independent review means **`BLOCKED`** even if Neon produced useful provisional findings.

**Code-fix loop:** Developer implements/tests → stable snapshot → auditor reports findings → developer fixes → affected tests run → auditor rechecks affected scope. Avoid full re-audits of unchanged code without a reason.

**Task states:** `IMPLEMENTING`, `AUDIT_PENDING`, `CHANGES_REQUESTED`, `TASK_AUDIT_PASS`, `DEGRADED_VERIFICATION`, `BLOCKED`. `TASK_AUDIT_PASS` requires required approvals, executed applicable checks, accepted findings and sufficiently independent required audit. Nothing may be marked PASS merely because code compiles.

## 7. Security, evidence and Codex handoff

- Preserve all existing user gates for spec, plan, commit, push, PR, merge, deploy, cleanup and data changes. Never permit a worker to silently override another worker's files, delete persistent data, expose secrets, or expand approved scope.
- For each task, save evidence in the **project's actual existing location** (do not invent folder paths): Task/Epic IDs, approved spec/plan, acceptance criteria, repo and commit/snapshot IDs, diff, actual implementing/auditing models, tests/CI genuinely run, findings/fixes, dependencies, integration contracts, and unresolved risks.
- Codex owns subsequent independent `/audit-epic` across task boundaries, services, tests, security and requirement traceability. Antigravity task audit PASS does **not** authorize production release or Epic closure.

## 8. Verify that routing really works

1. **Config discovery:** Confirm global `~/.gemini/AGENTS.md` and `~/.gemini/GEMINI.md` are loaded. Inspect any still-active legacy `~/.gemini/config/rules/swarm-model-routing.md`; if conflicting, report and reconcile with human approval rather than silently ignoring it.
2. **Read-only smoke test:** Run a native `/swarm` with distinct independent assignments (Argon: architecture; Hydrogen: tests; Sonnet: independent verification), with no source edits. Observe worker **roster and actual model IDs**, briefs and posts. Textual claims alone are not proof.
3. **Isolated approved write test:** In a throwaway repo, assign two disjoint file sets to coding workers, execute tests and Sonnet audit; verify diffs, ownership and approval gates. No commit, push or deploy.
4. **Negative/fallback test:** Confirm an unapproved change never starts. Simulate unavailable Sonnet as a **policy test**, and check for Neon conditional routing or `AUDIT_PENDING`/`DEGRADED_VERIFICATION`. Do not claim the simulated condition was a real quota event.
5. In Antigravity CLI, use `/swarm board` or `Alt+S` to inspect the roster. Validate quota/usage from a supported live UI/command before claiming remaining capacity.

## 9. Required coordinator report

```text
TASK_ID / COMPLEXITY / RISK:
APPROVALS:
ACTUAL_COORDINATOR_MODEL:
WORKERS: [role, actual model, owned scope, status]
ARGON_REVIEW: [used/skipped, rationale, findings]
CHANGED_FILES / SNAPSHOT:
TESTS_EXECUTED / RESULTS:
TASK_AUDIT: [actual auditor, evidence, findings, verdict]
FALLBACK_USED / OBSERVED_QUOTA_STATUS:
BLOCKERS / FINAL_TASK_STATE:
CODEX_EPIC_HANDOFF:
```

**Optimize quota per VERIFIED task**, not quota per model call. Extra workers, redundant reviews, and repeated failures may cost more than using a stronger model once.
