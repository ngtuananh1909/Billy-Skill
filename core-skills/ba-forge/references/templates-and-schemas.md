# Templates & Schemas for `ba-forge`

## 1. `.agent/team.yaml` (Committed Shared Team Roster)

```yaml
project_name: "<Project Name>"
project_slug: "<project-slug>"
docs_root: "docs/ba" # e.g. "docs/ba" or "<project>-docs"
kb_root: ""          # optional knowledge base folder/repo, leave "" if none
topology: "multi-repo" # or "monorepo"
repositories:
  - name: "backend"
    path: "backend"    # use "." for monorepo
    role: "backend"    # backend | frontend | ai | gateway | docs | kb | mobile | app | fullstack
    gates: ["uv run pytest"]
  - name: "frontend"
    path: "frontend"
    role: "frontend"
    gates: ["npm run lint", "npm run typecheck", "npm test"]
  - name: "docs"
    path: "docs"
    role: "docs"
    gates: []

members:
  - member_id: "<owner>"
    display_name: "<Owner Name>"
    role: "Backend"
    project_role: "Tech Lead"
    ai_agents: ["antigravity", "codex"]
    owned_repos: ["backend", "docs"]
    primary_responsibilities: "Architecture, backend APIs, Gate A SPEC approvals"
```

## 2. `.agent/member.local.yaml` (Local Uncommitted Identity — Never Commit)

```yaml
project_name: "<Project Name>"
project_slug: "<project-slug>"
member_id: "<member_id>"
display_name: "<Display Name>"
role: "<Backend | Frontend | AI Engineer | Mobile | QA | DevOps>"
ai_agent: "<antigravity | claude | codex | cursor | gemini>"
```

## 3. `docs/ba/agent-work/TASKS.md` (15-Column Ledger Compatible with `pick-task` & `auto-task`)

Every Epic MUST begin with `TASK-E[XX]-001` (`Gate: A`, Spec drafting & approval), followed by `Gate: B` implementation tasks and optional `Gate: C` verification tasks:

```markdown
# TASKS.md — <Project Name>

## Epic E01 — <Epic Title>

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit status | Test evidence | Updated | Details |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E01-001 | docs | Draft and approve SPEC-E01 | — | SPEC-E01 | A | 📥 BACKLOG | <owner> | <lead> | — | — | — | — | YYYY-MM-DD | [brief](tasks/TASK-E01-001.md) |
| TASK-E01-002 | backend | Implement auth endpoints | TASK-E01-001 | SPEC-E01 | B | 📥 BACKLOG | <owner> | <lead> | — | — | — | — | YYYY-MM-DD | [brief](tasks/TASK-E01-002.md) |
```

## 4. `docs/ba/agent-work/tasks/TASK-E[XX]-[NNN].md` (Per-Task Developer Brief)

```markdown
# TASK-E01-002 — Implement Auth Endpoints

- **Epic:** E01
- **Spec:** `docs/ba/specs/SPEC-E01.md`
- **Repository:** `backend`
- **Assignee:** `<owner>` | **Lead:** `<lead>`
- **Depends On:** `TASK-E01-001`
- **Linked Requirements:** `BR-001`, `FR-001`, `FR-002`, `NFR-001`
- **Linked Acceptance Criteria:** `AC-001`, `AC-002`, `AC-003`
- **Linked Stitch Screens:** `N/A` (or `PAGE-001` / `screen_id`)

## Objective
<Concise English implementation objective>

## Scope & Files Expected
- <module/router/component paths>

## Acceptance & Test Requirements
- <exact unit/integration/E2E assertions tied to AC-xxx>
```

## 5. `docs/ba/TRACEABILITY.md`

```markdown
# Traceability Matrix — <Project Name>

| Req ID | Type | Summary | Acceptance Criteria | Pages | Epic Spec | Tasks |
|---|---|---|---|---|---|---|
| FR-001 | FR | User login with email/password | AC-001, AC-002 | PAGE-001 | SPEC-E01 | TASK-E01-002, TASK-E01-003 |
```
