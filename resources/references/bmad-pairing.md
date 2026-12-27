# Selective BMAD Pairing Reference

Smart5-Skill keeps its own strict approval gates, task ledger rules, and evidence contracts. To avoid bloating context, **never load all `bmad-skills/` at once**. Pair only the specific BMAD skill that matches the current workflow step and risk tier.

All referenced BMAD skills live under `Smart5-Skill/bmad-skills/<skill-name>/SKILL.md` (relative to the repo root, or alongside the installed skills directory when synced).

---

## 1. Pairing Matrix

| Core Smart5 Skill | Paired BMAD Skill(s) | When to Invoke | Risk / Scope Tier |
|---|---|---|---|
| `ba-forge` | `bmad-prd`, `bmad-spec`, `bmad-architecture`, `bmad-create-epics-and-stories`, `bmad-ux` | Drafting PRD (`bmad-prd`), distilling specs (`bmad-spec`), system architecture spine (`bmad-architecture`), breaking epics/stories (`bmad-create-epics-and-stories`), and UX/experience design (`bmad-ux`). | All BA / new-product runs (pick only the phase's skill). |
| `pick-task` | `bmad-spec` | Gate A: drafting or amending `SPEC-<EPIC>.md` before human sign-off. | Any Gate A / SPEC change |
| `pick-task` | `bmad-architecture` + `bmad-testarch-atdd` | Designing cross-module boundaries, contracts, or red-phase acceptance test scaffolds before coding. | `HEAVY` / `CRITICAL` only |
| `pick-task` | `bmad-build` + `bmad-walkthrough` | Structured TDD execution (`bmad-build`) and plain-language developer walkthrough before hand-off (`bmad-walkthrough`). | `MEDIUM`+ (or when dev asks for a walkthrough) |
| `audit-task` | `bmad-code-review`, `bmad-review`, `bmad-testarch-nfr` | Supplemental multi-lens code/diff review (`bmad-code-review`, `bmad-review`) and NFR evidence audit (`bmad-testarch-nfr`). | `MEDIUM`+ (`LIGHT` skips extra BMAD review lenses) |
| `audit-epic` | `bmad-retrospective`, `bmad-testarch-trace` | Epic retrospective synthesis (`bmad-retrospective`) and AC/test traceability matrix verification (`bmad-testarch-trace`). | Every Epic Gate D run |
| `create-task` | `bmad-correct-course`, `bmad-sprint-planning` | Assessing sprint/roadmap impact of urgent bugs or scope changes (`bmad-correct-course`) and checking sprint readiness/tracking (`bmad-sprint-planning`). | When an ad-hoc item changes sprint scope or dependencies |
| `review-pr` | `bmad-review`, `bmad-code-review`, `bmad-testarch-nfr`, `bmad-walkthrough` | `docs`: `bmad-review` (`lens-structure`, `lens-prose`, `lens-edge-case-hunter`); `code` `LIGHT`/`MEDIUM`: `bmad-review` (`lens-edge-case-hunter`, `lens-verification-gap`); `code` `HEAVY`/`CRITICAL`: `bmad-code-review` + `bmad-review` (`lens-adversarial`, `lens-edge-case-hunter`, `lens-verification-gap`) + `bmad-testarch-nfr`; `mixed`: union of `docs` + matching `code` tier; always closes with a `bmad-walkthrough`-style plain-Vietnamese 3-part summary. | Every PR review (selected dynamically from `receipt.json` `content_type` and `risk_tier`) |

---

## 2. Operational Rules

1. **Selective loading only**: Read only the `SKILL.md` of the single BMAD skill needed for the current step. Do not preload unrelated BMAD agents or skills.
2. **No gate bypass**: BMAD workflows are advisory reasoning/authoring aids. They never bypass Smart5-Skill's Gate A (SPEC), Gate B (Plan), `audit_preflight.py`, Gate D (Epic), or `safe-git-pr` two-turn publish rules.
3. **Graceful fallback**: If a paired BMAD skill is not installed in the active agent environment, perform the equivalent check manually and record `FALLBACK_USED` in the run notes or report. Never pretend a BMAD skill ran.
4. **Language alignment**: Keep BMAD-generated technical specs/plans in English; summarize decisions and approval asks to the user in plain Vietnamese per `resources/references/communication-and-questions.md`.
5. **Version note**: Paired BMAD skills retain their own upstream layout; Smart5-Skill v2.0.0 versioning (`check_skill_version.py`) applies to `core-skills/` and `MANIFEST.json`.

---

## 3. Output & Draft Folder Policy (Local Drafts vs Canonical Docs)

Smart5 uses **Option B (local scratch + explicit promotion)** so BMAD always reads the right source of truth while keeping `smart5-docs/` clean and protected from accidental overwrites:

1. **Read from canonical `smart5-docs/`**: Configure `_bmad/custom/config.toml` so `modules.bmm.project_knowledge = "{project-root}/smart5-docs"` (never legacy `docs/`).
2. **Write working drafts to `{project-root}/_bmad-output/`**: Keep `output_folder`, `planning_artifacts`, `implementation_artifacts`, and `test_artifacts` inside `{project-root}/_bmad-output/` on the developer's machine. This protects SHA-256-locked `SPEC-*.md` and `agent-work/plans/*.md` files from unintended edits.
3. **Never commit `_bmad-output/`**: Do not commit BMAD scratch outputs into `smart5-docs/` or any code repository.
4. **Promote only approved artifacts**: Once a draft passes human review at the matching gate, copy/distill **only the finalized artifact** into its canonical home in `smart5-docs/`:
   - Gate A (`SPEC`) → `smart5-docs/specs/SPEC-<EPIC>.md` (record `spec_content_sha256` with `new_decision_id.py`)
   - Gate B (`Plan`) → `smart5-docs/agent-work/plans/<TASK-ID>.md` (record `plan_content_sha256` with `new_decision_id.py`)
   - Gate C/D (`Audit` / `Traceability` / `Retro`) → `smart5-docs/agent-work/audits/` or `smart5-docs/agent-work/epic-audits/`
   - Requirements / BA packs → `smart5-docs/requirements/` (or project `docs_root`)
