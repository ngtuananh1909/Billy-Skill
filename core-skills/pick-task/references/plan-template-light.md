---
task_id: [TASK-ID]
classification: LIGHT
repos: [comma-separated repository directories]
declared_files: [repo:path or repo:glob, comma-separated]
kb_impact: [NONE | VERIFY_ONLY | UPDATE_REQUIRED]
kb_files: [repo:path, comma-separated, or empty]
new_dependencies: none
pg_container: not_needed
---

# Plan: [TASK-ID] — [title]

For documentation-only changes (budget 3 KB). Any code, migration or governance file makes the task MEDIUM or higher: use `plan-template.md`.

## Scope
[1-2 sentences.]

## Acceptance criteria
- [observable result a reader can check]

## Files
- `[repo:path]`: [change]

## KB Impact
`KB Impact: [NONE | VERIFY_ONLY | UPDATE_REQUIRED]`

## Approval
Recorded in `smart5-docs/agent-work/DECISIONS.md` as `plan_content_sha256` after "Duyệt plan [TASK-ID]".
