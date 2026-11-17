# Audit Evidence Contract v2 (Smart5)

This document specifies the exact JSON schemas and contract requirements for all evidence artifacts produced during an audit attempt under `audit-task` v2.

Every audit attempt creates an immutable directory:
```text
smart5-docs/agent-work/audits/<TASK-ID>/attempt-<NNN>/
├── manifest.json       # Frozen audit scope manifest (Phase 1)
├── evidence.jsonl      # Command execution and verification records (Phase 2-6)
├── findings.json       # Confirmed task findings and backlog items (Phase 2-6)
└── report.md           # Validated human-readable markdown report (Phase 7)
```

---

## 1. Manifest Contract (`manifest.json`)

Frozen during Phase 1. Any alteration to source code or git commit SHAs after manifest creation renders the audit `STALE`.

```json
{
  "$schema": "https://smart5.ethostech.edu.vn/schemas/audit-manifest.schema.json",
  "schema_version": 2,
  "task_id": "TASK-E01-002",
  "spec_id": "SPEC-E01",
  "spec_sha256": "4a5b6c...",
  "plan_path": "agent-work/plans/TASK-E01-002.md",
  "plan_sha256": "1d2e3f...",
  "audit_started_at": "2026-11-17T08:00:00Z",
  "auditor": "Smart5 Senior Staff Auditor",
  "repositories": {
    "smart5-backend": {
      "path": "../smart5-backend",
      "branch": "task/e01-002-auth-models",
      "base_sha": "abc1234",
      "target_sha": "db75edd5c23c82887c7a00e8962bba4b25e29ebc",
      "dirty": false,
      "commits": ["db75edd"]
    }
  },
  "changed_files": [
    {
      "repository": "smart5-backend",
      "path": "app/modules/auth/models.py",
      "change_type": "M"
    }
  ],
  "dependency_cone": {
    "callers": [],
    "consumers": [],
    "schemas": ["app/modules/auth/schemas.py"],
    "migrations": ["alembic/versions/0002_auth_and_session.py"],
    "tests": ["tests/auth/test_models.py"],
    "contracts": []
  }
}
```

---

## 2. Command Evidence Contract (`evidence.jsonl`)

Each line in `evidence.jsonl` records one automated verification command executed in the target repository at `target_sha`.

```json
{
  "type": "command_evidence",
  "command_id": "CMD-BE-001",
  "repository": "smart5-backend",
  "commit_sha": "db75edd5c23c82887c7a00e8962bba4b25e29ebc",
  "working_directory": "/workspace/smart5-backend",
  "command": "uv run pytest tests/auth",
  "started_at": "2026-11-17T08:05:00Z",
  "finished_at": "2026-11-17T08:05:15Z",
  "exit_code": 0,
  "passed": 36,
  "failed": 0,
  "skipped": 0,
  "stdout_sha256": "8f3e2b...",
  "status": "EXECUTED",
  "redacted_tokens_count": 0
}
```

### Coverage Record in `evidence.jsonl`
```json
{
  "type": "domain_coverage",
  "domain": "Authentication & Sessions",
  "status": "COVERED",
  "applicability_reason": "Task introduces User and OTPChallenge ORM models",
  "evidence_refs": [
    "smart5-backend:app/modules/auth/models.py:25-90",
    "CMD-BE-001"
  ],
  "finding_refs": []
}
```

---

## 3. Findings Contract (`findings.json`)

Contains confirmed task-related findings and pre-existing out-of-scope backlog items.

```json
[
  {
    "id": "TASK-E01-002-F01",
    "severity": "P1",
    "domain": "Security & Privacy",
    "status": "CONFIRMED",
    "confidence": "HIGH",
    "scope_classification": "INTRODUCED_BY_TASK",
    "location": "smart5-backend:app/modules/auth/models.py:55",
    "rule_or_requirement": "NFR-SEC-004: Password and OTP hashes must never be logged",
    "summary": "Plaintext secret exposure in string representation",
    "trigger": "Calling repr() or logging the OTPChallenge object",
    "observed": "__repr__ includes raw otp_code attribute",
    "expected": "__repr__ must exclude sensitive credentials or mask them",
    "impact": "Credentials leaked into application log files",
    "evidence_refs": ["smart5-backend:app/modules/auth/models.py:55"],
    "remediation": "Remove otp_code from __repr__ or mask with '***'",
    "required_regression_test": "tests/auth/test_models.py::test_otp_repr_masks_code",
    "is_preexisting": false
  }
]
```

---

## 4. Fail-Closed Validation Rules

The evidence validator (`validate_audit_evidence.py`) strictly enforces:
1. **Zero Evidence = Zero Pass**: Empty findings with empty command evidence or missing coverage fails closed immediately.
2. **Domain Evidence Proof**: A domain with `status: COVERED` MUST contain at least one verifiable code location or executed command reference.
3. **No Unjustified N/A**: A domain with `status: N/A` MUST provide an explicit, non-empty `applicability_reason`.
4. **Zero Placeholders**: Any occurrence of `"Inspected via local commit diff"`, `"No blockers detected"`, or unexpanded bracket tokens `[path:lines]` causes validation failure.
5. **Exit Code Veracity**: Commands with nonzero exit code cannot be mapped to `status: PASS`.
