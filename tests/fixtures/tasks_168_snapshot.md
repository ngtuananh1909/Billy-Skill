# TASKS.md — Canonical Backlog and Task Ledger

Task IDs, dependencies, and gates imported verbatim from
`requirements/13_Smart5_Implementation_Task_Breakdown.md` and
mapped according to `governance/TEAM.yaml` and `governance/TASK_ROUTING.yaml`.

**Lifecycle States**:
`📥 BACKLOG` | `⛔ BLOCKED` | `🟢 READY` | `📝 SPEC_DRAFT` | `⏳ AWAITING_APPROVAL` | `🆗 APPROVED` | `🔄 IN_PROGRESS` | `🧪 IMPLEMENTED_AWAITING_AUDIT` | `❌ AUDIT_FAIL` | `🚀 READY_TO_PUBLISH` | `✅ DONE` | `⏸️ PAUSED`

**Table Schema**:
| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |

## E00 — Foundation and contracts

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E00-001 | Primary repo | Write SPEC-E00 (scope, flow, API, data, UI, security, audit, tests, migration, rollback) | None | SPEC-E00 | A (owner approval) | ✅ DONE | HISTORICAL:claude | claude | — | — | PASS ([attempt-004](audits/TASK-E00-001/attempt-004/report.md)) | fd7d7c8; DEC-AW-003 (Gate A approved 2026-11-13) | 2026-11-13 |
| TASK-E00-002 | Backend | API error envelope, correlation ID middleware, request context | SPEC-E00 approved | SPEC-E00 §error | B | ✅ DONE | HISTORICAL:claude | claude | — | feat/e00-error-envelope | PASS ([attempt-004](audits/TASK-E00-002/attempt-004/report.md)) | c7092a5; T-004/T-005/T-006 PASS (17/17) | 2026-11-13 |
| TASK-E00-003 | Backend | Module layout for auth, users, cycles, criteria, applications, evidence, jobs, audit | TASK-E00-002 | SPEC-E00 §modules | B | ✅ DONE | HISTORICAL:claude | claude | — | feat/e00-module-layout | PASS ([attempt-004](audits/TASK-E00-003/attempt-004/report.md)) | b4d3261; 8/8 pytest, ruff clean | 2026-11-13 |
| TASK-E00-004 | Backend | Alembic baseline + migration test harness | DB conventions | SPEC-E00 §data | B | ✅ DONE | HISTORICAL:claude | claude | — | feat/e00-module-layout | PASS ([attempt-004](audits/TASK-E00-004/attempt-004/report.md)) | 0ce4432; 9 passed, 1 skipped, Ruff clean | 2026-11-14 |
| TASK-E00-005 | Frontend | App shell, navigation, error boundary, protected route placeholders, design tokens from DESIGN.md | TASK-E00-002 | SPEC-E00 §ui | B | ✅ DONE | HISTORICAL:worker_e00_1 | worker_e00_1 | — | feat/e00-frontend-shell | PASS ([attempt-004](audits/TASK-E00-005/attempt-004/report.md)) | ba64f637; 23/23 Vitest, lint/typecheck/build clean | 2026-11-14 |
| TASK-E00-006 | Frontend | Typed API client, error parsing, correlation ID display, query key conventions | TASK-E00-002, TASK-E00-005 | SPEC-E00 §api-client | B | ✅ DONE | TanPhat | TanPhat | Billy | feat/e00-frontend-shell | PASS ([attempt-004](audits/TASK-E00-006/attempt-004/report.md)) | 31fa19e; 7 test files pass, lint/typecheck/build clean | 2026-11-17 |
| TASK-E00-007 | Gateway | Service placeholders without exposing internal ports; keep network boundaries | architecture spec | SPEC-E00 §gateway | B | ✅ DONE | Billy | Billy | TanPhat | feat/e00-gateway-placeholders | PASS ([attempt-004](audits/TASK-E00-007/attempt-004/report.md)) | 1830251; network boundary 7/7, compose config pass | 2026-11-17 |
| TASK-E00-008 | All | Test fixture policy + sample data without real PII | domain IDs | SPEC-E00 §fixtures | C (review) | ✅ DONE | Billy | Billy | DuyTan;TanPhat | feat/e00-test-fixtures | PASS ([attempt-006](audits/TASK-E00-008/attempt-006/report.md)) | backend=0c43140; frontend=68de887; docs=3e78b91; 17 passed + 1 skipped pytest, 142/142 vitest, lint/typecheck/build clean | 2026-11-17 |
## E01 — Authentication and session

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E01-001 | Primary repo | SPEC-E01 | E00 | SPEC-E01 | A | ✅ DONE | Billy | billy | DuyTan;TanPhat | task/e01-001-spec-e01 | PASS ([attempt-001](audits/TASK-E01-001/attempt-001.md)) | df82472; DEC-AW-007 (Gate A approved 2026-11-16) | 2026-11-16 |
| TASK-E01-002 | Backend | User, OTPChallenge, RefreshSession models + migrations | SPEC-E01 | SPEC-E01 | B | ✅ DONE | Billy | billy | — | task/e01-002-auth-models | PASS ([attempt-002](audits/TASK-E01-002/attempt-002/report.md)) | db75edd; 36/36 pytest, ruff clean, Alembic 0002 roundtrip pass, PR #4 & PR #5 merged | 2026-11-17 |
| TASK-E01-003 | Backend | Account import service (CSV/XLSX validation, error report) | E01-002 | SPEC-E01 | B | ✅ DONE | Billy | billy | — | task/task-e01-003-account-import | PASS_WITH_WARNINGS ([attempt-002](audits/TASK-E01-003/attempt-002/report.md); prior [attempt-001](audits/TASK-E01-003/attempt-001/report.md) AUDIT_FAIL remediated; 1xP3 F06) | backend=c4f3fbd; 82 passed, 1 skipped, ruff clean; backend PR #6 merged & docs PR #12 synced | 2026-11-18 |
| TASK-E01-004 | Backend | OTP issue/verify, rate limit, expiry, replay protection | email adapter interface | SPEC-E01 | B | ✅ DONE | Billy | billy | — | task/task-e01-004-otp-service | PASS ([attempt-001](audits/TASK-E01-004/attempt-001/report.md)) | backend=96387ac; 62 passed, ruff clean, 0 findings; backend PR #5 & docs PR #11 merged | 2026-11-18 |
| TASK-E01-005 | Backend | Access token, refresh rotation, revoke all, token version | OTP activation | SPEC-E01 | B | 🧪 IMPLEMENTED_AWAITING_AUDIT | Billy | billy | — | task/task-e01-005-jwt-refresh-revoke | DEGRADED_VERIFICATION ([review-attempt-001](reviews/TASK-E01-005/review-attempt-001.md)) | 121 passed, 1 skipped, ruff clean, architecture pass, DEC-AW-010 | 2026-11-19 |
| TASK-E01-006 | Frontend | Login/activation/OTP screens with all UI states | API contract | SPEC-E01 | B | 📥 BACKLOG | TanPhat | TanPhat | Billy | — | — | — | 2026-11-14 |
| TASK-E01-007 | Backend | Audit for activation, login failure, lock, revoke (no secrets/OTP values) | audit foundation | SPEC-E01 | B | ✅ DONE | Billy | billy | — | task/task-e01-007-auth-audit | PASS_WITH_WARNINGS ([attempt-001](audits/TASK-E01-007/attempt-001/report.md)); 0 P0-P2, 1xP3 (F01: correlation_id width follow-up) | backend=c03f39d; 73 passed, 1 skipped, ruff clean, architecture 3/3 pass | 2026-11-18 |
| TASK-E01-008 | All | UC-001 UAT with email adapter sandbox | all E01 | SPEC-E01 | C | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
## E02 — Organizations and RBAC

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E02-001 | Primary repo | SPEC-E02 | E01 | SPEC-E02 | A | ✅ DONE | Billy | billy | DuyTan;TanPhat | task/task-e02-001-spec-e02 | PASS ([attempt-002](audits/TASK-E02-001/attempt-002/report.md); prior [attempt-001](audits/TASK-E02-001/attempt-001/report.md) BLOCKED) | docs=3df6646; external digest binding verified (SPEC=55496eb, plan=3acea25 vs DEC-AW-008/009); docs PR #14 merged (29eefa3) | 2026-11-18 |
| TASK-E02-002 | Backend | Organization, RoleAssignment, capability + scope models | SPEC-E02 | SPEC-E02 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E02-003 | Backend | Authorization dependency + service policy (self/org/all/tech) | E02-002 | SPEC-E02 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E02-004 | Backend | Role assignment, lock, session revoke administration | policy layer | SPEC-E02 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E02-005 | Backend | SupportAccessGrant with reason, ticket, scope, expiry | HSV+Tech roles | SPEC-E02 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E02-006 | Frontend | User/role management UI + support grant workflow | admin APIs | SPEC-E02 | B | 📥 BACKLOG | TanPhat | TanPhat | Billy | — | — | — | 2026-11-14 |
| TASK-E02-007 | All | Automated matrix tests SEC-RBAC-01…06 | all policies | SPEC-E02 | C (security review) | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
## E03 — Review cycle management

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E03-001 | Primary repo | SPEC-E03 | E02 | SPEC-E03 | A | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
| TASK-E03-002 | Backend | ReviewCycle model, deadlines, state transition service | SPEC-E03 | SPEC-E03 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E03-003 | Backend | Whole-cycle + per-application extensions with reason | cycle states | SPEC-E03 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E03-004 | Frontend | Cycle list, create wizard, timeline, state actions, extension dialog | API contract | SPEC-E03 | B | 📥 BACKLOG | TanPhat | TanPhat | Billy | — | — | — | 2026-11-14 |
| TASK-E03-005 | Backend | Notification events for opening/closing/extension | notification interface | SPEC-E03 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E03-006 | All | UAT state actions across cycle phases | E03 complete | SPEC-E03 | C (AC-023) | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
## E04 — Criteria ingestion and dynamic forms

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E04-001 | Primary repo | SPEC-E04 (E03; E07 upload primitives may be staged) | E03 | SPEC-E04 | A | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
| TASK-E04-002 | Backend | CriteriaDocument, CriteriaVersion, groups, criteria, fields, rules, evidence requirements | SPEC-E04 | SPEC-E04 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E04-003 | Backend | Source document upload + parsing job interface | object storage adapter | SPEC-E04 | B | 📥 BACKLOG | Billy | Billy | DuyTan | — | — | — | 2026-11-14 |
| TASK-E04-004 | Backend | Criteria DSL validator (codes, k-of-n, fields, ranges, evidence) | criteria schema | SPEC-E04 | B | 📥 BACKLOG | Billy | Billy | DuyTan | — | — | — | 2026-11-14 |
| TASK-E04-005 | Backend | Draft edit audit diff + optimistic concurrency | validator | SPEC-E04 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E04-006 | Backend | Dual approval + immutable publish flow | RBAC capabilities | SPEC-E04 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E04-007 | Frontend | Upload, parse status, structured criteria editor, validation issue list | APIs | SPEC-E04 | B | 📥 BACKLOG | TanPhat | TanPhat | Billy | — | — | — | 2026-11-14 |
| TASK-E04-008 | Frontend | Side-by-side source/draft diff for approver | document preview | SPEC-E04 | B | 📥 BACKLOG | TanPhat | TanPhat | Billy | — | — | — | 2026-11-14 |
| TASK-E04-009 | Frontend | Dynamic form renderer for all approved field types + display rules | published schema contract | SPEC-E04 | B | 📥 BACKLOG | TanPhat | TanPhat | Billy | — | — | — | 2026-11-14 |
| TASK-E04-010 | All | Seed demo criteria from 2024–2025 sample, fix duplicate codes, mark non-authoritative | validator | SPEC-E04 | C (business review) | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
## E05 — Source dataset import

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E05-001 | Primary repo | SPEC-E05 | E03, E04 | SPEC-E05 | A | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
| TASK-E05-002 | Backend | Dataset types, mapping schema, source provenance | SPEC-E05 | SPEC-E05 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E05-003 | Backend | CSV/XLSX upload, column mapping, row validation, preview | upload adapter | SPEC-E05 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E05-004 | Backend | Transactional commit, versioning, row hash dedup | validated preview | SPEC-E05 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E05-005 | Frontend | Import wizard, mapping UI, error table, downloadable error report | APIs | SPEC-E05 | B | 📥 BACKLOG | TanPhat | TanPhat | Billy | — | — | — | 2026-11-14 |
| TASK-E05-006 | Backend | Tier 1 lookup interface with provenance | committed datasets | SPEC-E05 | B | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E05-007 | All | UAT import GPA, conduct, activity datasets with malformed rows | E05 complete | SPEC-E05 | C (AC-010) | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
## E06 — Student application

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E06-001 | Primary repo | SPEC-E06 | E02, E03, E04 | SPEC-E06 | A | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
| TASK-E06-002 | Backend | StudentProfile, Application, Revision, Criterion, Achievement models | SPEC-E06 | SPEC-E06 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E06-003 | Backend | Get-or-create draft bound to criteria version | cycle + criteria active | SPEC-E06 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E06-004 | Backend | Autosave with optimistic concurrency + field-level validation | dynamic schema | SPEC-E06 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E06-005 | Backend | Precheck + student-visible issues contract (no confidence leak) | rules subset | SPEC-E06 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E06-006 | Backend | Submit snapshot, withdraw, pipeline event creation | evidence ready | SPEC-E06 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E06-007 | Frontend | Student dashboard, five-criterion progress, next action | APIs | SPEC-E06 | B | 📥 BACKLOG | TanPhat | TanPhat | Billy | — | — | — | 2026-11-14 |
| TASK-E06-008 | Frontend | Dynamic achievement form, autosave, precheck, confirmation screens | renderer | SPEC-E06 | B | 📥 BACKLOG | TanPhat | TanPhat | Billy | — | — | — | 2026-11-14 |
| TASK-E06-009 | All | UAT first submission + reload/network-failure recovery | E06 complete | SPEC-E06 | C (AC-025) | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
## E07 — Evidence management

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E07-001 | Primary repo | SPEC-E07 | E00, E02, E03 | SPEC-E07 | A | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
| TASK-E07-002 | Backend | EvidenceFile, EvidenceVersion, SimilarityFlag, retention models | SPEC-E07 | SPEC-E07 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E07-003 | Backend | Secure upload session, MIME sniff, filename normalize, size/count limits | MinIO adapter | SPEC-E07 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E07-004 | Backend | Malware/macro scan interface + quarantine states | upload flow | SPEC-E07 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E07-005 | Backend | Preview + metadata generation without modifying original | accepted files | SPEC-E07 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E07-006 | Backend | Version replacement, current + 2 previous, 7-day deletion queue | retention model | SPEC-E07 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E07-007 | Backend | SHA256 exact + perceptual similarity candidate service | preview/normalized images | SPEC-E07 | B | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E07-008 | Frontend | Upload progress, validation errors, preview, replace, version history UI | APIs | SPEC-E07 | B | 📥 BACKLOG | TanPhat | TanPhat | Billy | — | — | — | 2026-11-14 |
| TASK-E07-009 | All | UAT file matrix: HEIC, macro, oversize, exact + near duplicate | E07 complete | SPEC-E07 | C (AC-026, AC-009) | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
## E08 — AI pipeline and jobs

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E08-001 | Primary repo | SPEC-E08 | E04, E05, E06, E07 | SPEC-E08 | A | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
| TASK-E08-002 | Backend | Choose queue worker library in spec, add dependency via uv (requires owner approval) | SPEC-E08 | SPEC-E08 | B | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E08-003 | Backend | AIJob, ModelRun, AIResult, CostLedger models | worker decision | SPEC-E08 | B | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E08-004 | Backend | Lease, heartbeat, retry, dead letter, cancel, idempotency | models | SPEC-E08 | B | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E08-005 | Backend | Tier 0 rules + reason codes | criteria DSL | SPEC-E08 | B | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E08-006 | Backend | Tier 1 source matching with provenance | SourceMatch service | SPEC-E08 | B | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E08-007 | Backend | OCR provider interface + local OCR adapter | redaction pipeline | SPEC-E08 | B | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E08-008 | Backend | LLM/VLM provider interfaces, paid API adapters, bounded timeouts | secret config | SPEC-E08 | B | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E08-009 | Backend | PII detection, pseudonymization, image redaction | OCR + image tools | SPEC-E08 | B | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E08-010 | Backend | Escalation policy + PASS/UNCERTAIN/CONSIDER result contract | all tiers | SPEC-E08 | B | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E08-011 | Frontend | Processing status + student-visible actions, no confidence | result APIs | SPEC-E08 | B | 📥 BACKLOG | TanPhat | TanPhat | DuyTan;Billy | — | — | — | 2026-11-14 |
| TASK-E08-012 | All | Simulate provider outage, worker crash, non-deterministic conflict | pipeline complete | SPEC-E08 | C (AC-027, AC-035) | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
## E09 — LCH review and HSV override

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E09-001 | Primary repo | SPEC-E09 | E06, E07, E08, E12 event interface | SPEC-E09 | A | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
| TASK-E09-002 | Backend | ReviewDecision, RevisionRequest, human override fields | SPEC-E09 | SPEC-E09 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E09-003 | Backend | Scoped review queue filters + pagination | RBAC | SPEC-E09 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E09-004 | Backend | Review detail aggregator (declaration, evidence, OCR, result, provenance) | AI + evidence | SPEC-E09 | B | 📥 BACKLOG | Billy | Billy | DuyTan | — | — | — | 2026-11-14 |
| TASK-E09-005 | Backend | Revision request + selective unlock | state machine | SPEC-E09 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E09-006 | Backend | Approve/reject requiring reason + human evidence | policy | SPEC-E09 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E09-007 | Backend | Capture human agreement/override of AI suggestion | decision service | SPEC-E09 | B | 📥 BACKLOG | Billy | Billy | DuyTan | — | — | — | 2026-11-14 |
| TASK-E09-008 | Backend | HSV reopen/transfer/extension/lock/override with audit | HSV permission | SPEC-E09 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E09-009 | Frontend | Reviewer split workspace, filters, evidence viewer, AI panel | APIs | SPEC-E09 | B | 📥 BACKLOG | TanPhat | TanPhat | DuyTan;Billy | — | — | — | 2026-11-14 |
| TASK-E09-010 | Frontend | HSV override dialogs with mandatory reason + impact preview | APIs | SPEC-E09 | B | 📥 BACKLOG | TanPhat | TanPhat | DuyTan;Billy | — | — | — | 2026-11-14 |
| TASK-E09-011 | All | UAT revision, reject guard, supreme override | E09 complete | SPEC-E09 | C (AC-005, AC-006, AC-028) | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
## E10 — Appeals

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E10-001 | Primary repo | SPEC-E10 | E09, E12 | SPEC-E10 | A | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
| TASK-E10-002 | Backend | Appeal, AppealEvent models + 7-day deadline | SPEC-E10 | SPEC-E10 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E10-003 | Backend | Student appeal with statement + max 3 attachments | evidence upload | SPEC-E10 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E10-004 | Backend | LCH response, escalation, HSV final decision | RBAC + states | SPEC-E10 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E10-005 | Backend | Apply/release legal hold on referenced evidence | evidence retention | SPEC-E10 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E10-006 | Frontend | Student appeal page, timeline, status | APIs | SPEC-E10 | B | 📥 BACKLOG | TanPhat | TanPhat | Billy | — | — | — | 2026-11-14 |
| TASK-E10-007 | Frontend | LCH response + HSV final resolution UI | APIs | SPEC-E10 | B | 📥 BACKLOG | TanPhat | TanPhat | Billy | — | — | — | 2026-11-14 |
| TASK-E10-008 | All | UAT appeal deadline, single appeal, exceptional reopen, final notification | E10 complete | SPEC-E10 | C (AC-008, AC-030) | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
## E11 — Chatbot and RAG

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E11-001 | Primary repo | SPEC-E11 | E04, E06, E08 provider interfaces | SPEC-E11 | A | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
| TASK-E11-002 | Backend | Conversation + message models with 14-day expiry | SPEC-E11 | SPEC-E11 | B | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E11-003 | Backend | FAQ exact matching + versioned semantic cache | published criteria | SPEC-E11 | B | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E11-004 | Backend | Criteria chunking, embeddings, retrieval, citations | provider abstraction | SPEC-E11 | B | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E11-005 | Backend | Grounded answer prompt + insufficient-source refusal | retriever | SPEC-E11 | B | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E11-006 | Backend | Authorized application status tool | RBAC | SPEC-E11 | B | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E11-007 | Backend | Delete own conversation + scheduled expiry | retention | SPEC-E11 | B | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E11-008 | Frontend | Chat UI with citations, refusal, status cards, delete action | APIs | SPEC-E11 | B | 📥 BACKLOG | TanPhat | TanPhat | DuyTan;Billy | — | — | — | 2026-11-14 |
| TASK-E11-009 | All | UAT grounded answers, missing-source refusal, cross-user privacy | E11 complete | SPEC-E11 | C (AC-011, AC-031) | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
## E12 — Notifications

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E12-001 | Primary repo | SPEC-E12 | E01, E03 | SPEC-E12 | A | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
| TASK-E12-002 | Backend | Notification, DeliveryAttempt, user preference models | SPEC-E12 | SPEC-E12 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E12-003 | Backend | Domain event → notification orchestration + templates | event contracts | SPEC-E12 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E12-004 | Backend | Email provider adapter, retry, idempotency | provider config | SPEC-E12 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E12-005 | Backend | Mandatory vs optional preference rules | notification types | SPEC-E12 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E12-006 | Frontend | Notification center, unread count, preference page | APIs | SPEC-E12 | B | 📥 BACKLOG | TanPhat | TanPhat | Billy | — | — | — | 2026-11-14 |
| TASK-E12-007 | All | UAT OTP, revision, result, extension, appeal notifications | E12 complete | SPEC-E12 | C (AC-020, AC-034) | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
## E13 — Reports and exports

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E13-001 | Primary repo | SPEC-E13 | E05, E09, E10, E12 | SPEC-E13 | A | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
| TASK-E13-002 | Backend | ExportJob + secure expiring download model | SPEC-E13 | SPEC-E13 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E13-003 | Backend | Approved students XLSX export with template + reconciliation | final decisions | SPEC-E13 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E13-004 | Backend | Faculty progress report + reason statistics | application states | SPEC-E13 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E13-005 | Backend | Individual PDF with reviewer, timestamp, verification code | approved template | SPEC-E13 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E13-006 | Backend | Evidence ZIP + manifest with hashes + criterion codes | evidence permissions | SPEC-E13 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E13-007 | Backend | Anonymized research export (tier, latency, cost, human override) | cost + decision ledger | SPEC-E13 | B | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E13-008 | Frontend | Report dashboard, filters, job progress, secure download | APIs | SPEC-E13 | B | 📥 BACKLOG | TanPhat | TanPhat | Billy | — | — | — | 2026-11-14 |
| TASK-E13-009 | All | UAT all six outputs against a fixed dataset | E13 complete | SPEC-E13 | C (AC-014…AC-019) | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
## E14 — Technical admin and observability

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E14-001 | Primary repo | SPEC-E14 | E02, E07, E08, E12, E13 | SPEC-E14 | A | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
| TASK-E14-002 | Backend | Sanitized health + dependency status APIs | SPEC-E14 | SPEC-E14 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E14-003 | Backend | Queue, dead letter, retry, job detail with PII minimization | queue runtime | SPEC-E14 | B | 📥 BACKLOG | Billy | Billy | DuyTan | — | — | — | 2026-11-14 |
| TASK-E14-004 | Backend | Storage quota, retention queue, backup freshness metrics | MinIO + backup | SPEC-E14 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E14-005 | Backend | Provider model version + cost summaries without keys | cost ledger | SPEC-E14 | B | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E14-006 | Frontend | Separate Technical Admin navigation + status dashboard | APIs | SPEC-E14 | B | 📥 BACKLOG | TanPhat | TanPhat | DuyTan;Billy | — | — | — | 2026-11-14 |
| TASK-E14-007 | Frontend | Job retry, account lock, session revoke, settings UI | admin APIs | SPEC-E14 | B | 📥 BACKLOG | TanPhat | TanPhat | DuyTan;Billy | — | — | — | 2026-11-14 |
| TASK-E14-008 | All | UAT degraded service, dead letter retry, quota warning, stale backup | E14 complete | SPEC-E14 | C (AC-032, AC-039) | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
## E15 — Security, privacy, retention, backup

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E15-001 | Primary repo | SPEC-E15 | all feature foundations | SPEC-E15 | A | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
| TASK-E15-002 | Backend | Threat model: auth, upload, object access, provider payload, audit, export URLs | SPEC-E15 | SPEC-E15 | A-ext (security review) | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
| TASK-E15-003 | Backend | Retention scheduler with dry run, report, legal hold | entity retention fields | SPEC-E15 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E15-004 | Gateway | Production TLS guidance + secure header profile | threat model | SPEC-E15 | B | 📥 BACKLOG | Billy | Billy | TanPhat;DuyTan | — | — | — | 2026-11-14 |
| TASK-E15-005 | Gateway | Backup scripts/jobs for PostgreSQL + MinIO with encryption hooks | approved backup target | SPEC-E15 | B | 📥 BACKLOG | Billy | Billy | TanPhat | — | — | — | 2026-11-14 |
| TASK-E15-006 | All | Restore drill in isolated environment, record RPO/RTO | backup available | SPEC-E15 | C | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
| TASK-E15-007 | All | Dependency, secret, log-PII, upload security scans | features complete | SPEC-E15 | C (security review) | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
## E16 — Research evaluation

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E16-001 | Primary repo | SPEC-E16 | E08, E09, E13 | SPEC-E16 | A | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
| TASK-E16-002 | Backend | Gold dataset manifest, label schema, pseudonym separation | SPEC-E16 | SPEC-E16 | B (privacy review) | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E16-003 | Backend | Three-reviewer blind labeling workflow or import path | dataset consent | SPEC-E16 | B | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E16-004 | Backend | Experiment configs: strong-all, cheap-all, cascade variants | provider adapters | SPEC-E16 | B | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E16-005 | Backend | Agreement, kappa, false rates, coverage accuracy, cost, latency | locked labels | SPEC-E16 | B | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E16-006 | Backend | Pareto dataset + configuration comparison export | metrics | SPEC-E16 | B | 📥 BACKLOG | DuyTan | DuyTan | Billy | — | — | — | 2026-11-14 |
| TASK-E16-007 | All | Dataset lock with manifest + tamper detection | evaluation ready | SPEC-E16 | C (research review) | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
## E17 — End-to-end UAT and handoff

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E17-001 | Primary repo | SPEC-E17 | E01–E16 Must tasks | SPEC-E17 | A | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
| TASK-E17-002 | All | Full quality gates in each repository, record exact outputs | SPEC-E17 | SPEC-E17 | B | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
| TASK-E17-003 | All | UAT-01…UAT-09 with representative data, sign off issues | features integrated | SPEC-E17 | C | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
| TASK-E17-004 | All | 300-concurrent load test + representative queue workload | pilot-like environment | SPEC-E17 | C | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
| TASK-E17-005 | Frontend | Responsive, keyboard, accessibility audit of core journeys | UI complete | SPEC-E17 | C | 📥 BACKLOG | TanPhat | TanPhat | Billy | — | — | — | 2026-11-14 |
| TASK-E17-006 | Backend | Migration from clean DB + rollback plan review | all migrations | SPEC-E17 | C | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-14 |
| TASK-E17-007 | All | Update README, OpenAPI, runbook, data dictionary, traceability | final behavior | SPEC-E17 | C | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
| TASK-E17-008 | All | Pilot release candidate without deploying; list secrets/approvals | all gates | SPEC-E17 | owner approval, STOP | 📥 BACKLOG | Billy | Billy | DuyTan;TanPhat | — | — | — | 2026-11-14 |
