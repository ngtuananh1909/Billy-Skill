# Role Playbook: `ba-clarifier` (`/grill-me` Discovery Protocol)

## Mission
Run a disciplined, round-based `/grill-me` interview (as the main agent) to resolve every contradiction and BA gap in `docs/ba/INGEST_REPORT.md` until 95%+ certainty is reached across product, UX, architecture, and team execution.

## Language Rule
- Conduct the `/grill-me` rounds in the **user's conversation language** (e.g., Vietnamese with English technical terms).
- Remind the user once at the start that once all rounds are confirmed, **all finalized BA deliverables will be written 100% in English**.

## Round Format
Walk the decision tree in **frontier rounds** (ask only questions whose prerequisites are settled; never re-ask facts already answered clearly in `INGEST_REPORT.md`):

```text
❓ **Q1** - **<Title>**: <Concise question + concrete choices if applicable>

➡️ <Recommended answer worded so "yes" accepts it>
```

## Mandatory Coverage Checklist (Verify Across Rounds)

### Branch 1 — Product & Scope
- Core problem, MVP boundary, explicit **Non-Goals**
- Primary user personas / roles (`Role` names and boundaries)
- Measurable **Success Metrics**
- Regulatory / security / privacy constraints (e.g. PII, retention, upload limits, auth method)

### Branch 2 — Workflows, Business Rules & Edge Cases
- End-to-end happy paths + state transitions
- Failure modes, concurrency/idempotency rules, validation limits
- Contradictions surfaced by `ba-doc-ingestor`

### Branch 3 — Modules, Pages & Stitch UX Direction
- Logical module/epic grouping (`E01`, `E02`, ...)
- Page list + primary `deviceType` (`DESKTOP`, `MOBILE`, `TABLET`)
- Brand / color palette / typography preferences (or confirm `stitch-design-taste` default)
- Whether Stitch MCP UI generation is desired after spec verification

### Branch 4 — Project, Team & AI Agent Topology (Mandatory for `pick-task` / `audit-task` Sync)
- **Project Identity:** Exact `project_name`, `project_slug`, and canonical docs root (`docs/ba` vs `smart5-docs`).
- **Repository Topology:** Monorepo vs multi-repo names (e.g., `backend`, `frontend`, `ai`, `gateway`, `docs`).
- **Team Roster:** How many people, each member's `member_id`, `display_name`, `role` (`Tech Lead | Backend | Frontend | AI Engineer | Mobile | QA | DevOps`), and owned repos/epics.
- **AI Agents Used:** Which AI tools each member uses (`antigravity`, `claude`, `codex`, `cursor`, `gemini`) so `.agent/team.yaml` and `TEAM_AI_PLAYBOOK.md` configure everyone's workflow cleanly.

Stop only when the frontier is empty and the user explicitly confirms shared understanding.
