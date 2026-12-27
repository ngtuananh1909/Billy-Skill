# Epic Audit Rubric — 8-Axis Developer Craftsmanship Gate

This rubric defines the criteria for the **8-Axis Developer Craftsmanship Gate** evaluated during `/audit-epic <EPIC-ID>`.
Unlike task-level micro-audits, the epic-level evaluation focuses on holistic system architecture, cross-task coherence, interface stability, and systemic code quality across all affected repositories.

---

## Severity Definitions

| Severity | Definition | Epic Verdict Impact |
| :--- | :--- | :--- |
| **P0 (Critical)** | Architectural breach, broken security boundary, data corruption risk, severe contract contradiction, or build/system failure. | Fails audit immediately (`EPIC_FAIL`). |
| **P1 (High)** | Acceptance criterion unverified, missing error handling, broken layer isolation, major type holes (`any`), or missing automated tests. | Fails audit immediately (`EPIC_FAIL`). |
| **P2 (Medium)** | Code duplication across tasks, inconsistent naming conventions, sub-optimal query patterns (N+1), minor contract inconsistencies, or missing edge-case assertions. | Fails audit (`EPIC_FAIL`). Must be resolved or documented as technical debt with approved waiver. |
| **P3 (Low / Suggestion)** | Style improvements, minor doc comment clarifications, non-blocking refactoring suggestions. | Allowed in `PASS_WITH_WARNINGS`. Does not block release. |

---

## Axis 1: Cross-Task Architectural Layering

Ensures that code across tasks adheres strictly to project layering boundaries and does not create circular dependencies or layer-skipping hacks.

### Evaluation Criteria
- **Backend (FastAPI)**: Strict unidirectional flow: `Router (API)` $\rightarrow$ `Service (Business Logic)` $\rightarrow$ `Repository / DAO (Data Access)` $\rightarrow$ `Model / ORM`.
  - Routers must not execute direct ORM queries or database transactions.
  - Repositories must not contain HTTP concepts (status codes, headers, Request objects).
  - Models must not import services or routers.
- **Frontend (React)**: Component hierarchy: `App / Routes` $\rightarrow$ `Pages` $\rightarrow$ `Features` $\rightarrow$ `Shared UI Components`.
  - Feature components must not cross-import from other internal feature modules unless exported via a public barrel/contract.
  - Business logic and server queries must reside in custom hooks / TanStack Query hooks, not inline in JSX render trees.
- **Gateway (Traefik)**:
  - Reverse proxy configurations must isolate `internal_net` (Postgres, Redis, MinIO) from public access.

### Good vs Bad Examples
- **Good**: `router` calls `auth_service.login(...)` which calls `user_repo.get_by_email(...)`.
- **Bad**: `router` executes `db.query(UserModel).filter(...).first()` directly.

---

## Axis 2: API / DTO & Gateway Contract Synchronization

Validates that contracts between backend endpoints, frontend clients, and gateway routing are 100% synchronized and backwards-compatible.

### Evaluation Criteria
- **Pydantic $\leftrightarrow$ TypeScript**:
  - Pydantic response models in backend match TypeScript interfaces in frontend.
  - Serialization naming convention: Consistent handling of `snake_case` (Python) vs `camelCase` (TypeScript/JSON).
  - Optionality and Nullability: If a field is `Optional[str]` in Python, it must be `string | null` (or `string | undefined`) in TypeScript.
- **Gateway Routing**:
  - Traefik routing rules `/api/v1/*` match backend route definitions without missing prefixes or misconfigured path strippings.
- **HTTP Methods & Status Codes**:
  - Idempotent operations use `GET`, `PUT`, `DELETE`.
  - Resource creation returns `201 Created` with `Location` header or created entity.
  - No 200 OK responses with `{ "status": "error" }` payloads.

---

## Axis 3: Naming, Clarity & Domain Consistency

Validates that domain terminology, variable naming, and function identifiers are uniform across all tasks in the epic.

### Evaluation Criteria
- Ubiquitous language: Consistent terms across backend, frontend, docs, and tests (e.g. do not mix `account_id`, `user_id`, `client_id` for the same entity).
- Expressive identifiers: Functions and methods named by intention (`verify_password_hash`, not `check1`).
- No cryptic abbreviations or orphaned temporary names (`temp_val`, `data2`).

---

## Axis 4: Error Handling & UI States

Validates consistent error handling envelopes and complete UI state coverage across the epic.

### Evaluation Criteria
- **Standard Error Envelope**:
  - Backend must return a structured error response:
    ```json
    {
      "success": false,
      "error": {
        "code": "RESOURCE_NOT_FOUND",
        "message": "Human readable description",
        "details": {}
      }
    }
    ```
- **Frontend 5-State Coverage**:
  - Every data-fetching screen or UI module must handle:
    1. **Loading**: Accessible spinner, skeleton, or disabled interaction.
    2. **Error**: User-friendly error message with retry capability.
    3. **Empty**: Meaningful empty-state message and call-to-action.
    4. **Partial**: Responsive rendering when some elements or optional fields are missing.
    5. **Success**: Complete display of active data.

---

## Axis 5: Type Safety & Validation Strictness

Validates static type correctness, zero type-coercion bypasses, and robust input validation.

### Evaluation Criteria
- **Backend (Python 3.12 / Pydantic)**:
  - Full type annotations on all function signatures and return types.
  - Pydantic models define `model_config = ConfigDict(extra="forbid")` or strict validation where appropriate.
  - No unsafe `cast(Any, ...)` or `# type: ignore` without explicit rationale.
- **Frontend (TypeScript 5.7 / ESLint 9)**:
  - `strict: true` and `noImplicitAny: true`.
  - Zero `any` types. Use `unknown` with runtime type narrowing or Zod schemas.
  - Form inputs validated with schema-driven validation (e.g. Zod / React Hook Form).

---

## Axis 6: Test Oracle Quality & Edge-Case Coverage

Validates that tests are meaningful, independent, and verify actual business invariants rather than performative execution.

### Evaluation Criteria
- **Valid Oracles**:
  - Every test must contain explicit assertions checking response status, state transitions, or database records.
  - Zero mock assertions that only verify "mock was called" without asserting outputs or effects.
- **Edge-Case & Boundary Tests**:
  - Invalid inputs, expired tokens, duplicate records, unauthorized access paths tested.
- **Database & State Independence**:
  - Tests do not depend on the execution order of previous tests.
  - Fixtures clean up their state.

---

## Axis 7: Documentation, SPEC & Knowledge Base Drift

Validates that documentation accurately reflects the integrated state of the codebase.

### Evaluation Criteria
- **SPEC Alignment**:
  - All acceptance criteria defined in `specs/SPEC-E??.md` are accounted for in code and tests.
- **Knowledge Base (`smart5-kb`)**:
  - If new architectural patterns, external dependencies, or security practices were introduced, corresponding entries in `smart5-kb` are verified or updated.
- **No Stale Documentation**:
  - Obsolete comments, outdated README instructions, or inaccurate schema docs are updated.

---

## Axis 8: Security & Privacy

Validates that the integrated epic maintains rigorous security boundaries.

### Evaluation Criteria
- **Authentication & Authorization**:
  - Protected endpoints require valid credentials; unauthorized requests return `401 Unauthorized`.
  - Role-based permissions enforced; forbidden access returns `403 Forbidden`.
- **Sensitive Data & Secrets**:
  - Zero secrets, API tokens, private keys, or credentials committed.
  - Passwords hashed using Argon2 / bcrypt; tokens signed with appropriate algorithms.
  - Sensitive fields omitted from logs and API error responses.
- **No Banned AI Attribution**:
  - Zero "Generated by AI", "Claude", "Gemini", "ChatGPT", or `Co-authored-by:` AI trailers in comments or commits. Trailing uppercase `[AI]` on commit and PR titles is **permitted and required** per `KB-CORE-010`.
