# Audit Attempt Report: [TASK-ID] — Attempt [NNN]

`render_audit_report.py` writes this report from `manifest.json`, `evidence.jsonl` and `findings.json`. Every finding, domain and command is **one line**; the detail stays in the JSON files, which the report points to. A report is normally 8-12 KB; before this format it reached 25-47 KB.

| Audit Metadata | Details |
|---|---|
| **Task ID** | [TASK-ID] |
| **Attempt Number** | [NNN] |
| **Schema Version** | `2` |
| **Audit Timestamp** | [UTC ISO-8601] |
| **Auditor Identity** | [Main Agent / Designated Subagents] |
| **Audited Target SHA(s)** | `[repo=sha8, ...]` |
| **Affected Repositories** | [repositories] |
| **Classification / Audit Depth** | `[CRITICAL]` / `[HIGH]` |
| **Security Skill Mode** | [Approved Skill Name \| `SECURITY_SKILL_FALLBACK`] |
| **Gate Verdict** | **[PASS \| PASS_WITH_WARNINGS \| AUDIT_FAIL \| BLOCKED \| INVALID_STATE \| STALE]** |
| **Resulting Task State** | `[READY_TO_PUBLISH \| AUDIT_FAIL \| BLOCKED]` |

## 1. Executive Summary
[One short paragraph, at most 900 characters: outcome, scope, verdict rationale.]
Severity breakdown counts task-related findings only; pre-existing findings are counted separately.

## 2. 22-Domain Coverage Ledger
| # | Domain | Status | Evidence / Applicability |
One row per domain that has real evidence (`COVERED`, one reference and "+N more") or a hand-written `N/A` reason. Domains the diff does not touch (`auto_generated` N/A records) are grouped into one line below the table, with their reasons in `evidence.jsonl`.

## 3. Developer Craftsmanship Gate Ledger
| Craftsmanship Dimension | Status | Observation | Findings |
One short row for each of the eight dimensions A-H.

## 4. Task-Related Findings
| ID | Severity | Domain | Location | Summary | Status |
One row per finding. A `P0`, `P1` or `P2` row carries `(BLOCKS)`. Trigger, observed and expected behaviour, impact, remediation and the required regression test live in `findings.json`.

## 5. Carried debt (pre-existing / out-of-scope findings)
| ID | Severity | Domain | Location | Summary | Follow-up |
Debt that existed before the task and does not fail it. `Follow-up` is the backlog `TASK-...` row, or `NEEDS_BACKLOG` when none exists yet. A `REQUIRED_DEPENDENCY` finding is not listed here; it blocks.

## 6. Automated Verification Evidence
| Command ID | Repository | Command | Exit | Result | Pass/Fail/Skip |
One row per command; the command is cut to 46 characters (the full text is in `evidence.jsonl`).

## 7. Security Skill Mode and Publishing Notice
Two lines: the security skill mode, and the reminder that a passing verdict never pushes or opens a pull request.

---

Anything the auditor must add beyond the generated sections (acceptance-criteria traceability, a threat model, limitations) goes **after** section 7 under its own heading and should stay short; put long evidence in `evidence.jsonl` instead.
