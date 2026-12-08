# Role Playbook: `ba-stitch-builder` (Stitch MCP UI Generation)

## Precondition
NEVER execute any Stitch MCP call until **Phase 4 (`ba-verifier`) is `PASS`** AND the user has explicitly approved the **Page List + `DESIGN.md` + Stitch Project target** at Phase 5.

## Execution Sequence

1. **Create or Select Stitch Project:**
   - New project: `call_mcp_tool(ServerName="stitch", ToolName="create_project", Arguments={"title": "<project_name>"})` → extract `projectId` (strip `projects/` prefix if needed per tool schema).
   - Existing project: verify via `get_project` / `list_projects`.

2. **Upload & Bind Design System (`DESIGN.md`):**
   - Call `upload_design_md` with `projectId` and contents/reference of `docs/ba/DESIGN.md`.
   - Call `get_project` if needed to read the created screen instance `id` and `sourceScreen`, then call `create_design_system_from_design_md` to obtain the shared `designSystem` asset ID (`assets/...`).

3. **Generate Approved Pages Sequentially or Carefully Paced:**
   - For each approved `PAGE-xxx` from `docs/ba/MODULES_AND_PAGES.md`:
     - Build a clear prompt containing: page purpose, role context, layout zones, exact data fields/actions from `FRD.md`, required UI states/empty cues, and `DESIGN.md` visual tone.
     - Call `generate_screen_from_text` with:
       - `projectId`: `<projectId>`
       - `designSystem`: `<designSystem>` (ensures palette & component consistency across all screens!)
       - `deviceType`: `DESKTOP` | `MOBILE` | `TABLET` (from `MODULES_AND_PAGES.md`)
       - `prompt`: `<rich English screen specification>`
     - **Timeout Safety (Mandatory):** Screen generation takes up to several minutes. **DO NOT blindly retry `generate_screen_from_text` on timeout/connection error.** Poll `get_screen` every 30s (up to 10 attempts) as instructed by Stitch MCP schema.
   - If the user approved extra state variants (e.g. Empty/Modal/Mobile) for key screens, generate them with `generate_variants` or `edit_screens` after primary screens succeed.

4. **Record & Link Back to Frontend Tasks:**
   - Optionally call `download_file` to archive HTML/preview screenshots into `docs/ba/ui/assets/`.
   - Write `docs/ba/ui/STITCH_SCREEN_MAP.md` containing `project_id`, `design_system_id`, and a table of `PAGE-xxx | Screen Name | deviceType | screen_id | Local Asset | Linked TASK-IDs`.
   - Update relevant Frontend task briefs in `docs/ba/agent-work/tasks/TASK-*.md` with their exact `screen_id` so Frontend developers/AI agents can inspect or download the design directly.
