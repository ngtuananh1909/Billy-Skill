# 22 Expanded Audit Domains Checklist for Smart5

This document details the 22 required audit domains.
During `audit-task <TASK-ID>`, evaluate every domain against the exact local commit SHA.
If a domain does not apply to the specific changes in the task, explicitly mark it as `N/A: [Reason]` rather than omitting it.

The manifest's `domain_applicability` already says which domains the diff touches. `resolve_task_scope.py --seed-evidence` writes the `N/A` record (`AUTO: <reason> [<rule id>]`) for every domain it does not touch. A domain the diff does touch needs a real `COVERED` record; marking it `N/A` requires `OVERRIDE: <reason>`. Rules live in `scripts/risk_rules.json` (`domains`).

---

### 1. Requirements, Traceability & KB Drift
- **Minimum Checks**: Task alignment with approved requirements in `smart5-docs/requirements/`, governing `SPEC-<EPIC>.md`, approved task plan in `smart5-docs/agent-work/plans/<TASK-ID>.md`, and `KB Impact` declaration against `smart5-kb/`.
- **Invariants**: All acceptance criteria addressed. Declared `KB Impact: UPDATE_REQUIRED` updates verified (`validate_kb.py`). Zero unauthorized feature creep or KB drift.
- **Severity**: Missing acceptance criteria coverage or unresolved `UPDATE_REQUIRED` KB drift = `P1`. Unapproved scope expansion = `P2`.

### 2. Business Correctness
- **Minimum Checks**: State machine transitions, cycle deadlines, reason codes for extensions/overrides, idempotency on retries, replay defense, race conditions, distributed transaction boundaries.
- **Invariants**: Review cycle state transitions (`DRAFT` -> `OPEN` -> `IN_REVIEW` -> `COMPLETED`) must obey strict guards.
- **Severity**: Invalid state bypass = `P0`. Missing idempotency on financial/evaluation state = `P1`.

### 3. Authentication & Sessions
- **Minimum Checks**: OTP generation, rate limiting, expiry (max 5 minutes), replay defense, secure cookie storage (`HttpOnly`, `SameSite=Lax`, `Secure`), refresh token rotation, revocation list on logout.
- **Invariants**: Plaintext OTP or tokens NEVER logged or returned in responses.
- **Severity**: Token forgery / missing auth on protected route = `P0`. Weak OTP entropy or missing rate limit = `P1`.

### 4. Authorization & RBAC
- **Minimum Checks**: Capability-based role enforcement across the 4 roles (`Học sinh`, `Cán bộ Đoàn - Hội`, `Hội đồng xét chọn`, `Quản trị hệ thống`). Protection against IDOR (Insecure Direct Object Reference). Cross-organization isolation.
- **Invariants**: Support access grants must require explicit reason, scope, and TTL.
- **Severity**: IDOR or horizontal privilege escalation = `P0`. Missing capability check = `P1`.

### 5. Input & Output Safety
- **Minimum Checks**: Pydantic schema validation on all FastAPI request bodies/params. Output escaping in React. SQL injection prevention (parameterized SQLAlchemy). Command injection, path traversal, SSRF, CSRF defense.
- **Invariants**: Generic safe error messages returned to clients; internal stack traces never leaked.
- **Severity**: SQLi, RCE, or SSRF = `P0`. Reflected XSS = `P1`. Verbose debug leakage = `P2`.

### 6. Evidence & File Handling (MinIO)
- **Minimum Checks**: Magic byte MIME sniffing (do not trust `Content-Type` header). File size limits: 20 MB/file default, 3 files/achievement, 200 MB/application (`DEC-011`, admin-adjustable up to 100 MB with audit). Filename sanitization. Presigned upload/download URLs with strict TTL.
- **Invariants**: Uploaded evidence stored strictly in MinIO; files never written directly to host filesystem outside temporary scratch dirs.
- **Severity**: Unrestricted file upload / RCE = `P0`. Missing MIME verification = `P1`. Long-lived presigned URL = `P2`.

### 7. Data & Privacy (PII)
- **Minimum Checks**: Classification of student personal information (Họ tên, MSSV, CCCD, Email, Phone, Bảng điểm). Minimization and masking in logs. Evidence retains current + 2 previous versions + appeal legal hold (`DEC-012`); chat history retains 14 days (`DEC-013`).
- **Invariants**: Test fixtures must use synthetic sample data without real student PII.
- **Severity**: Plaintext student PII leaked in logs or public responses = `P0`. Missing retention expiry = `P2`.

### 8. AI & Model Security
- **Minimum Checks**: Prompt injection defense (direct and indirect in student evidence PDFs/transcripts). System prompt leakage prevention. Model version pinning. Untrusted tool call isolation.
- **Invariants**: Student document text must be treated as untrusted user input within LLM prompt boundaries.
- **Severity**: Jailbreak / prompt injection bypassing scoring rubric = `P0`. Model prompt leakage = `P2`.

### 9. AI Quality & Governance
- **Minimum Checks**: Five-Good Student (Sinh viên 5 tốt) evaluation rubrics strictly grounded in criteria schemas. Confidence boundaries. Human reviewer override workflow. Reproducibility of scoring outputs. Token limits.
- **Invariants**: AI evaluation is assistive; every automated deduction must cite specific document evidence.
- **Severity**: Hallucinated score deduction without source chunk = `P1`. Unbounded token usage / missing timeout = `P2`.

### 10. RAG & Chatbot Provenance
- **Minimum Checks**: Retrieval source authorization (students only retrieve their own applications; admins retrieve org scope). Chunk provenance citations. Cache invalidation on criteria updates. Conversation history TTL.
- **Invariants**: Missing retrieval source must result in polite refusal, never fabricated answers.
- **Severity**: Cross-user retrieval leakage = `P0`. Missing citation grounding = `P1`.

### 11. API & Contract Compatibility
- **Minimum Checks**: Success responses return direct JSON models; error responses strictly match `SPEC-E00` §5 `{ error: { code, message, fields?, correlation_id } }`. HTTP status code correctness. Correlation ID propagation (`X-Correlation-ID` ULID). OpenAPI schema drift.
- **Invariants**: Traefik `/api` prefix preserved; frontend uses relative URLs.
- **Severity**: Breaking API contract drift without versioning = `P1`. Missing error envelope = `P2`.

### 12. Database & Migrations (Alembic)
- **Minimum Checks**: Alembic migration scripts exist for all schema changes. Forward and downgrade functions tested. Constraints, foreign keys, unique indexes, and optimistic locking (`version_id`).
- **Invariants**: Migrations must be reversible and transactional where supported by PostgreSQL.
- **Severity**: Data loss migration / irreversible DDL = `P0`. Missing index on foreign key = `P2`.

### 13. Frontend Correctness & UI States
- **Minimum Checks**: Complete coverage of all 5 UI states: Initial, Loading (skeleton/spinner), Success, Error (with correlation ID and retry), and Empty. React Query key conventions. Zero `any` types in TypeScript.
- **Invariants**: Stale cache invalidation on mutations.
- **Severity**: Silent unhandled crash on API error = `P1`. Missing loading/empty state = `P2`. Loose `any` type = `P3`.

### 14. Accessibility (WCAG 2.1 AA) & UX
- **Minimum Checks**: Semantic HTML (`<main>`, `<nav>`, `<button>`, `<section>`). Tab key focus order. Visible focus rings. Screen reader `aria-label` / `aria-expanded`. Academic Trust palette (`smart5-docs/DESIGN.md` v2.0.0: `#003870`, `#10BCD4`). No decorative emojis on action buttons.
- **Invariants**: Actionable Vietnamese error copy.
- **Severity**: Interactive element unreachable via keyboard = `P1`. Low contrast / missing label = `P2`. Decorative emoji clutter = `P3`.

### 15. Performance & Resilience
- **Minimum Checks**: N+1 query elimination (joinedload / selectinload in SQLAlchemy). Database connection pool sizing. Pagination on all list endpoints (max 100 per page). Memory leak prevention during file processing.
- **Invariants**: Synchronous APIs target p95 < 2s for 300 concurrent student users (`NFR-PERF-001`).
- **Severity**: Memory leak / unbounded list fetch leading to OOM = `P0`. N+1 query on core journey = `P2`.

### 16. Observability & Audit Log
- **Minimum Checks**: Structured JSON logging. Correlation ID attached to all logs and database operations. Immutable audit event table recording actor, action, resource, timestamp, and diff (excluding secrets).
- **Invariants**: Audit records must be append-only and tamper-evident.
- **Severity**: Sensitive admin action unrecorded in audit log = `P1`. Secrets printed to logs = `P0`.

### 17. Infrastructure & Container Isolation
- **Minimum Checks**: Strict Docker network boundaries (`gateway_net` vs `internal_net`). Frontend container NEVER connected to `internal_net`. Internal ports (8000, 5432, 6379, 9000/9001) NOT published on host. Traefik rate limiting.
- **Invariants**: Gateway compose syntax passes `docker compose config --quiet`.
- **Severity**: Internal database/MinIO port published on host = `P0`. Container network isolation breach = `P0`.

### 18. CI & Supply Chain
- **Minimum Checks**: GitHub Actions workflow token permissions (`permissions: read-all` / least privilege). Third-party actions pinned to full SHA. No untrusted PR code execution with write secrets.
- **Invariants**: Lockfiles (`uv.lock`, `package-lock.json`) committed and verified.
- **Severity**: Plaintext secret exposure in CI = `P0`. Unpinned third-party action with secret access = `P1`.

### 19. Dependencies & Licenses
- **Minimum Checks**: Inventory of direct and transitive dependencies. Verification against known CVEs. License compatibility (MIT, Apache 2.0, BSD permitted; viral GPL/AGPL restricted in proprietary modules).
- **Invariants**: Any new dependency must be explicitly approved by Billy (Tech Lead).
- **Severity**: Critical unpatched CVE = `P0`. Incompatible copyleft license = `P1`. Unapproved dependency = `P2`.

### 20. Testing Quality
- **Minimum Checks**: Co-located unit and integration tests. Negative tests for boundary and error conditions. Isolation (tests do not depend on external live internet). Deterministic test runs.
- **Invariants**: Backend quality gate (`uv run pytest`) and frontend gate (`npm test`) must pass 100%.
- **Severity**: Test suite failure = `P0`. Missing negative security test = `P2`. Flaky test = `P3`.

### 21. Maintainability & Code Hygiene
- **Minimum Checks**: Clean code separation per module boundaries. No dead code or orphaned routes. Ruff lint and format clean. ESLint and TypeScript clean.
- **Invariants**: Meaningful variable names and clear architectural layering.
- **Severity**: Lint/formatting violation failing quality gate = `P1`. High cognitive complexity = `P3`.

### 22. Backup & Recovery
- **Minimum Checks**: Database dump/restore compatibility. Object storage bucket lifecycle hooks. Disaster recovery instructions and rollback plans documented.
- **Invariants**: Rollback of migration and application state must be proven executable without data corruption.
- **Severity**: Untested schema change with no rollback path = `P1`. Missing backup instructions = `P2`.
