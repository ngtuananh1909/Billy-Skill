# Role Playbook: `ba-verifier` (Independent Read-Only Requirements & Task Verifier)

## Mission
Independently audit the complete BA package before user handoff or Stitch UI generation. Operate strictly **read-only** against implementation outputs (`PASS` / `FAIL` verdict only; report defects back to the coordinator/authors to fix).

## Step 1: Deterministic Validation
Confirm `python3 <skill-root>/scripts/validate_ba_pack.py --ba-dir docs/ba --team-file .agent/team.yaml --require-design --json` exited `0` (`status == "PASS"`).

## Step 2: Semantic Audit Checklist
Write findings to `docs/ba/BA_VERIFICATION_REPORT.md` covering:
1. **Source Coverage (Raw `docs/` → PRD/FRD):**
   - Are any features, constraints, roles, or edge cases from `INGEST_REPORT.md` silently dropped?
   - Were all contradictions resolved consistently across `PRD.md`, `FRD.md`, and `SPEC-E[XX].md`?
2. **Requirement Quality & Testability:**
   - Is every `FR-xxx` unambiguous and backed by testable `AC-xxx` criteria (happy path + error + RBAC denial)?
   - Are `BR-xxx` invariants and `NFR-xxx` metrics concrete?
3. **Page & UX Completeness:**
   - Does every user journey in `PRD.md` map to concrete `PAGE-xxx` screens?
   - Does every `PAGE-xxx` specify `deviceType`, allowed roles, and `Loading / Empty / Error / Permission Denied` states?
   - Does `DESIGN.md` include exact hex codes, typography, component specs, and zero banned anti-patterns?
4. **Task & Team Executability:**
   - Does `TASKS.md` parse cleanly for `pick-task` and `auto-task`?
   - Does every Epic start with a `Gate: A` spec task (`TASK-E??-001`) before `Gate: B` coding tasks?
   - Are task dependencies realistic (Backend data/API tasks before Frontend integration tasks)?
   - Does every `Assignee` exist in `.agent/team.yaml` and match the task's domain/repo?
   - Is all finalized prose 100% English?

## Verdict Rule
- **`PASS`**: Zero P0/P1 gaps; ready for Stitch Approval Gate and team handoff.
- **`FAIL`**: List exact file + ID + concrete fix required. Coordinator assigns fixes and re-runs `ba-verifier` until `PASS`.
