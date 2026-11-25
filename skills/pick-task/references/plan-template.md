---
task_id: [TASK-ID]
classification: [LIGHT | MEDIUM | HEAVY | CRITICAL]   # from classify_change.py; may be raised, never lowered
repos: [comma-separated repository directories]
declared_files: [repo:path or repo:glob, comma-separated; every production file the task will change]
kb_impact: [NONE | VERIFY_ONLY | UPDATE_REQUIRED]
kb_files: [repo:path, comma-separated, or empty]
new_dependencies: [none | package names]
pg_container: [not_needed | allowed]
---

# Plan: [TASK-ID] — [title]

Branch `<member>-<YYYYMMDD>-<task-id>` in each repository. Governing SPEC: [SPEC-E?? or none]. Epic [E00 to E17]. Budget: MEDIUM 8 KB, HEAVY and CRITICAL 15 KB.

## Scope
[2-4 sentences: the behaviour that changes and what is explicitly out of scope.]

## Acceptance criteria
| AC | Behaviour | Test that proves it |
|---|---|---|
| AC-1 | [observable result] | `[test file::test name]` |

## Files
| File | Change |
|---|---|
| `[repo:path]` | [what and why] |

## TDD
- [ ] Red: [failing test and the command that shows it fails]
- [ ] Green: [smallest change that passes]
- [ ] Refactor and micro-review: [what to check: layering, typing, error envelope, UI states]

## Review Focus (HEAVY and CRITICAL only)
1. [input or condition the spec does not mention but a user will hit, and the expected behaviour]

## Invariants and rollback (HEAVY and CRITICAL only)
- [invariant that must not break] | Rollback: [how to undo]

## KB Impact
`KB Impact: [NONE | VERIFY_ONLY | UPDATE_REQUIRED]`. Files: [KB ids or none]. Evidence: [what proves the KB update].

## Quality gates
[commands per repository; add the PostgreSQL run when `classify_change.py` says `requires_pg_evidence`]

## Approval
Recorded in `smart5-docs/agent-work/DECISIONS.md` as `plan_content_sha256` after "Duyệt plan [TASK-ID]". This file holds no hash of itself and stays byte-identical after approval.
