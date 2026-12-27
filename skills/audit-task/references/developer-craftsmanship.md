# Developer Craftsmanship Audit Rubric (Smart5)

This rubric defines the mandatory standards for the **Developer Craftsmanship Gate** (Phase 4 of `/audit-task`).
For any task touching source code, the auditor must explicitly evaluate the task diff against these 8 dimensions.

---

## A. Naming and Semantic Clarity

- **Semantic Alignment**: Identifiers must reflect domain concepts accurately (e.g. `StudentProfile`, `OTPChallenge`, `EvaluationRubric`).
- **Domain Vocabulary**: Align strictly with `specs/SPEC-E??.md` and `smart5-kb/GLOSSARY.md`.
- **Booleans**: Must use affirmative prefixes: `is_`, `has_`, `can_`, `should_`, `was_` (e.g. `is_active`, `has_permission`).
- **Forbidden Ambiguity**: Do not use vague names like `data`, `item`, `temp`, `obj`, `res2`, `info` when precise names are available.
- **Abbreviations**: No undefined or cryptic abbreviations (use `transaction_id`, not `txid_tmp`).
- **Action Verbs**: Function and handler names must describe exact operations (`issue_otp`, `revoke_refresh_session`, not `handle_it`).
- **Cross-Layer Consistency**: DTOs, schemas, models, and UI props must share identical terminology.
- **Side Effects**: Function names must not hide side effects (a function named `get_user` must not modify database state or send emails).

**Severity Classification:**
- Isolated minor naming blemish: **P3**
- Systemic misleading or inconsistent naming across a module: **P2**
- Naming that obscures or leads to security or business logic errors: **P1**

---

## B. Function and Method Design

- **Single Responsibility Principle**: Each function must perform one primary task with clear inputs and outputs.
- **Separation of Concerns**: Do not mix input validation, business logic, persistence, notification, and response formatting in a single routine.
- **Control Flags**: Avoid boolean flag arguments that radically alter internal behavior (split into two distinct functions instead).
- **Nesting Depth**: Cyclomatic complexity and deep nesting (`> 3` levels) must be flattened using guard clauses and early returns (inspection warning).
- **Function Size & Parameters**: Functions `> 40` lines or with `> 4` parameters (group into an object/DTO) should be reviewed for splitting (inspection warning).
- **Hidden Mutation**: Functions should avoid mutating input parameters unexpectedly; prefer returning explicit new values.
- **Transaction Boundaries**: Database operations requiring atomicity must run inside explicit transaction blocks.
- **Error Handling**: Use standard error envelopes; never swallow exceptions with bare `except:` or `catch (e) {}`.
- **Independent Testability**: Functions must be decoupled enough to be tested in isolation with opaque-box assertions.

*Rule: Line count is an inspection indicator, not an automatic failure threshold.*

---

## C. Frontend Component Boundaries

Component separation must be decided by **software engineering principles**, NOT rigid arbitrary line counts (e.g. "over 200 lines must split"):

- **Cohesion**: Does everything in this component serve one specific visual or interaction responsibility?
- **Coupling**: Can this component be rendered and tested independently without importing unrelated feature state?
- **UI vs Business Logic**: Data fetching and transformation should use custom hooks or TanStack Query queries; UI components focus on presentation.
- **Unrelated States**: Avoid accumulating numerous unrelated `useState` hooks in a single component.
- **Modal / Form Bloat**: Sub-dialogs, complex forms, and multi-step wizards should be extracted into focused subcomponents.
- **Props Drilling**: Replace deep props drilling with React Context or appropriate component composition.
- **God Components**: Giant components orchestrating whole pages must be composed of smaller, focused region components (`AppShell`, `PageHeader`, `DataTable`).

---

## D. Frontend State and Type Safety

- **Zero `any`**: Strictly no `: any` or untyped casts to bypass TypeScript checks.
- **No Unsafe Type Assertions**: Avoid `as unknown as Type` to force invalid contracts.
- **Mandatory 5 UI States**: Every asynchronous data-fetching view must handle:
  1. `Loading` (skeleton or spinner)
  2. `Empty` (friendly empty state illustration/message)
  3. `Error` (with user-friendly message and correlation ID)
  4. `Permission Denied` (403 forbidden state)
  5. `Stale Version` (concurrency/conflict state)
- **Error Correlation ID**: Network/API errors must display or retain `correlation_id` / `X-Correlation-ID`.
- **TanStack Query State**: Do not mirror server state into local `useState` unless editing a temporary draft.
- **Derived State**: Compute derived values during render or with `useMemo`; do NOT use `useEffect` to sync state.
- **Relative API Calls**: All API client calls must use relative paths (`/api/v1/...`) routed through Traefik gateway.

---

## E. Backend Architecture and Layering

- **Strict Layer Separation**:
  - `app/api/`: Transport concern only (HTTP route registration, request body validation, dependency injection, status codes). **NO direct database queries**.
  - `app/modules/<domain>/`: Use cases, services, schemas, and domain business rules.
  - `app/core/`: Configuration, database session lifecycle, security utilities, global middleware.
- **Async First**: All database operations must use SQLAlchemy 2.0 Async Session (`AsyncSession`, `await session.execute(...)`). No blocking synchronous calls.
- **Data Transfer Objects**: Pydantic schemas must be strictly typed, validating incoming payloads and serializing outgoing responses.
- **Error Envelopes**: Domain exceptions must be mapped to the standard `SPEC-E00` error envelope (`code`, `message`, `correlation_id`, `details`).
- **No Circular Imports**: Keep module dependencies acyclic and unidirectional.

---

## F. Security Craftsmanship

- **Sensitive Data Exposure**: Strictly zero logging of OTP codes, tokens, passwords, session secrets, or raw student PII.
- **SQL Injection Defense**: Always use SQLAlchemy ORM or parameterized queries; zero raw string interpolation in SQL statements.
- **MIME & File Validation**: Magic byte inspection for file uploads; do not trust client-supplied `Content-Type` headers or file extensions.
- **Server-Side Enforcement**: Permissions and roles must be enforced on the server; client UI hiding is strictly visual assistance.
- **Enumeration Protection**: Login, OTP, and registration endpoints must return generic messages to prevent user account enumeration.
- **No Hardcoded Secrets**: Zero hardcoded secrets, development tokens, or unsafe default credentials.

---

## G. Duplication, Dead Code, and Abstraction

- **Zero Dead Code**: No commented-out code blocks, unreachable branches, or unused imports/exports.
- **DRY Business Invariants**: Business calculations and validation rules must exist in a single authoritative service.
- **Avoid Premature Abstraction**: Do not create complex generic wrappers (e.g. `GenericRepository<T>`) when simple direct services suffice.
- **No Redundant Dependencies**: Every new external library requires explicit approval and clear justification.

---

## H. Documentation and Comments

- **Explain "Why", Not "What"**: Comments must explain architectural decisions, edge case rationales, or non-obvious constraints.
- **Forbidden Banned AI Attribution in Code/Comments**: Never include `"Generated by AI"`, `"Co-authored-by: Claude/Gemini"`, or AI assistant signatures in comments, headers, or commit bodies. Note: trailing uppercase `[AI]` at the end of commit and PR titles is **required** when AI generated code (`KB-CORE-010`).
- **Trackable TODOs**: Any TODO comment must reference a specific task ID (e.g. `# TODO(TASK-E01-005): Implement token rotation`).
- **No Documentation Drift**: Verify that docstrings, schemas, and code comments do not contradict `specs/SPEC-E??.md` or `smart5-kb/`.
