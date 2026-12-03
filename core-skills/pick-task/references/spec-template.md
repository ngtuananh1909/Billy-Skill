# SPEC-E[XX] — [Epic Title]

| Metadata | Details |
|---|---|
| **Spec ID** | SPEC-E[XX] |
| **Epic** | E[XX] — [Epic Title] |
| **Domain Lead** | [Billy \| DuyTan \| TanPhat] |
| **Current Assignee** | [member_id] |
| **Status** | [DRAFT \| AWAITING_APPROVAL \| APPROVED] |
| **Dependencies** | [e.g. SPEC-E00, SPEC-E01] |
| **Linked Requirements** | [e.g. BR-XXX, FR-XXX, NFR-XXX] |
| **Linked Tasks** | [e.g. TASK-E[XX]-001 … TASK-E[XX]-00N] |
| **Linked Acceptance Criteria** | [e.g. AC-XXX, AC-YYY] |

---

## 1. Problem and Scope

### Problem Statement
[Describe the functional or architectural problem being addressed]

### In Scope
1. [Scope item 1]
2. [Scope item 2]

### Out of Scope
1. [Deferred to later epic or maintenance]

### Assumptions & Risks
- **A1**: [Explicit non-blocking assumption with validation plan]
- **Risk 1**: [Identified technical risk and mitigation strategy]

---

## 2. Repositories and Technical Baseline

| Repository | Baseline Status & Key Modules |
|---|---|
| `smart5-backend` | [FastAPI routers, models, migrations affected] |
| `smart5-frontend` | [React features, pages, components affected] |
| `smart5-gateway` | [Traefik routes or compose services affected] |
| `smart5-AI` | [AI service modules, schema `ai` migrations, contract `ai-service/v1` changes affected] |
| `smart5-docs` | [Requirements, specs, task records affected] |

---

## 3. Architecture and Invariant Boundaries

- **Network Isolation**: Frontend isolated on `gateway_net`; backend on `gateway_net` + `internal_net`.
- **Port Exposure**: Only gateway port (8080) exposed to host; no database/cache ports mapped.
- **Routing**: Traefik routes `/api` directly to `backend:8000` without prefix stripping.
- **State & Idempotency**: State transitions, concurrency locks, transaction boundaries.

---

## 4. Detailed Specification

### 4.1 Data Models & Schemas
- [Database tables, Pydantic schemas, TypeScript interfaces]

### 4.2 API Contracts & Error Envelopes
- Endpoints: `METHOD /api/v1/...`
- Request / Response shapes (`SPEC-E00` §5):
  - Success: Direct JSON response model (no generic wrapper envelope)
  - Error: `{ "error": { "code": "...", "message": "...", "fields": { ... }, "correlation_id": "<26-char ULID>" } }` + `X-Correlation-ID` response header

### 4.3 UI States & Accessibility (if Frontend affected)
- States covered: Loading, Empty, Error (with `correlationId`), Permission Denied, Stale Version (`ViewState`).
- Palette: Academic Trust (`smart5-docs/DESIGN.md` v2.0.0: `#003870`, `#10BCD4`).
- A11y: WCAG 2.1 AA, keyboard Tab/Enter/Space navigation, aria-label, focus traps.

### 4.4 AI / RAG Pipeline (if AI affected)
- Prompt template, injection defense, chunk provenance citation, token budgeting.

---

## 5. Security, Privacy & KB Impact Controls

- Authentication & RBAC role checks (`Student`, `LCH Reviewer`, `HSV Admin`, `Technical Admin`).
- Evidence retention: current + 2 previous versions + appeal legal hold (`DEC-012`); chat retention: 14 days (`DEC-013`); default upload cap: 20 MB/file (`DEC-011`).
- Secret hygiene (no plaintext credentials or real PII).

```text
KB Impact: NONE | VERIFY_ONLY | UPDATE_REQUIRED
Affected KB IDs/files: <list or none>
Reason: <why>
Evidence required: <tests, approved decision, source commit, audit result>
```

---

## 6. Testing Strategy & Quality Gates

- Unit tests, integration tests, contract tests.
- Execution commands:
  - Backend: `uv run ruff check .` && `uv run pytest`
  - Frontend: `npm run lint` && `npm run typecheck` && `npm test`
  - Gateway: `docker compose config --quiet`

---

## 7. Migration & Rollback Strategy

- Forward migration steps.
- Safe rollback procedure without data loss.

---

## 8. Specification Approval Record (Mandatory Gate)

> **GATE RULE**: Code modification for this epic CANNOT begin until the human domain lead or assignee explicitly approves this specification in chat.

```yaml
approval_record:
  spec_id: SPEC-E[XX]
  approver_member_id: [billy | duytan | tanphat]
  approver_role: [Tech Lead | AI Engineer | Frontend]
  approval_timestamp: [UTC ISO-8601, e.g. 2026-11-14T12:00:00Z]
  spec_content_sha256: [SHA-256 hash of this document at approval time]
  approval_chat_message: "[Exact quote of user approval, e.g. 'Duyệt SPEC-EXX']"
  status: APPROVED
```
