---
name: audit-epic
version: "2.1.0"
description: "Comprehensive, independent, evidence-led cross-repository audit of an entire Epic snapshot on main (or pre-integration branch). Verifies task audit ledgers, bidirectional AC traceability, cross-repo contracts, and 8-axis Developer Craftsmanship before proposing EPIC_READY."
---

# audit-epic <EPIC-ID> — Evidence-Led Epic Audit Engine

**Portability:** This is an Agent Skills standard verification skill. Resolve `<skill-root>` as the absolute directory containing this `SKILL.md`, and invoke bundled scripts by absolute path.

The command `/audit-epic <EPIC-ID>` executes an independent, cross-repository, evidence-led audit of an entire Epic. It audits integrated snapshots on `main` (or pre-integration feature branches), verifies that every task in the epic has verified v2 audit evidence, validates bidirectional requirements traceability, runs cross-repository integration checks, evaluates an **8-Axis Developer Craftsmanship Gate**, and proposes `EPIC_READY`.

---

## Invocation Contract

```text
/audit-epic <EPIC-ID>
# Examples:
# /audit-epic E01
# /audit-epic E00
```

### What Invocation Authorizes:
- Performing read-only static analysis and inspection across all repositories configured in `.agent/team.yaml`.
- Executing safe, non-destructive integration quality gates configured for the project's repositories.
- Writing immutable audit attempt bundles to `<docs_root>/agent-work/epic-audits/<EPIC-ID>/attempt-<NNN>/`.
- Proposing next status (`EPIC_READY`, `EPIC_FAIL`, `EPIC_INCOMPLETE`, `PRE_INTEGRATION_PASSED`).

### What Invocation Does NOT Authorize:
- Marking an Epic as `DONE` in `<docs_root>/agent-work/TASKS.md` (Reserved strictly for the human Project Lead).
- Modifying production application code in backend, frontend, or gateway.
- Running `git push`, creating pull requests, or merging branches.
- Installing third-party packages, system tools, or external skills without explicit authorization.

---

## Step 0: Skill Version Gate (Mandatory)
Verify this skill matches `MANIFEST.json` (and `origin/main` when online):
```bash
python3 <smart5-skill-repo>/resources/scripts/check_skill_version.py --skill audit-epic --installed-skill-md <skill-root>/SKILL.md
```
On mismatch, **STOP** and ask the user in plain Vietnamese to run `./update.sh` (or `.\update.ps1` on Windows; `git pull && ./update.sh` when `origin/main` is newer). On `OFFLINE_WARNING` after Tier 1 passes, continue and disclose the warning.
- **Communication & Questions**: Follow [`resources/references/communication-and-questions.md`](../../resources/references/communication-and-questions.md) for plain-Vietnamese summaries and 3-option questions.
- **Selective BMAD Pairing**: Consult [`resources/references/bmad-pairing.md`](../../resources/references/bmad-pairing.md) — pair with `bmad-retrospective` and `bmad-testarch-trace` for Epic retrospective synthesis and AC traceability checks.

## Project Config Gate (Before Phase 0)
Ensure `<workspace-root>/.agent/team.yaml` exists before running Epic audit scripts. If missing, **do NOT silently fall back to Smart5**: run `python3 <skill-root>/scripts/workspace_state.py --scan --workspace <workspace-root>`, ask the user to confirm project/repo/team metadata, and write `.agent/team.yaml` first.

## Authority Governance Notice

> **IMPORTANT**:
> An audit verdict of `PASS` or `PASS_WITH_WARNINGS` proposes `EPIC_READY`.
> Only the human Project Lead (per `.agent/team.yaml` / project governance) has authority to transition an Epic to `status: DONE` in `<docs_root>/agent-work/TASKS.md`.

---

## Pre-Integration vs. Integrated Main Policy

1. **Integrated Main Snapshot (`INTEGRATED_MAIN`)**:
   - Evaluated when all workspace repositories are checked out on `main` with clean working trees.
   - Eligible for final verdicts: `PASS` or `PASS_WITH_WARNINGS`.
   - Proposes `EPIC_READY`.
2. **Pre-Integration Feature Branch (`FEATURE_BRANCH`)**:
   - Evaluated when tasks are completed on feature branches prior to PR merge into `main`.
   - If all tasks and integration checks pass, the verdict is `PRE_INTEGRATION_PASSED`.
   - Indicates code is ready to merge into `main`, but cannot declare `main` verified until integrated.

---

## Phase 0–7 Execution Workflow

```mermaid
flowchart TD
    P0["Phase 0: Input Validation & Eligibility\nNormalize E01, verify SPEC-E01 exists"] --> P1["Phase 1: Freeze Manifest\nResolve branches, SHAs, cleanliness (manifest.json)"]
    P1 --> P2["Phase 2: Task Ledger Verification\nInspect v2 audit evidence & ancestry (task_ledger.json)"]
    P2 --> P3["Phase 3: Requirements Traceability\nMap SPEC ACs to tasks, code & tests (traceability.json)"]
    P3 --> P4["Phase 4: Cross-Repo Integration Checks\nGateway isolation, DB reversibility, attribution (integration_evidence.jsonl)"]
    P4 --> P5["Phase 5: 8-Axis Developer Craftsmanship Gate\nLayering, contract sync, naming, UI states, types"]
    P5 --> P6["Phase 6: Verdict Derivation (Gate D)\nEvaluate P0-P3 findings, ancestry, snapshot type (verdict.json)"]
    P6 --> P7["Phase 7: Immutable Report & Proposal\nRender report.md & propose EPIC_READY"]
```

### Phase Details

1. **Phase 0 & 1 — Scope Resolution & Manifest Freeze**:
   - Resolves governing `specs/SPEC-<EPIC-ID>.md` and all tasks under `## <EPIC-ID>` in `agent-work/TASKS.md`.
   - Records repository branches, HEAD SHAs, and cleanliness in `manifest.json`.
2. **Phase 2 — Task Audit Ledger Verification**:
   - Verifies each task in the epic has completed audit with modern v2 evidence (`manifest.json`, `evidence.jsonl`, `findings.json`).
   - Checks that task target commit SHAs are ancestors of HEAD in the target branch.
   - Detects uncompleted tasks or legacy-v1 reports without evidence.
3. **Phase 3 — Bidirectional Requirements Traceability**:
   - Maps each SPEC Acceptance Criterion $\leftrightarrow$ Implementing Tasks $\leftrightarrow$ Code $\leftrightarrow$ Automated Tests.
   - Unmapped criteria generate P1 findings.
4. **Phase 4 — Cross-Repository Integration Checks**:
   - Validates gateway network isolation (`gateway_net` vs `internal_net`), port exposures, and `compose.yaml` syntax (`G1`, `G2`).
   - Validates Alembic database migration linearity and downgrade reversibility (`D2`).
   - Scans for banned AI attribution strings across all 7 manifest repositories since the epic's earliest task commit date (`H1`, overridable via `--since`).
   - Runs real subprocess quality gates sequentially (`B1..B4` including `pg_test_run.py`, `F1..F4`, `G1`, `A1..A3` for `smart5-AI`), failing closed (`BLOCKED`) when any gate is `NOT_RUN` or `BLOCKED` (including `--skip-gates`).
5. **Phase 5 — 8-Axis Developer Craftsmanship Gate**:
   - Reads the structured `--craftsmanship <json>` input and `--findings <json>` input; fails closed (`BLOCKED`) if craftsmanship input is missing or invalid, rendering `UNKNOWN` when absent.
   - Axis 1: Cross-Task Architectural Layering
   - Axis 2: API / DTO & Gateway Contract Synchronization
   - Axis 3: Naming, Clarity & Domain Consistency
   - Axis 4: Error Handling & 5 UI States Coverage
   - Axis 5: Type Safety & Validation Strictness
   - Axis 6: Test Oracle Quality & Edge-Case Coverage
   - Axis 7: Documentation, SPEC & Knowledge Base Sync
   - Axis 8: Security & Privacy
6. **Phase 6 — Gate D Verdict Derivation**:
   - Categorizes findings (P0, P1, P2, P3).
   - Generates deterministic verdict: `PASS`, `PASS_WITH_WARNINGS`, `EPIC_FAIL`, `INCOMPLETE`, `PRE_INTEGRATION_PASSED`, `BLOCKED`, `INVALID_EPIC`, `STALE`.
7. **Phase 7 — Report Rendering & Proposal**:
   - Writes immutable `report.md` to `smart5-docs/agent-work/epic-audits/<EPIC-ID>/attempt-<NNN>/`.
   - Outputs CLI summary with authority notice.

---

## Reading each task's audit
`verify_task_ledger.py` reads the latest attempt of every task. It prefers the `verdict.json` that `audit-task` wrote. For older attempts without it, it applies the same rule as the task audit: only task-related P0-P2 findings block, and `PRE_EXISTING_OUT_OF_SCOPE` findings are carried as backlog. A task is therefore never `AUDIT_FAIL` at Gate D for debt its own audit already passed.

## Gate D Verdict Matrix

| Verdict | Conditions | Next Proposed Status |
| :--- | :--- | :--- |
| **`PASS`** | 100% tasks v2 audited on `main`; zero epic-level P0/P1/P2/P3 findings (each task's own pre-existing findings are listed in its attempt and do not count); clean integration. | `EPIC_READY` |
| **`PASS_WITH_WARNINGS`** | 100% tasks v2 audited on `main`; zero epic-level P0/P1/P2 findings; only P3 suggestions open. | `EPIC_READY` |
| **`PRE_INTEGRATION_PASSED`** | 100% tasks verified on feature branches; zero blocking findings. | `PRE_INTEGRATION_PASSED` |
| **`INCOMPLETE`** | One or more tasks in epic are unfinished, unassigned, or legacy-v1 without retro-audit. | `EPIC_INCOMPLETE` |
| **`EPIC_FAIL`** | One or more P0, P1, or P2 findings discovered across tasks or integration boundaries (a task's own pre-existing findings do not count). | `EPIC_FAIL` |
| **`BLOCKED`** | Dirty working tree in any repository, 0 traced acceptance criteria, any Phase 4 gate/scan `NOT_RUN` or `BLOCKED` (including `--skip-gates`), or missing/invalid `--craftsmanship` or `--findings` input. | `BLOCKED` |
| **`INVALID_EPIC`** | Epic ID not found in `TASKS.md` or governing SPEC file missing. | `INVALID_EPIC` |
| **`STALE`** | Working tree or commit SHA modified during/after audit run. | `STALE` |

---

## Standard CLI Usage

```bash
# Run Epic audit for Epic E01 with craftsmanship and findings inputs
python3 Smart5-Skill/core-skills/audit-epic/scripts/epic_audit_runner.py E01 --workspace . --craftsmanship craftsmanship.json --findings findings.json

# Dry-run audit without writing report files (still runs Phase 4 gates unless --skip-gates is passed)
python3 Smart5-Skill/core-skills/audit-epic/scripts/epic_audit_runner.py E01 --workspace . --dry-run

# Output structured JSON result
python3 Smart5-Skill/core-skills/audit-epic/scripts/epic_audit_runner.py E01 --workspace . --json

# Skip Phase 4 subprocess gates (records NOT_RUN and yields BLOCKED)
python3 Smart5-Skill/core-skills/audit-epic/scripts/epic_audit_runner.py E01 --workspace . --skip-gates --since 2026-11-19
```

---

## References

- [`references/epic-audit-rubric.md`](file:///mnt/data/Documents/NCKH/NCKH-Ethostech/Smart5-Skill/core-skills/audit-epic/references/epic-audit-rubric.md): 8-axis Craftsmanship rubric with observable criteria.
- [`references/integration-checklist.md`](file:///mnt/data/Documents/NCKH/NCKH-Ethostech/Smart5-Skill/core-skills/audit-epic/references/integration-checklist.md): Cross-repo verification checklist.
- [`references/epic-evidence-contract.md`](file:///mnt/data/Documents/NCKH/NCKH-Ethostech/Smart5-Skill/core-skills/audit-epic/references/epic-evidence-contract.md): JSON schemas for attempt artifacts.
- [`references/epic-report-template.md`](file:///mnt/data/Documents/NCKH/NCKH-Ethostech/Smart5-Skill/core-skills/audit-epic/references/epic-report-template.md): Report markdown template.
- [`smart5-docs/governance/APPROVAL_GATES.yaml`](file:///mnt/data/Documents/NCKH/NCKH-Ethostech/smart5-docs/governance/APPROVAL_GATES.yaml): Authoritative Gate D definition.
- [`smart5-docs/schemas/epic-audit-report.schema.json`](file:///mnt/data/Documents/NCKH/NCKH-Ethostech/smart5-docs/schemas/epic-audit-report.schema.json): Formal JSON schema for audit reports.
