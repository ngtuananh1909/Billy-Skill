# Cross-Repository Integration Checklist

This checklist specifies the automated and structural cross-repository checks required for an Epic to achieve `PASS` or `PASS_WITH_WARNINGS` during `/audit-epic <EPIC-ID>`.

---

## 1. Network & Reverse Proxy Routing (Traefik / Gateway)

| Check | Target | Verification Method | Pass Criteria |
| :--- | :--- | :--- | :--- |
| **G1: Traefik Compose Syntax** | `smart5-gateway/compose.yaml` (fallback `docker-compose.yml`) | `docker compose config --quiet` (cwd: `smart5-gateway/`) | Exit code 0, valid Compose v2 configuration. |
| **G2: Network Boundary Isolation** | `smart5-gateway/compose.yaml` | Inspect networks assigned to `frontend` vs `backend` vs `postgres`/`redis`/`minio` | `frontend` is only on `gateway_net`. `internal_net` is restricted to `backend` and databases. Host does not bind internal ports (5432, 6379, 8000, 9000). |
| **G3: Route Prefix Alignment** | Traefik routers & Backend paths | Inspect router path prefixes `/api/v1/...` vs FastAPI router prefixes | Traefik passes `/api` to backend without stripping prefix; backend mounts `/api/v1`. |

---

## 2. Database & Data Model Reversibility (Alembic / SQLAlchemy)

| Check | Target | Verification Method | Pass Criteria |
| :--- | :--- | :--- | :--- |
| **D1: Migration Head Consistency** | `smart5-backend/alembic/versions` | `git log` or inspect revision tree | Single linear head; no branch splits or duplicate down-revisions. |
| **D2: Reversible Migrations** | `smart5-backend/alembic/versions/*.py` | Inspect `upgrade()` and `downgrade()` functions | Every `upgrade()` has an inverse `downgrade()`. No un-revertible `pass` downgrades. |
| **D3: Foreign Key & Index Hygiene** | SQLAlchemy ORM Models | Inspect foreign key relationships and index declarations | Foreign keys have appropriate `ondelete` actions (`CASCADE`, `RESTRICT`). Frequently queried search keys are indexed. |

---

## 3. Cross-Repository Schema / DTO Alignment

| Check | Target | Verification Method | Pass Criteria |
| :--- | :--- | :--- | :--- |
| **C1: DTO Naming & Structure** | Backend Schemas vs Frontend Types | Compare Pydantic models in `smart5-backend/app/schemas/` to TypeScript types in `smart5-frontend/src/` | Required fields match; optional fields typed identically. |
| **C2: Enum Synchronization** | Enums across repos | Compare Python `Enum` values to TypeScript `enum` or union types | Enum keys and values match exactly without missing variants. |
| **C3: Error Envelope Schema** | Backend responses | Verify exception handlers return standardized `{ "success": false, "error": { ... } }` | All API error paths conform to standard envelope. |

---

## 4. Frontend Production Build & Quality Gates

| Check | Target | Verification Method | Pass Criteria |
| :--- | :--- | :--- | :--- |
| **F1: TypeScript Typecheck** | `smart5-frontend/` | `npm run typecheck` (or `npx tsc --noEmit`) | Exit code 0, 0 type errors. |
| **F2: ESLint Linting** | `smart5-frontend/` | `npm run lint` | Exit code 0, 0 errors, 0 unapproved warnings. |
| **F3: Unit & Component Tests** | `smart5-frontend/` | `npm test -- --run` | Exit code 0, 100% tests passing. |
| **F4: Production Bundle Build** | `smart5-frontend/` | `npm run build` | Exit code 0, successful Vite production build. |

---

## 5. Backend Production Build & Quality Gates

| Check | Target | Verification Method | Pass Criteria |
| :--- | :--- | :--- | :--- |
| **B1: Ruff Lint Check** | `smart5-backend/` | `uv run --frozen ruff check .` | Exit code 0, 0 lint errors. |
| **B2: Ruff Format Check** | `smart5-backend/` | `uv run --frozen ruff format --check .` | Exit code 0, code formatted according to project rules. |
| **B3: Integration Test Suite** | `smart5-backend/` | `uv run --frozen pytest -q -p no:cacheprovider` | Exit code 0, all unit and integration tests passing. |
| **B4: PostgreSQL Integration Suite** | `smart5-backend/` | `python3 <skills-root>/audit-task/scripts/pg_test_run.py --backend <abs> --start-container` | Exit code 0 (`PG EVIDENCE: OK`); exit 3 yields `BLOCKED`; other non-zero yields `FAIL`. |

---

## 5b. AI Service Quality Gates (`smart5-AI`)

| Check | Target | Verification Method | Pass Criteria |
| :--- | :--- | :--- | :--- |
| **A1: Ruff Lint Check** | `smart5-AI/` | `uv run --frozen ruff check .` | Exit code 0, 0 lint errors. |
| **A2: Ruff Format Check** | `smart5-AI/` | `uv run --frozen ruff format --check .` | Exit code 0. |
| **A3: Test Suite** | `smart5-AI/` | `uv run --frozen pytest -q -p no:cacheprovider` | Exit code 0. A missing `smart5-AI/` directory is `NOT_RUN` when a task names it, otherwise skipped. |

---

## 6. Project & Git Hygiene

| Check | Target | Verification Method | Pass Criteria |
| :--- | :--- | :--- | :--- |
| **H1: No AI Attribution** | All 7 manifest repositories | `git log HEAD --since=<first-epic-commit-date>` across `smart5-backend`, `smart5-frontend`, `smart5-gateway`, `smart5-AI`, `smart5-docs`, `smart5-kb`, `Smart5-Skill` (overridable via `--since`) | Zero occurrences of banned AI signatures in epic-range commits (historical pre-policy exemptions excluded). |
| **H2: Clean Working Trees** | All affected repositories | `git status -s` | Clean working tree; no uncommitted or untracked changes. |
| **H3: Single Source of Truth** | `smart5-docs/` | Inspect `agent-work/TASKS.md` vs `CURRENT.md` | Consistent task states; Jira is downstream mirror only. |
