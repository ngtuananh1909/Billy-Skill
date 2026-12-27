---
name: ba-forge
version: "2.0.0"
description: "End-to-end BA & Solution Architect orchestrator: ingests unstructured docs/ folders, interviews via /grill-me (product, scope, team roster, AI agents, repo topology), outputs 100% English PRD, FRD, Module/Page Specs, SPEC-E[XX], pick-task/auto-task-compatible TASKS.md, and DESIGN.md, verifies traceability, and generates Stitch UI screens via Stitch MCP after human approval."
compatibility: "Portable across Antigravity, Cursor, Claude Code, Codex, and Gemini CLI. Python 3.10+ for deterministic validation. Optional Stitch MCP for UI generation."
---

# ba-forge — Unstructured Docs to Verified Specs, Team Tasks & Stitch UI

**Portability:** Standard Agent Skills orchestrator. Resolve `<skill-root>` as the absolute directory containing this `SKILL.md`, and run `<skill-root>/scripts/validate_ba_pack.py` by absolute path. Works across Antigravity, Claude Code, Codex, Cursor, and Gemini CLI (using `invoke_subagent` when available, native `/swarm` optionally on Antigravity for multi-epic parallel authoring, or sequential execution when subagents are unavailable).

## Invocation Contract

```text
/ba-forge [docs-dir]                     # Full pipeline from raw docs/ (default: docs/)
/ba-forge --phase <ingest|grill|author|verify|stitch>
/ba-forge --no-stitch                    # Stop after verified specs, TASKS.md, and team config
```

## Step 0: Skill Version Gate (Mandatory)

Verify this skill matches `MANIFEST.json` (and `origin/main` when online):
```bash
python3 <smart5-skill-repo>/resources/scripts/check_skill_version.py --skill ba-forge --installed-skill-md <skill-root>/SKILL.md
```
On mismatch, **STOP** and ask the user in plain Vietnamese to run `./update.sh` (or `.\update.ps1` on Windows; `git pull && ./update.sh` when `origin/main` is newer). On `OFFLINE_WARNING` after Tier 1 passes, continue and mention it.
- **Communication & Questions**: Follow [`resources/references/communication-and-questions.md`](../../resources/references/communication-and-questions.md) — deliverables stay in 100% technical English; `/grill-me` chat summaries use **Đã chốt gì?** / **Sắp làm gì tiếp theo?** / **Cần bạn duyệt / Rủi ro?** and every open question uses **Vấn đề → 3 hướng A/B/C → Đề xuất**.
- **Selective BMAD Pairing**: Consult [`resources/references/bmad-pairing.md`](../../resources/references/bmad-pairing.md) — `bmad-prd`, `bmad-spec`, `bmad-architecture`, `bmad-create-epics-and-stories`, `bmad-ux` (load only the active phase's skill).

## Non-Negotiable Rules

1. **Input Immutability:** NEVER overwrite, rename, or delete the user's raw input files inside `docs/`. Write all normalized BA outputs to `docs/ba/` (or map cleanly to `smart5-docs/` only when operating in a Smart5 workspace with user approval).
2. **Bilingual Discipline:** Conduct `/grill-me` interviews, summaries, and approval gates in the **user's conversation language** (e.g., Vietnamese with English technical terms). **Once finalized, write 100% of generated deliverables (`PRD.md`, `FRD.md`, `MODULES_AND_PAGES.md`, `ARCHITECTURE_OUTLINE.md`, `SPEC-E[XX].md`, `TASKS.md`, `TRACEABILITY.md`, `DESIGN.md`, and per-task briefs) in English.**
3. **Never Guess Business Logic:** If raw docs are silent or contradictory on permissions, flows, edge cases, team roster, or UI scope, resolve them explicitly during Phase 2 (`/grill-me`) before authoring specs or tasks.
4. **Team & Project Portability:** Always capture `project_name`, repository topology, team members (`member_id`, `role`, `owned_areas`), and each member's AI agent (`Antigravity`, `Claude Code`, `Codex`, `Cursor`, `Gemini CLI`) into `.agent/team.yaml` so `pick-task`, `auto-task`, `audit-task`, and `audit-epic` work out-of-the-box for every team member. Never commit `.agent/member.local.yaml`.
5. **100% Task Ledger Compatibility:** `TASKS.md` MUST conform to the 15-column table and `TASK-E??-???` convention expected by `pick-task` (`workspace_state.py`, `task_validator.py`) and `auto-task` (`scan_tasks.py`). Every Epic starts with a `Gate: A` spec task (`TASK-E??-001`).
6. **Mandatory Gates:**
   - **Gate 1 (After Phase 2):** User confirms `/grill-me` answers (Product + Scope + Team + Pages).
   - **Gate 2 (After Phase 4):** Deterministic `validate_ba_pack.py` + independent `ba-verifier` subagent MUST return `PASS` before Stitch generation or team task handoff.
   - **Gate 3 (Before Phase 6):** User explicitly approves the **Page List + `DESIGN.md` + Stitch Project** before calling Stitch MCP tools (`create_project`, `upload_design_md`, `generate_screen_from_text`).

---

## 6-Phase Orchestrated Pipeline

### Phase 1: `ba-doc-ingestor` (Read-Only Subagent)
Load `references/role-doc-ingestor.md`. Dispatch a read-only subagent (`invoke_subagent`) to inventory and extract from `<docs-dir>` (supporting unstructured `.md`, `.txt`, `.csv`, `.json`, `.yaml`, notes, transcripts, and readable `.pdf`/diagrams):
- Stated goals, actors/personas, business rules, features, implied pages/screens, data entities, and technical hints.
- **Contradictions** across raw files (with exact `path:line` citations).
- **BA Gap Matrix** (missing auth/RBAC, error states, NFRs, acceptance criteria, team/AI setup, device type).
- Output: `docs/ba/INGEST_REPORT.md` (plus concise digest to parent).

### Phase 2: `ba-clarifier` (Main Agent — `/grill-me` Protocol)
Load `references/role-grill-protocol.md` and `references/templates-and-schemas.md`. Interview the user in **ordered frontier rounds** (numbered `❓ Q1`, `➡️ Recommended answer`, worded so `"yes"` accepts). Never re-ask facts already resolved in `INGEST_REPORT.md`. Cover:
1. **Product & Scope:** Core problem, target users, MVP vs non-goals, key success metrics, compliance/security constraints.
2. **Flows, Business Rules & Edge Cases:** State transitions, RBAC roles, validation rules, failure/error recovery, data retention/upload limits.
3. **Modules, Pages & UX Direction:** Page inventory, target `deviceType` (`DESKTOP` / `MOBILE` / `TABLET`), required UI states (`Loading`, `Empty`, `Error`, `Permission Denied`), brand palette/vibe (or confirm `stitch-design-taste` baseline).
4. **Project, Team & AI Environment:**
   - Exact `project_name` and `project_slug`.
   - Repository layout (`monorepo` vs `multi-repo` names such as `backend`, `frontend`, `ai`, `gateway`, `docs`).
   - Team size and member roster (`member_id`, `display_name`, `role`, `owned_repos`, `primary_ai_agent` among `antigravity | claude | codex | cursor | gemini`).
   - Delivery preference (where `TASKS.md` lives: `docs/ba/agent-work/` or syncing into `smart5-docs/`).

Confirm shared understanding before authoring Phase 3 documents.

### Phase 3: `ba-prd-frd` & `ba-module-spec` (Authoring Subagents)
Write all finalized deliverables **100% in English**:
1. **`ba-prd-frd` (`references/role-prd-frd.md`):**
   - `docs/ba/PRD.md`: Executive summary, problem statement, personas/roles, user journeys (`UJ-xx`), scope/non-goals, success metrics, assumptions/risks.
   - `docs/ba/FRD.md`: Numbered `BR-xxx`, `FR-xxx`, `NFR-xxx`, and testable `AC-xxx` (Given/When/Then + negative/error criteria + RBAC rules).
2. **`ba-module-spec` (`references/role-module-spec.md`):**
   - `docs/ba/ARCHITECTURE_OUTLINE.md`: System topology, data entities, API contract outlines, non-functional boundaries.
   - `docs/ba/MODULES_AND_PAGES.md`: Modules/Epics (`E01`, `E02`, ...), `PAGE-xxx` inventory (route, roles, `deviceType`, states, data displayed, user actions, linked `FR-xxx` & `AC-xxx`).
   - `docs/ba/DESIGN.md`: Stitch-ready design system following `stitch-design-taste` (atmosphere, color palette with hex + roles, typography, components, responsive rules, motion, anti-patterns) unless project brand colors already exist.
   - `docs/ba/specs/SPEC-E[XX].md`: One Epic Spec per Epic formatted to match `pick-task/references/spec-template.md` (`Status: DRAFT` awaiting Gate A approval in `pick-task`).
   - `.agent/team.yaml` (committed shared roster) + `.agent/member.local.example.yaml` (includes `project_name` template) + `docs/ba/TEAM_AI_PLAYBOOK.md` (how each member's AI agent runs `/pick-task`, `/auto-task`, `/audit-task`, `/safe-git-pr`).
   - `docs/ba/agent-work/TASKS.md` (exact 15-column ledger parseable by `pick-task` & `auto-task`) + `docs/ba/agent-work/tasks/TASK-E[XX]-[NNN].md` (self-contained developer task briefs citing exact `FR/AC`, `SPEC`, `PAGE`, repo, files, and tests) + `docs/ba/TRACEABILITY.md`.

### Phase 4: `ba-verifier` (Deterministic Validator + Independent Read-Only Subagent)
1. Run the deterministic BA pack validator:
   ```bash
   python3 <skill-root>/scripts/validate_ba_pack.py \
     --ba-dir docs/ba \
     --team-file .agent/team.yaml \
     --json
   ```
   Fix any structural, ID traceability, dependency cycle, or assignee mismatch errors before semantic verification.
2. Dispatch an independent read-only subagent (`references/role-verifier.md`) to cross-check raw `docs/` ↔ `PRD.md` ↔ `FRD.md` ↔ `MODULES_AND_PAGES.md` ↔ `SPEC-E[XX].md` ↔ `TASKS.md`:
   - Zero dropped requirements from raw `docs/`.
   - Every `FR` has testable `AC`s and mapped `TASK`s.
   - Every `PAGE` covers `Loading`, `Empty`, `Error`, `Permission Denied` states.
   - Task ordering respects dependencies (`Gate A` spec before `Gate B` code; Backend contracts before Frontend consumers).
   - Output verdict (`PASS` / `FAIL`) to `docs/ba/BA_VERIFICATION_REPORT.md`. Loop fixes until `PASS`.

### Phase 5: Stitch Approval Gate
If `--no-stitch` is set or user declines UI generation, deliver the verified BA package and **STOP**.
Otherwise present:
1. Summary table of `PAGE-xxx` screens to generate (`page_id`, `screen_name`, `deviceType`, primary role).
2. Summary of `docs/ba/DESIGN.md` (atmosphere, hex palette, fonts, layout philosophy).
3. Target Stitch project (`create_project` title or existing `projectId`) and optional secondary variants/states.
**STOP and wait for explicit user approval** before calling any Stitch MCP tool.

### Phase 6: `ba-stitch-builder` (Stitch MCP Execution)
Load `references/role-stitch-builder.md` and run after approval:
1. `create_project` (or `get_project`) to obtain `projectId`.
2. `upload_design_md` with `docs/ba/DESIGN.md` → `create_design_system_from_design_md` to obtain the shared `designSystem` ID.
3. For each approved `PAGE-xxx`: invoke `generate_screen_from_text` with `projectId`, shared `designSystem`, `deviceType`, and a structured prompt derived from `FRD.md` + `MODULES_AND_PAGES.md`. Follow Stitch MCP's timeout protocol (`get_screen` polling — never blind retry).
4. Record `docs/ba/ui/STITCH_SCREEN_MAP.md` (`page_id`, `screen_id`, `design_system_id`, `deviceType`, download paths if `download_file` is used) and backfill `Screen ID` references into relevant Frontend task briefs (`docs/ba/agent-work/tasks/TASK-*.md`).

---

## Integration with Existing Skills

- **`pick-task <TASK-ID>` / `auto-task`:** Reads `.agent/team.yaml` + `.agent/member.local.yaml` (with `project_name`) and executes directly against `TASKS.md` + `specs/SPEC-E[XX].md`.
- **`audit-task` / `audit-epic`:** Validates implementation commits against the `FR-xxx`, `AC-xxx`, and `TRACEABILITY.md` generated here.
- **`project-orchestrator`:** Can adopt `docs/ba/agent-work/` directly or sync into `smart5-docs/`.
- **`stitch-design-taste`:** Provides the anti-slop visual ruleset used by `ba-module-spec` when generating `DESIGN.md`.
