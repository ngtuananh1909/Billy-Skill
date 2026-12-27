# Epic Audit Report: {{ epic_id }} — Attempt {{ attempt }}

- **Epic ID**: {{ epic_id }}
- **SPEC ID**: {{ spec_id }}
- **Title**: {{ title }}
- **Attempt**: {{ attempt }}
- **Snapshot Type**: `{{ snapshot_type }}`
- **Auditor**: `{{ auditor_name }} v{{ auditor_version }}` (Member: `{{ auditor_member }}`)
- **Timestamp (UTC)**: `{{ timestamp_utc }}`

---

## 1. Executive Summary & Verdict

### Final Verdict: `{{ verdict }}`
**Proposed Status**: `{{ proposed_status }}`

> **AUTHORITY GOVERNANCE NOTICE**:
> The audit verdict of `PASS` or `PASS_WITH_WARNINGS` proposes `EPIC_READY`.
> In accordance with Governance Gate D, **only the human Project Lead (`<project-lead>`)** has the authority to transition this Epic to `status: DONE` in `<docs-repo>/agent-work/TASKS.md`.

{{ verdict_rationale }}

---

## 2. Repositories Scope & Commit Snapshot

| Repository | Path | Branch | Commit SHA | Clean Tree |
| :--- | :--- | :--- | :--- | :--- |
{% for repo in repositories %}
| `{{ repo.name }}` | `{{ repo.path }}` | `{{ repo.branch }}` | `{{ repo.commit_sha }}` | {{ "✅" if repo.clean else "❌" }} |
{% endfor %}

---

## 3. Task Audit Ledger & Evidence Status

- **Total Tasks**: {{ tasks_summary.total }}
- **Tasks Completed**: {{ tasks_summary.completed }}
- **v2 Audited Tasks**: {{ tasks_summary.v2_audited }}
- **Legacy v1 Tasks**: {{ tasks_summary.legacy_v1 }}
- **Incomplete / Unaudited**: {{ tasks_summary.incomplete }}

| Task ID | Title | Assignee | Task Status | Audit Status | Target SHA | In Target History |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
{% for t in tasks %}
| `{{ t.task_id }}` | {{ t.title }} | `{{ t.assignee }}` | `{{ t.status }}` | `{{ t.audit_status }}` | `{{ t.commit_sha[:8] if t.commit_sha else "N/A" }}` | {{ "✅" if t.commit_in_target_history else "❌" }} |
{% endfor %}

---

## 4. Requirement Traceability Matrix

| AC ID | Acceptance Criteria Description | Implementing Tasks | Verified Test Cases | Status |
| :--- | :--- | :--- | :--- | :--- |
{% for item in traceability_items %}
| `{{ item.ac_id }}` | {{ item.description }} | {{ item.implementing_tasks | join(", ") }} | {{ item.test_cases | join(", ") if item.test_cases else "None" }} | `{{ item.status }}` |
{% endfor %}

---

## 5. Cross-Repository Integration & Quality Gates

| Check / Command | Working Directory | Exit Code | Duration | Status |
| :--- | :--- | :--- | :--- | :--- |
{% for cmd in integration_commands %}
| `{{ cmd.command }}` | `{{ cmd.cwd }}` | `{{ cmd.exit_code }}` | {{ cmd.duration_ms }}ms | {{ "✅ PASS" if cmd.passed else "❌ FAIL" }} |
{% endfor %}

---

## 6. 8-Axis Developer Craftsmanship Gate

| Axis | Focus | Status | Key Evidence / Observations |
| :--- | :--- | :--- | :--- |
| **1. Architectural Layering** | FastAPI Router/Service/Repo & React Page/Feature isolation | {{ craftsmanship.layering.status }} | {{ craftsmanship.layering.notes }} |
| **2. Contract Synchronization** | Pydantic DTO $\leftrightarrow$ TypeScript interfaces & Traefik routes | {{ craftsmanship.contracts.status }} | {{ craftsmanship.contracts.notes }} |
| **3. Naming & Readability** | Ubiquitous language, zero cryptic variables | {{ craftsmanship.naming.status }} | {{ craftsmanship.naming.notes }} |
| **4. Error Handling & States** | Standard error envelopes & Frontend 5 UI states | {{ craftsmanship.error_handling.status }} | {{ craftsmanship.error_handling.notes }} |
| **5. Type Safety & Validation** | Strict types, ConfigDict extra=forbid, zero `any` | {{ craftsmanship.type_safety.status }} | {{ craftsmanship.type_safety.notes }} |
| **6. Test Oracle Quality** | Real assertions, edge-case & failure path coverage | {{ craftsmanship.test_quality.status }} | {{ craftsmanship.test_quality.notes }} |
| **7. Spec & KB Sync** | SPEC AC alignment, <kb-repo> sync, no docs drift | {{ craftsmanship.docs_sync.status }} | {{ craftsmanship.docs_sync.notes }} |
| **8. Security & Privacy** | Auth guards, zero secrets, zero banned AI attribution | {{ craftsmanship.security.status }} | {{ craftsmanship.security.notes }} |

---

## 7. Structured Findings

- **P0 (Critical)**: {{ findings_counts.P0 }}
- **P1 (High)**: {{ findings_counts.P1 }}
- **P2 (Medium)**: {{ findings_counts.P2 }}
- **P3 (Low / Suggestion)**: {{ findings_counts.P3 }}

{% if findings %}
| ID | Axis / Category | Severity | Description | Location | Proposed Remediation |
| :--- | :--- | :--- | :--- | :--- | :--- |
{% for f in findings %}
| `{{ f.id }}` | `{{ f.category }}` | **{{ f.severity }}** | {{ f.description }} | `{{ f.location }}` | {{ f.remediation }} |
{% endfor %}
{% else %}
*Zero findings identified. All quality gates satisfied.*
{% endif %}

---

## 8. Next Actions & Recommendations

{{ next_actions }}
