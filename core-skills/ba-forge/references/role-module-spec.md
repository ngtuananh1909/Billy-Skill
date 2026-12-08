# Role Playbook: `ba-module-spec` (Architecture, Pages, Epics, Tasks & Design System)

## Mission
Decompose the English `PRD.md` and `FRD.md` into developer-ready architectural outlines, page inventories, `SPEC-E[XX].md` drafts, `TASKS.md`, per-task briefs, `TRACEABILITY.md`, `.agent/team.yaml`, and a Stitch-ready `DESIGN.md`. All outputs MUST be 100% English.

## Deliverables Produced

1. **`docs/ba/ARCHITECTURE_OUTLINE.md`**:
   - Repository topology (monorepo or multi-repo matching `/grill-me` answers).
   - Core domain entities & relationships.
   - API endpoint / service contract outline (`METHOD /path`, request/response shapes, auth role, error envelope).
   - Integration boundaries & state/idempotency rules.

2. **`docs/ba/MODULES_AND_PAGES.md`**:
   - Epic/Module breakdown (`E01`, `E02`, ...).
   - **Page Inventory (`PAGE-001`, `PAGE-002`, ...):** For each screen define:
     - `page_id`, `page_name`, `route`, `epic`, `deviceType` (`DESKTOP | MOBILE | TABLET`), `allowed_roles`
     - Required UI states: `Loading`, `Empty`, `Error`, `Permission Denied` (plus `Stale` if applicable)
     - Data sections displayed, primary user actions, linked `FR-xxx` and `AC-xxx`.

3. **`docs/ba/DESIGN.md`**:
   - If the project specifies an existing brand palette/design system, encode it accurately.
   - Otherwise follow the `stitch-design-taste` structure:
     1. Visual Theme & Atmosphere
     2. Color Palette & Functional Roles (exact Hex codes, max 1 accent, no pure `#000000`, no AI purple/neon glow)
     3. Typography Rules (explicit display/body/mono fonts; no `Inter` for creative/dashboard defaults unless mandated)
     4. Component Stylings (Buttons, Cards, Inputs, Loaders, Empty States)
     5. Layout Principles & Responsive Rules
     6. Motion & Interaction
     7. Anti-Patterns (Banned)

4. **`docs/ba/specs/SPEC-E[XX].md`** (one per Epic):
   - Follow `pick-task/references/spec-template.md` sections (`Problem and Scope`, `Repositories`, `Architecture`, `Detailed Specification`, `Security & Privacy`, `Testing Strategy`, `Migration & Rollback`, `Specification Approval Record` with `status: DRAFT`).

5. **Team & Task Execution Pack** (see `references/templates-and-schemas.md` for exact schemas):
   - `.agent/team.yaml` (committed shared team & AI roster + `project_name` + repos).
   - `.agent/member.local.example.yaml` (gitignored template containing `project_name`, `member_id`, `display_name`, `role`, `ai_agent`).
   - `docs/ba/TEAM_AI_PLAYBOOK.md` (concise guide explaining how each member's AI agent initializes identity and runs `/pick-task`, `/auto-task`, `/audit-task`, `/safe-git-pr`).
   - `docs/ba/agent-work/TASKS.md` (exact 15-column ledger matching `workspace_state.py` / `scan_tasks.py`: every Epic begins with `TASK-E[XX]-001` as `Gate: A` for SPEC approval, followed by ordered `Gate: B` implementation tasks and `Gate: C` UAT/integration verification tasks; `Assignee` and `Lead` must use exact `member_id`s from `.agent/team.yaml`; `Depends on` must be a DAG).
   - `docs/ba/agent-work/tasks/TASK-E[XX]-[NNN].md` (focused brief per task listing objective, linked `FR/AC/PAGE/SPEC`, target repo/files, and required tests).
   - `docs/ba/TRACEABILITY.md` (matrix mapping `BR/FR/NFR -> AC -> PAGE -> SPEC -> TASK`).
