---
name: audit-task
version: "2.1.0"
description: "Manually audit the exact local task commit SHA across every affected repository and documentation before publishing. Evaluates against 22 expanded domains and Developer Craftsmanship Gate, classifies findings P0-P3, and generates immutable attempt directories with structured JSON evidence."
---

# audit-task <TASK-ID> — Evidence-Led Task Audit Engine v2

**Portability:** This is an Agent Skills standard verification skill. Resolve `<skill-root>` as the absolute directory containing this `SKILL.md`, and invoke bundled scripts by absolute path.

The command `audit-task <TASK-ID>` executes an independent, fail-closed, evidence-led audit of the exact local implementation commit SHA before code is published or merged. It verifies requirements traceability, the 22 expanded domains, and an explicit **Developer Craftsmanship Gate** (naming, function design, frontend boundaries, type safety, backend layering, security craftsmanship, duplication, comments).

---

## Invocation Contract

```text
/audit-task <TASK-ID>
# Example: /audit-task TASK-E01-002
```

### What Invocation Authorizes:
- Performing read-only static analysis and code inspection across affected repositories.
- Executing safe local verification quality gates (`ruff`, `pytest`, `npm test`, `typecheck`, `docker compose config`).
- Writing immutable audit artifacts to `<docs_root>/agent-work/audits/<TASK-ID>/attempt-<NNN>/`.
- Updating the audit status column in `<docs_root>/agent-work/TASKS.md` (and `CURRENT.md` when that local file exists).

### What Invocation Does NOT Authorize:
- Modifying production application source code.
- Performing automated remediation without human plan approval.
- Stashing, resetting, or modifying dirty working trees to bypass gates.
- Running `git push`, creating pull requests, merging branches, or publishing.
- Installing third-party packages, system tools, or external skills without human approval.

---

## 7-Phase Workflow (audit-task v2)

### Step 0: Skill Version Gate (Mandatory)
Verify this skill matches `MANIFEST.json` (and `origin/main` when online):
```bash
python3 <skill-repo>/resources/scripts/check_skill_version.py --skill audit-task --installed-skill-md <skill-root>/SKILL.md
```
On mismatch, **STOP** and ask the user in plain Vietnamese to run `./update.sh` (or `.\update.ps1` on Windows; `git pull && ./update.sh` when `origin/main` is newer). On `OFFLINE_WARNING` after Tier 1 passes, continue and note it in the summary.
- **Communication & Questions**: Follow [`resources/references/communication-and-questions.md`](../../resources/references/communication-and-questions.md) (evidence artifacts in English; chat summary/questions in plain Vietnamese with 3 parts and A/B/C options).
- **Selective BMAD Pairing**: Consult [`resources/references/bmad-pairing.md`](../../resources/references/bmad-pairing.md) — for `MEDIUM`+ tasks, optionally pair with `bmad-code-review`, `bmad-review`, and `bmad-testarch-nfr` (never replacing `audit_runner.py` or `verdict.json`).

### Pre-Flight: Project Config Check (`.agent/team.yaml`)
If `<workspace-root>/.agent/team.yaml` is missing, **do NOT silently fall back to hardcoded project defaults**. Run `python3 <skill-root>/scripts/workspace_state.py --scan --workspace <workspace-root>`, ask the user for `project_name`, `docs_root`, `kb_root` (optional), `repositories` (with `gates`), and `members`, and write `.agent/team.yaml` before running Phase 0.

### Phase 0: Task Eligibility & Workspace Preflight
Run the preflight script before reading any code. It performs every Phase 0 check in one command:
```bash
python3 <skill-root>/scripts/audit_preflight.py --workspace <workspace-root> --task-id <TASK-ID>
```
| Check | Fails when |
|---|---|
| `TASK_ROW` | the Task cell is missing from `TASKS.md`, or its status is not `IMPLEMENTED_AWAITING_AUDIT` |
| `PLAN_BOUND` | the plan, or any `<TASK-ID>-remediation-*` plan, is missing or its SHA-256 is not recorded as `plan_content_sha256` in `DECISIONS.md` |
| `SPEC_BOUND` | a named SPEC file is missing, has no Gate A entry, or changed after approval (a SPEC approved before digest binding only warns) |
| `CLEAN_TREES` | a target repository, or `<docs-repo>`, has uncommitted changes (atomic claim files are ignored) |
| `TARGET_SHAS` | the SHA recorded in the ledger `Test evidence` cell is not the HEAD of a code repository |
| `ENVIRONMENT` | `git`, `uv` with fastapi and sqlalchemy, `node`/`npm` with `node_modules`, or `docker compose` is missing for a repository the task touches |
| `CLASSIFICATION` | warns when the class computed from the real diff is above the class in the plan header (`LIGHT`, `MEDIUM`, `HEAVY`, `CRITICAL`); the audit depth follows the higher class |
| `PLAN_SCOPE` | production code changed outside the plan's `declared_files` (tests and documents only warn; a `LIGHT` task only warns; `--accept-undeclared repo:path` records an agreed exception) |
| `KB_VALID` | `<kb-repo>/scripts/validate_kb.py` exits non-zero |
| `KB_PINS` | a KB entry pins a changed file and the plan says `KB Impact: NONE`, or says `UPDATE_REQUIRED` but a pin is stale or `<kb-repo>` has no commit (`VERIFY_ONLY` warns) |
| `REVIEW_PRESENT` | no pre-commit review exists, it is not `APPROVED_TO_COMMIT`, or the content fingerprints in its JSON sidecar no longer match HEAD (a review without a sidecar only warns) |
| `SEMANTIC_REVIEW` | the class computed from the diff is `HEAVY` or `CRITICAL` and the review has no independent semantic review (`DEGRADED_VERIFICATION` warns) |
| `GATES_AT_COMMIT` | with `--run-gates`: a repository gate fails when run one command at a time at HEAD (a failing full Billy-Skill suite only warns) |
| `PG_EVIDENCE` | the diff touches PostgreSQL-only code and no PostgreSQL is available, or, with `--run-gates`, the PostgreSQL run skipped, failed or errored a test |

- **Exit 0** (PASS, or WARN only): continue to Phase 1 and mention each WARN in the audit summary.
- **Exit 1**: STOP. Report the failed checks to the human. Do not run Phases 1-7 and do not write an attempt directory. `audit_runner.py` repeats this preflight and refuses with `PREFLIGHT_FAILED` (exit 2).
- To record an environment blocker anyway, run `audit_runner.py` with `--blocked '<reason>'`; that writes an immutable `BLOCKED` attempt.

### Phase 1: Freeze Scope Manifest (`manifest.json`)
Run scope resolution to lock the audited target:
```bash
python3 <skill-root>/scripts/resolve_task_scope.py \
  --task-id <TASK-ID> \
  --workspace <workspace-root> \
  --output manifest.json
```
- Dynamically resolves affected repositories (docs-only tasks audit docs only; backend/frontend tasks resolve exact Git roots).
- Records `base_sha` (merge-base with `main`), `target_sha` (HEAD), and list of `changed_files`.
- Maps the dependency cone (callers, consumers, DTOs, schemas, migrations, tests).
- Detects unmanifested repositories (scope creep).

The manifest also records what the diff touches, so nothing is judged from the plan alone:
- `classification_declared` (plan header), `classification_computed` (from the real diff) and `classification` (the higher), plus `audit_depth` (`LOW`, `MEDIUM`, `HIGH`), `requires_pg_evidence` and `risk_signals`.
- `domain_applicability`: for each of the 22 domains, whether the diff touches it and why (or an `AUTO: <reason> [<rule id>]` justification).
- `dependency_cone`: importers (`consumers`), `tests`, `schemas`, `migrations` and `contracts` of the changed files.

Seed the evidence file with the domains the diff does not touch, then add one record per applicable domain:
```bash
python3 <skill-root>/scripts/resolve_task_scope.py --task-id <TASK-ID> --workspace <workspace-root> \
  --output manifest.json --seed-evidence evidence.jsonl
```
Seeded records are `N/A` with `auto_generated: true`. Marking an applicable domain `N/A` needs an explicit `OVERRIDE: <reason>`, otherwise the validator rejects the evidence.

### Phase 2: Traceability & Requirements Audit
Trace every Acceptance Criterion (AC) from the approved SPEC and plan:
```text
Acceptance Criterion -> Plan Step -> Implementation Location -> Automated Test -> Evidence
```
- Status: `VERIFIED`, `PARTIAL`, `MISSING`, or `NOT_APPLICABLE`.
- Any missing acceptance criterion or unapproved feature creep yields a `P1` finding.

### Phase 3: 22-Domain Verification
Audit the task diff and dependency cone against the comprehensive 22 domains in `references/audit-domains.md`:
1. Requirements & Traceability
2. Business Correctness
3. Authentication & Sessions
4. Authorization & RBAC
5. Input & Output Safety
6. Evidence & File Handling (MinIO 20MB)
7. Data & Privacy (PII Masking)
8. AI & Model Security
9. AI Quality & Governance
10. RAG & Chatbot Provenance
11. API & Contract Compatibility (`SPEC-E00`)
12. Database & Migrations (Alembic)
13. Frontend UI States (5 states, zero `any`)
14. Accessibility (WCAG 2.1 AA) & UX
15. Performance & Resilience (p95 < 2s)
16. Observability & Audit Log
17. Infrastructure & Container Isolation
18. CI & Supply Chain
19. Dependencies & Licenses
20. Testing Quality
21. Maintainability & Code Hygiene
22. Backup & Recovery

*Fail-Closed Rule: Zero default passes. `COVERED` requires explicit code location or command ID. `N/A` requires written justification. `UNKNOWN` causes `BLOCKED`.*

**Audit depth** (from the manifest `audit_depth`; the preflight never lowers it):

| Depth | Classes | What to do |
|---|---|---|
| `LOW` | `LIGHT` | Applicable domains on the diff, acceptance-criteria trace, quality gates, KB drift. |
| `MEDIUM` | `MEDIUM` | `LOW` plus the craftsmanship ledger A-H, edge cases of the changed behaviour, test-oracle quality. |
| `HIGH` | `HEAVY`, `CRITICAL` | `MEDIUM` plus a threat model of the entry points, architecture and regression review of the dependency cone, and an adversarial re-check of every `P0`-`P2` finding before it is recorded. |

A lower depth shortens the work on applicable domains; it never makes a domain optional. Every domain still needs a record, and `N/A` on an applicable domain needs `OVERRIDE:`.

### Phase 4: Developer Craftsmanship Gate
A dedicated, required ledger for code tasks evaluating 8 craftsmanship dimensions (see `references/developer-craftsmanship.md`):
- **A. Naming & Semantic Clarity**: Strict domain vocabulary, affirmative booleans, no vague abbreviations.
- **B. Function Design**: Single responsibility, clear error envelopes, no hidden mutation.
- **C. Frontend Component Boundaries**: Cohesion, coupling, testability (no rigid line-count limits).
- **D. Frontend State & Type Safety**: Zero `any`, no `as unknown as`, 5 UI states, relative API calls (`/api/v1/...`).
- **E. Backend Architecture**: Transport in `app/api/`, business logic in `app/modules/`, async SQLAlchemy 2.0.
- **F. Security Craftsmanship**: Zero plaintext secret/PII logging, server-side authorization enforcement.
- **G. Duplication & Abstraction**: Zero dead code, no premature abstraction, single-source business invariants.
- **H. Documentation & Comments**: Explain "why" not "what", traceable TODOs (`TODO(TASK-E??-???):`), forbidden `"Generated by AI"` / `Co-authored-by:` in code/comments (trailing `[AI]` required on AI-generated commit/PR titles per `KB-CORE-010`).

### Phase 5: Security Threat Audit & Fallback
Follow the threat modeling sequence in `references/security-playbook.md`:
- Model actors, assets, entry points, trust boundaries, and abuse cases.
- If third-party security skills are discovered via `find-skill`, evaluate via 10-Point Candidate Gate and obtain human approval.
- When no third-party skill is approved:
  ```text
  Security Skill Mode: SECURITY_SKILL_FALLBACK
  ```
  Built-in 22-domain security policies are fully enforced.

### Phase 6: Automated Test Execution Evidence
Run the gates **one command at a time**; parallel runs made `npm run lint` exit 2 in two earlier attempts. The preflight runs the same gates at HEAD when asked:
```bash
python3 <skill-root>/scripts/audit_preflight.py --workspace <workspace-root> --task-id <TASK-ID> --run-gates
```
Capture each command you rely on as evidence:
```bash
python3 <skill-root>/scripts/capture_command_evidence.py \
  --repo <repo-name> \
  --command "<gate-command>" \
  --output evidence.jsonl
```
- Records: command, commit SHA, start/finish UTC, real exit code, pass/fail/skip counts, stdout SHA-256.
- Redacts secrets, tokens, and authorization headers.
- **No Hardcoded PASS**: Nonzero exit code is recorded as failure; `NOT_RUN` is never converted to `PASS`.

**PostgreSQL evidence.** When the diff touches PostgreSQL-only code (the manifest says `requires_pg_evidence`), a run on SQLite proves nothing: about 40 backend tests skip without PostgreSQL, and four of the five test files skip on any exception. Run the suite with:
```bash
python3 <skill-root>/scripts/pg_test_run.py --backend <workspace-root>/<backend-repo> --start-container
```
- Uses `MIGRATION_DATABASE_URL` when it is set; otherwise `--start-container` starts a throwaway `postgres:16-alpine` on `127.0.0.1` with a random password and removes it afterwards (`DEC-AW-047` R6).
- The run is evidence only when pytest exits 0 **and** its summary shows zero skipped, failed and errored tests.
- Exit 3 means no PostgreSQL is available (Docker is not running, or no URL). The script never starts the Docker daemon and never uses `sudo`; ask the human to start Docker, or record a `BLOCKED` attempt.

### Phase 7: Adversarial Verification, Validation & Report
1. Verify findings against false positives.
2. Validate the complete evidence bundle:
   ```bash
   python3 <skill-root>/scripts/validate_audit_evidence.py \
     --manifest manifest.json \
     --evidence evidence.jsonl \
     --findings findings.json
   ```
3. Derive final gate verdict:
   ```bash
   python3 <skill-root>/scripts/derive_verdict.py \
     --manifest manifest.json \
     --evidence evidence.jsonl \
     --findings findings.json
   ```
4. Render human-readable report:
   ```bash
   python3 <skill-root>/scripts/render_audit_report.py \
     --manifest manifest.json \
     --evidence evidence.jsonl \
     --findings findings.json \
     --output report.md
   ```
5. Write the immutable attempt with `audit_runner.py`. It is the only step that creates `attempt-<NNN>/` and `verdict.json`, and it repeats the preflight:
   ```bash
   python3 <skill-root>/scripts/audit_runner.py \
     --task-id <TASK-ID> \
     --workspace <workspace-root> \
     --audits-dir <workspace-root>/<docs-repo>/agent-work/audits \
     --manifest-file manifest.json \
     --evidence-file evidence.jsonl \
     --findings-file findings.json
   ```
   Always pass `--workspace`. When the preflight fails only because production code lies outside the plan's declared files and the human agrees, repeat `--accept-undeclared <repo>:<path>` (the same option `audit_preflight.py` has); the agreed paths are recorded in `verdict.json` as `accepted_undeclared`. Without `--workspace` the preflight cannot read the ledger and is skipped; `verdict.json` then records `"preflight": "SKIPPED_NO_WORKSPACE"` and `audit-epic` does not count the attempt as a completed task. A line in `evidence.jsonl` that is not a JSON object, a record of an unknown type, or a command record without a real `commit_sha` stops the run with exit 2 and writes nothing. With `--blocked` or `--stale` the attempt is still written and the unusable records are listed in `validator_errors`.

---

## Standardized Severity & Verdict Models

### Severities
- **P0 (Critical)**: Exploitable vulnerability, secrets in code/logs, container boundary breach, data loss migration, build break.
- **P1 (High)**: Missing auth/RBAC checks, contract breaks, unhandled runtime crashes, missing acceptance criteria.
- **P2 (Medium)**: Missing rate limiting, N+1 queries, unapproved dependencies, missing UI loading/empty states.
- **P3 (Low / Suggestion)**: Code style suggestions, cosmetic UI improvements, minor documentation typos.

*Rule: Any open **task-related** P0, P1, or P2 finding triggers `AUDIT_FAIL`.*

A finding that existed before the task and is not exposed by it is `PRE_EXISTING_OUT_OF_SCOPE` (`is_preexisting: true`). It is logged for the backlog and does **not** fail the audit. Each one names a `follow_up_task` (an existing `TASK-...` row) or `NEEDS_BACKLOG`, so debt is recorded once and not re-reported by every later audit. `REQUIRED_DEPENDENCY` findings (the task relies on the broken code), `INTRODUCED_BY_TASK` and `EXPOSED_BY_TASK` findings always block, even when `is_preexisting` says otherwise; any other scope value (auditors have written `IN_RANGE`, `PRE_EXISTING_GOVERNANCE` and more) and a missing one leave the decision to a boolean `is_preexisting: true`, so write `PRE_EXISTING_OUT_OF_SCOPE` for debt that must not block. `derive_verdict.py`, the report renderer and `audit-epic` use the same predicate (`workspace_state.is_preexisting`).

### Verdict Matrix
| Verdict | Condition | Resulting Task State | Next Step |
|---|---|---|---|
| `PASS` | Full required coverage; zero open task-related findings (pre-existing findings are only listed). | `READY_TO_PUBLISH` | Present report to user. |
| `PASS_WITH_WARNINGS` | Full required coverage; only non-blocking P3 suggestions remain. | `READY_TO_PUBLISH` | Present report to user. |
| `AUDIT_FAIL` | At least one task-related P0, P1, or P2 finding, a failed gate command, or missing acceptance evidence. | `AUDIT_FAIL` | Return to `pick-task` for remediation. |
| `BLOCKED` | Missing required environment/fixture, dirty worktree, or unknown domain. | `BLOCKED` | Record blocker and stop. |
| `INVALID_STATE` | Task not in `IMPLEMENTED_AWAITING_AUDIT` or missing approved plan. | `INVALID_STATE` | Complete prior steps. |
| `STALE` | Commit SHA or working tree altered during or after audit. | `STALE` | Re-audit new commit SHA. |

---

## Immutable Audit Attempt Directory (v2)

All evidence is written to:
```text
<docs-repo>/agent-work/audits/<TASK-ID>/attempt-<NNN>/
├── manifest.json
├── evidence.jsonl
├── findings.json
├── report.md
└── verdict.json        # verdict, resulting status, classification, audit depth, statistics, validator errors
```
`verdict.json` is what `audit-epic` reads, so the task audit and the epic audit use the same verdict for an attempt. `audit-epic` counts a task as completed only when its latest attempt is `PASS` or `PASS_WITH_WARNINGS` and passed the preflight. Attempts written before `verdict.json` existed are judged with the same pre-existing rule. A `verdict.json` that is unreadable or names an unknown verdict makes the attempt `INVALID_STATE`, never a pass.

### Legacy Compatibility
- Historical `attempt-001.md` files are preserved untouched and registered in `LEGACY_AUDITS_REGISTRY.md`.
- Attempt resolver increments sequentially: If `attempt-001.md` exists, next is `attempt-002/`.
- Summary table in `<docs-repo>/agent-work/TASKS.md` links to `audits/<TASK-ID>/attempt-<NNN>/report.md` for v2 attempts.

---

## Remediation Workflow on `AUDIT_FAIL`

1. The auditor records findings in `findings.json` and renders `report.md`.
2. Task status in `TASKS.md` (and `CURRENT.md` when it exists) transitions to `AUDIT_FAIL`.
3. To remediate, the human assignee or agent runs:
   ```text
   pick-task <TASK-ID>
   ```
4. `pick-task` reads the latest audit attempt findings, drafts a focused remediation plan, obtains human plan approval, implements fixes with TDD, executes pre-commit review, and creates a new commit.
5. Prior audit attempt becomes stale; a full new audit attempt (`attempt-<NNN+1>/`) is executed.
