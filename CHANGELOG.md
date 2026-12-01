# Changelog

All notable changes to the Smart5 Agent Skills package are documented in this file.

---

## [Unreleased]

Workflow speedup for `pick-task` and `audit-task` (TASK-E00-013, DEC-AW-047). Quality gates are unchanged: the work moves earlier and shrinks for low-risk changes.

### Added
- **Audit preflight (`audit_preflight.py`)**: Phase 0 of `audit-task` runs as a script and stops before any attempt directory exists. It checks the task row and status, the plan and SPEC digests bound in `DECISIONS.md`, clean trees and ledger SHAs equal to `HEAD`, runtime tools, the change classification, plan scope (undeclared production code), plan size, KB validity and pins, the pre-commit review, the semantic review, gate results at the exact commit, and PostgreSQL evidence. `--run-gates` runs the repository gates.
- **Change classification (`classify_change.py`, `risk_rules.json`)**: classes `LIGHT`, `MEDIUM`, `HEAVY`, `CRITICAL` computed from the real diff, audit depth `LOW`, `MEDIUM`, `HIGH`, and applicability for the 22 audit domains.
- **PostgreSQL evidence (`pg_test_run.py`)**: runs the backend suite against PostgreSQL (`MIGRATION_DATABASE_URL`, or a throwaway container with `--start-container`) and counts skipped tests. PostgreSQL-only code needs a run with zero skips.
- **Context pack (`context_pack.py`)**: bounded reading list for `pick-task` (task row and dependencies, SPEC outline and acceptance-criteria ids, matching decisions and questions, KB files to read, filled `KB_READ_RECEIPT`) instead of whole ledger files.
- **Semantic review**: `HEAVY` and `CRITICAL` changes need an independent read-only review (`references/semantic-review.md`) before the pre-commit review can approve.
- **Verdict file**: `audit-task` writes `verdict.json` per attempt and `audit-epic` reads it.

### Changed
- **`task_reviewer.py`** sees committed diffs, fails closed on malformed input or a missing classification, and writes a `review-attempt-<NNN>.json` sidecar next to the Markdown review.
- **Blocking rule**: one predicate (`workspace_state.is_preexisting`) decides in `audit-task`, the report renderer and `audit-epic` that only task-related P0 to P2 findings block. `PRE_EXISTING_OUT_OF_SCOPE` findings go to the backlog, and `REQUIRED_DEPENDENCY` always blocks.
- **Plans and reports are shorter**: plan templates per class (`plan-template-light.md`, `plan-template.md`) with size budgets of 3 KB, 8 KB and 15 KB (warning only). The audit report leads with findings, gate results and the domain table.
- **Shared scripts** live in `core-skills/audit-task/scripts/`. `pick-task/scripts/` holds byte-identical copies, checked by `tests/test_shared_scripts.py`.
- **Domain N/A**: marking a domain not applicable when the classifier marks it applicable needs an `OVERRIDE:` reason.
- **`sync_main.py`** prints a notice when the local-only `CURRENT.md` is missing.

### Fixed
- `resolve_task_scope.py` matched task IDs by substring; it now matches the Task column exactly.
- The attribution scan flags attribution phrases only, not every mention of an assistant name.

---

## [1.0.0] - 2026-11-15

### Added
- **Docs-First Jira Mirror Workflow (`jira-sync`)**:
  - Implemented semantic interface: `jira-sync`, `jira-sync all`, `jira-sync <TASK-ID>`, `jira-sync reconcile`, `jira-sync apply <approved-run-id>`.
  - Added capability-based Atlassian connector architecture supporting official Atlassian MCP and Antigravity TWG CLI with offline fallback.
  - Added immutable dry-run plan generation with 1-hour expiration, docs source fingerprinting, and ordered operation planning.
  - Added sequential execution engine with strict read-after-write verification, stop-on-first-error, and append-only audit logging (`smart5-docs/agent-work/jira-sync/audit.log`).
  - Added reviewed status mapping (`config/smart5-docs-jira-status-map.json`) mapping 12 docs states to Jira Kanban columns.
- **Cross-Platform Installers**:
  - Implemented `install.sh` and `install.ps1` with physical destination deduplication, timestamped collision backups, and atomic state manifest (`install-state.json`).
  - Implemented `update.sh` and `update.ps1` operating strictly from local checkout without network calls or Git alterations.
  - Implemented `verify.sh` and `verify.ps1` to validate installation integrity.
  - Implemented `uninstall.sh` and `uninstall.ps1` to cleanly remove manifest-owned skills while preserving user-created skills.
- **Find-Skill Capability**:
  - Integrated `find-skill` enforcing the 10-Point Candidate Gate for vetting external skills.

### Changed
- **Authority Model**:
  - Re-anchored `smart5-docs` as the single canonical source of truth for task state, explicit hierarchy (`E00`–`E17`), planned owner, and evidence. Direction is strictly `smart5-docs -> Jira`.
- **Skill Isolation**:
  - Isolated core development skills (`pick-task`, `audit-task`, `safe-git-pr`, `code-audit`, `code-review`, `project-orchestrator`, `project-init`, `project-skill-creator`) from Jira so offline status never interrupts coding.
- **Token-Optimized Scoped Reading**:
  - Enhanced `pick-task` to read only the governing Epic section and direct dependencies in `TASKS.md` to conserve context window.
- **Consolidated Reconciliation**:
  - Removed separate `jira-reconcile` skill; reconciliation is now fully integrated into `jira-sync reconcile`.
