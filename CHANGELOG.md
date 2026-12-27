# Changelog

All notable changes to the Billy-Skill package are documented in this file.

---

## [Unreleased] - 2026-12-27

### Changed
- **Rebrand & de-hardcode to `Billy-Skill`**:
  - Renamed package metadata in `MANIFEST.json` and `plugin.json` (`Billy-Skill` / `billy-skill`, author/publisher `ngtuananh1909`, aligned `plugin.json` to `version: "2.0.0"` and all 15 core skills).
  - Renamed `config/smart5-docs-jira-status-map.json` to `config/docs-jira-status-map.json` and `config/smart5-jira.example.yaml` to `config/jira-sync.example.yaml` with neutral placeholders.
  - Updated installer/updater/uninstaller/verifier scripts (`.sh` and `.ps1`) to use `~/.local/state/billy-skill` (with legacy fallback to `~/.local/state/smart5-skills` on update/uninstall), read package version dynamically from `MANIFEST.json`, and keep `verify.ps1` synced with all 15 core skills.
  - Neutralized hardcoded project/organization/person references in `resources/`, `templates/`, `config/rules/swarm-model-routing.md`, `antigravity-global-final/`, and root documentation.

---

## [Historical Unreleased]

Workflow speedup for `pick-task` and `audit-task` (TASK-E00-013, DEC-AW-047). Quality gates are unchanged: the work moves earlier and shrinks for low-risk changes.

Governance-ledger guards (TASK-E00-015, DEC-AW-061, DEC-AW-062): a merge can no longer drop `DECISIONS.md` records unnoticed, the governance ledgers reach the review and the KB pin check, and audit evidence masks DSN passwords.

### Added
- **Repository `smart5-AI` (TASK-E00-023, DEC-AW-068, DEC-AW-070)**: ledger Repo value `AI` maps to `smart5-AI` (word match, so `Email` or `Detail` never do) and `All` now includes it. Risk rules add `CRIT-AI-RUNTIME` and `CRIT-AI-SUPPLY-CHAIN` and domain paths for the AI service; contract patterns cover the vendored `contracts/**` in the backend and the AI service; `audit_preflight.py` checks the uv environment and runs the backend-equivalent gates for it and reads `ai=<sha>` evidence; the reviewer applies the Python craftsmanship checks to it; `audit-epic` lists it in `STANDARD_REPOS`/`MANIFEST_REPOS`, runs gates `A1`–`A3` and scans its tests; `map_repo_name` maps `AI`. Tests: `tests/test_ai_repo_registration.py`.
- **Ledger merge guard (`ledger_merge_guard.py`, TASK-E00-015)**: fails when a merge drops a `### DEC-AW-*` record of `agent-work/DECISIONS.md`. Records are compared after normalization (renumbering alone is no change) as a multiset, and a record that one parent edited or removed on purpose is not required. `--commit REV` checks one merge, `--range A..B` every merge of the range without a path filter, and a dropped record that a record at `B` holds in full counts as `RESTORED`. Exit 0 pass, 1 dropped, 2 usage or git error. Copies live in `audit-task`, `pick-task` and `safe-git-pr` (parity in `tests/test_shared_scripts.py`), and smart5-docs vendors one for its `ledger-guard` CI workflow.
- **Audit preflight (`audit_preflight.py`)**: Phase 0 of `audit-task` runs as a script and stops before any attempt directory exists. It checks the task row and status, the plan and SPEC digests bound in `DECISIONS.md`, clean trees and ledger SHAs equal to `HEAD`, runtime tools, the change classification, plan scope (undeclared production code), plan size, KB validity and pins, the pre-commit review, the semantic review, gate results at the exact commit, and PostgreSQL evidence. `--run-gates` runs the repository gates.
- **Change classification (`classify_change.py`, `risk_rules.json`)**: classes `LIGHT`, `MEDIUM`, `HEAVY`, `CRITICAL` computed from the real diff, audit depth `LOW`, `MEDIUM`, `HIGH`, and applicability for the 22 audit domains.
- **PostgreSQL evidence (`pg_test_run.py`)**: runs the backend suite against PostgreSQL (`MIGRATION_DATABASE_URL`, or a throwaway container with `--start-container`) and counts skipped tests. PostgreSQL-only code needs a run with zero skips.
- **Context pack (`context_pack.py`)**: bounded reading list for `pick-task` (task row and dependencies, SPEC outline and acceptance-criteria ids, matching decisions and questions, KB files to read, filled `KB_READ_RECEIPT`) instead of whole ledger files.
- **Semantic review**: `HEAVY` and `CRITICAL` changes need an independent read-only review (`references/semantic-review.md`) before the pre-commit review can approve.
- **Verdict file**: `audit-task` writes `verdict.json` per attempt and `audit-epic` reads it.

### Changed
- **`sync_main.py`** (TASK-E00-015) checks the merges between local and remote `main` before it pulls or moves the ref. A dropped record stops with `LEDGER_RECORD_DROPPED` (a git error with `LEDGER_CHECK_FAILED`): exit 1, local `main` unchanged, no branch setup.
- **`safe_push.py`** (TASK-E00-015) checks the merges between the remote PR base and `HEAD` when the repository has `agent-work/DECISIONS.md`, dry runs included. A dropped record blocks the push (exit 2, no receipt), and the base commit must be fetched.
- **Governance ledgers are reviewed** (TASK-E00-015): `task_reviewer.py`, `audit_preflight.py` and `resolve_task_scope.py` leave out only generated records (`agent-work/{audits,reviews,plans,epic-audits,evidence}/`). The review sidecar lists `DECISIONS.md`, `TASKS.md`, `TRACEABILITY.md` and `QUESTIONS.md` as `ledger_files`, outside every fingerprint, and scans only their added lines for attribution. `PLAN_SCOPE` treats them as declared, `REVIEW_PRESENT` ignores them, and `KB_PINS` sees them: a `DECISIONS.md` pin warns under every KB Impact when the task only appended records.
- **`task_reviewer.py`** sees committed diffs, fails closed on malformed input or a missing classification, and writes a `review-attempt-<NNN>.json` sidecar next to the Markdown review.
- **Blocking rule**: one predicate (`workspace_state.is_preexisting`) decides in `audit-task`, the report renderer and `audit-epic` that only task-related P0 to P2 findings block. `PRE_EXISTING_OUT_OF_SCOPE` findings go to the backlog, and `REQUIRED_DEPENDENCY` always blocks.
- **Plans and reports are shorter**: plan templates per class (`plan-template-light.md`, `plan-template.md`) with size budgets of 3 KB, 8 KB and 15 KB (warning only). The audit report leads with findings, gate results and the domain table.
- **Shared scripts** live in `core-skills/audit-task/scripts/`. `pick-task/scripts/` holds byte-identical copies, checked by `tests/test_shared_scripts.py`.
- **Domain N/A**: marking a domain not applicable when the classifier marks it applicable needs an `OVERRIDE:` reason.
- **`sync_main.py`** prints a notice when the local-only `CURRENT.md` is missing.

### Fixed
- **`audit-epic` runner (TASK-E00-016, E03 Gate D B3: EPIC-E03-F09..F12)**: traces all epic-owned SPEC tables, addenda, and `Linked Acceptance Criteria` rows (preserving 3-part IDs, rejecting missing named SPECs with `INVALID_EPIC`, mapping via `TRACEABILITY.md` columns then Spec cell without number heuristics); fails closed (`BLOCKED`) on 0 criteria, `NOT_RUN`/`BLOCKED` gates/scans, or missing/invalid `--craftsmanship` / `--findings` inputs; renders Section 6 from `--craftsmanship` (`UNKNOWN` when absent); runs real Phase 4 gates (`B1..B4` with `pg_test_run.py`, `F1..F4`, `G1`) sequentially by default and supports `--skip-gates`; runs `H1` attribution scan across all 6 manifest repositories from the earliest epic commit date (or `--since`); verifies commit ancestry for every repository in each task manifest; freezes all 6 repositories; and keeps `--dry-run` completely write-free.
- `resolve_task_scope.py` matched task IDs by substring; it now matches the Task column exactly.
- The attribution scan flags attribution phrases only, not every mention of an assistant name.
- A docs-only change to a governance ledger exited 2 in `task_reviewer.py` ("no changed files") and skipped `REVIEW_PRESENT` (TASK-E03-011-F02), and pins on `DECISIONS.md` and `GOAL.md` were never checked (EPIC-E03-F13).
- `capture_command_evidence.py` masks URL passwords (`scheme://user:***@host`) and `*PASSWORD=` assignments in the output and in the recorded command, and `audit_runner.py` masks every string of every evidence record before it writes `evidence.jsonl` and `report.md` (EPIC-E03-F04).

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
