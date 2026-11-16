# Changelog

All notable changes to the Smart5 Agent Skills package are documented in this file.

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
