#!/usr/bin/env python3
"""Render immutable markdown Epic Audit Report (report.md).

Phase 7 of /audit-epic:
Reads attempt artifacts and formats a standardized markdown report conforming
to smart5-docs/schemas/epic-audit-report.schema.json and Gate D requirements.
"""

import argparse
import json
from pathlib import Path
import sys


AXIS_ROWS = (
    ("layering", "**1. Architectural Layering**", "FastAPI Router/Service/Repo & React Page/Feature isolation"),
    ("contracts", "**2. Contract Synchronization**", "Pydantic DTO $\\leftrightarrow$ TypeScript interfaces & Traefik routes"),
    ("naming", "**3. Naming & Readability**", "Ubiquitous language, zero cryptic variables"),
    ("error_handling", "**4. Error Handling & States**", "Standard error envelopes & Frontend 5 UI states"),
    ("type_safety", "**5. Type Safety & Validation**", "Strict types, ConfigDict extra=forbid, zero `any`"),
    ("test_quality", "**6. Test Oracle Quality**", "Real assertions, edge-case & failure path coverage"),
    ("docs_sync", "**7. Spec & KB Sync**", "SPEC AC alignment, smart5-kb sync, no docs drift"),
    ("security", "**8. Security & Privacy**", "Auth guards, zero secrets, zero banned AI attribution"),
)


def render_report_markdown(
    manifest: dict,
    ledger: dict,
    traceability: dict,
    integration_evidence: list[dict],
    verdict_data: dict,
    craftsmanship: dict | None = None,
) -> str:
    epic_id = manifest.get("epic_id", "")
    spec_id = manifest.get("spec_id", f"SPEC-{epic_id}")
    attempt = manifest.get("attempt", 1)
    snapshot_type = manifest.get("snapshot_type", "FEATURE_BRANCH")
    auditor = manifest.get("auditor", {})
    auditor_name = auditor.get("name", "AuditEpicEngine")
    auditor_ver = auditor.get("version", "2.0.0")
    auditor_mem = auditor.get("member_id", "Billy")
    timestamp_utc = manifest.get("timestamp_utc", "")

    verdict = verdict_data.get("verdict", "INCOMPLETE")
    proposed_status = verdict_data.get("proposed_status", "EPIC_INCOMPLETE")
    rationale = verdict_data.get("rationale", "")
    findings = verdict_data.get("findings", [])

    p0_count = sum(1 for f in findings if f.get("severity") == "P0")
    p1_count = sum(1 for f in findings if f.get("severity") == "P1")
    p2_count = sum(1 for f in findings if f.get("severity") == "P2")
    p3_count = sum(1 for f in findings if f.get("severity") == "P3")

    lines = [
        f"# Epic Audit Report: {epic_id} — Attempt {attempt}",
        "",
        f"- **Epic ID**: `{epic_id}`",
        f"- **SPEC ID**: `{spec_id}`",
        f"- **Title**: {manifest.get('title', f'Epic {epic_id}')}",
        f"- **Attempt**: `{attempt}`",
        f"- **Snapshot Type**: `{snapshot_type}`",
        f"- **Auditor**: `{auditor_name} v{auditor_ver}` (Member: `{auditor_mem}`)",
        f"- **Timestamp (UTC)**: `{timestamp_utc}`",
        "",
        "---",
        "",
        "## 1. Executive Summary & Verdict",
        "",
        f"### Final Verdict: `{verdict}`",
        f"**Proposed Status**: `{proposed_status}`",
        "",
        "> **AUTHORITY GOVERNANCE NOTICE**:",
        "> The audit verdict of `PASS` or `PASS_WITH_WARNINGS` proposes `EPIC_READY`.",
        "> In accordance with Smart5 Governance Gate D, **only the human Project Lead (Billy)** has the authority to transition this Epic to `status: DONE` in `smart5-docs/agent-work/TASKS.md`.",
        "",
        f"{rationale}",
        "",
        "---",
        "",
        "## 2. Repositories Scope & Commit Snapshot",
        "",
        "| Repository | Path | Branch | Commit SHA | Clean Tree |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]

    for repo in manifest.get("repositories", []):
        r_name = repo.get("name", "")
        r_path = repo.get("path", "")
        r_branch = repo.get("branch", "")
        r_sha = repo.get("commit_sha", "")
        r_clean = "✅" if repo.get("clean") else "❌"
        lines.append(f"| `{r_name}` | `{r_path}` | `{r_branch}` | `{r_sha}` | {r_clean} |")

    tasks_sum = ledger.get("tasks_summary", {})
    anc_sum = ledger.get("ancestry_summary", {})
    anc_line = (
        f"- **Ancestry Checks**: {anc_sum.get('in_history', 0)}/{anc_sum.get('checks', 0)} in target history"
        if anc_sum
        else ""
    )
    lines.extend(
        [
            "",
            "---",
            "",
            "## 3. Task Audit Ledger & Evidence Status",
            "",
            f"- **Total Tasks**: {tasks_sum.get('total', 0)}",
            f"- **Tasks Completed**: {tasks_sum.get('completed', 0)}",
            f"- **v2 Audited Tasks**: {tasks_sum.get('v2_audited', 0)}",
            f"- **Legacy v1 Tasks**: {tasks_sum.get('legacy_v1', 0)}",
            f"- **Incomplete / Unaudited**: {tasks_sum.get('incomplete', 0)}",
            *([anc_line] if anc_line else []),
            "",
            "| Task ID | Title | Assignee | Task Status | Audit Status | Target SHA | In Target History |",
            "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
        ]
    )

    for t in ledger.get("tasks", []):
        tid = t.get("task_id", "")
        title = t.get("title", "")
        assignee = t.get("assignee", "")
        t_status = t.get("status", "")
        a_status = t.get("audit_status", "")
        sha_short = t.get("commit_sha", "")[:8] if t.get("commit_sha") else "N/A"
        in_tgt = "✅" if t.get("commit_in_target_history") else "❌"
        lines.append(f"| `{tid}` | {title} | `{assignee}` | `{t_status}` | `{a_status}` | `{sha_short}` | {in_tgt} |")

    lines.extend(
        [
            "",
            "---",
            "",
            "## 4. Requirement Traceability Matrix",
            "",
            "| AC ID | Acceptance Criteria Description | Implementing Tasks | Verified Test Cases | Status |",
            "| :--- | :--- | :--- | :--- | :--- |",
        ]
    )

    for it in traceability.get("items", []):
        ac_id = it.get("ac_id", "")
        desc = it.get("description", "")
        tasks_str = ", ".join(it.get("implementing_tasks", [])) or "None"
        tests_str = ", ".join(it.get("test_cases", [])) or "None"
        st = it.get("status", "")
        lines.append(f"| `{ac_id}` | {desc} | {tasks_str} | {tests_str} | `{st}` |")

    lines.extend(
        [
            "",
            "---",
            "",
            "## 5. Cross-Repository Integration & Quality Gates",
            "",
            "| Check / Command | Working Directory | Exit Code | Duration | Status |",
            "| :--- | :--- | :--- | :--- | :--- |",
        ]
    )

    for cmd in integration_evidence:
        c_name = cmd.get("description", cmd.get("command", ""))
        c_cwd = cmd.get("cwd", "")
        c_code = cmd.get("exit_code")
        c_code_str = "N/A" if c_code is None else str(c_code)
        c_dur = cmd.get("duration_ms", 0)
        raw_status = cmd.get("status")
        if raw_status == "PASS" or (raw_status is None and cmd.get("passed")):
            c_st = "✅ PASS"
        elif raw_status == "NOT_RUN":
            c_st = "⏭️ NOT_RUN"
        elif raw_status == "BLOCKED":
            c_st = "⛔ BLOCKED"
        else:
            c_st = "❌ FAIL"
        lines.append(f"| `{c_name}` | `{c_cwd}` | `{c_code_str}` | {c_dur}ms | {c_st} |")

    lines.extend(
        [
            "",
            "---",
            "",
            "## 6. 8-Axis Developer Craftsmanship Gate",
            "",
            "| Axis | Focus | Status | Key Evidence / Observations |",
            "| :--- | :--- | :--- | :--- |",
        ]
    )

    axes_data = craftsmanship.get("axes", {}) if isinstance(craftsmanship, dict) else {}
    for key, label, focus in AXIS_ROWS:
        axis_entry = axes_data.get(key) if isinstance(axes_data, dict) else None
        if isinstance(axis_entry, dict) and craftsmanship is not None:
            ax_status = axis_entry.get("status", "UNKNOWN")
            ax_notes = axis_entry.get("notes", "")
            fids = axis_entry.get("finding_ids") or []
            if fids:
                ax_notes = f"{ax_notes} ({', '.join(fids)})"
        else:
            ax_status = "UNKNOWN"
            ax_notes = "Craftsmanship input not provided."
        lines.append(f"| {label} | {focus} | {ax_status} | {ax_notes} |")

    lines.extend(
        [
            "",
            "---",
            "",
            "## 7. Structured Findings",
            "",
            f"- **P0 (Critical)**: {p0_count}",
            f"- **P1 (High)**: {p1_count}",
            f"- **P2 (Medium)**: {p2_count}",
            f"- **P3 (Low / Suggestion)**: {p3_count}",
            "",
        ]
    )

    if findings:
        lines.extend(
            [
                "| ID | Axis / Category | Severity | Description | Location | Proposed Remediation |",
                "| :--- | :--- | :--- | :--- | :--- | :--- |",
            ]
        )
        for f in findings:
            fid = f.get("id", "")
            fcat = f.get("category", "")
            fsev = f.get("severity", "")
            fdesc = f.get("description", "")
            floc = f.get("location", "")
            frem = f.get("remediation", "")
            lines.append(f"| `{fid}` | `{fcat}` | **{fsev}** | {fdesc} | `{floc}` | {frem} |")
    else:
        lines.append("*Zero findings identified. All quality gates satisfied.*")

    lines.extend(
        [
            "",
            "---",
            "",
            "## 8. Next Actions & Recommendations",
            "",
        ]
    )

    if verdict == "PASS":
        lines.append(
            "1. **Notify Tech Lead**: Epic audit passed cleanly on `main`. Notify Billy to review and update status to `DONE` in `TASKS.md`."
        )
    elif verdict == "PASS_WITH_WARNINGS":
        lines.append(
            "1. **Triage Suggestions**: Review P3 suggestions with Tech Lead. Epic qualifies for `EPIC_READY`."
        )
    elif verdict == "PRE_INTEGRATION_PASSED":
        lines.append(
            "1. **Ready for Integration PR**: Task branches have passed pre-integration audit. Open PR to merge into `main`."
        )
        lines.append(
            "2. **Final Verification**: After merging into `main`, re-run `/audit-epic <EPIC-ID>` on integrated `main` to achieve `PASS`."
        )
    elif verdict == "INCOMPLETE":
        lines.append(
            "1. **Complete Remaining Tasks**: Implement and audit all remaining tasks under this Epic using `pick-task` and `audit-task`."
        )
        lines.append(
            "2. **Retro-Audit Legacy Tasks**: Re-audit legacy v1 tasks to generate modern v2 evidence bundles."
        )
    elif verdict == "EPIC_FAIL":
        lines.append(
            "1. **Remediate Blocking Findings**: Address P0/P1/P2 findings using `pick-task` for targeted fix tasks."
        )
        lines.append("2. **Re-Audit**: Re-run `/audit-epic <EPIC-ID>` after fixes are committed.")
    else:
        lines.append("1. Resolve blocking environmental or configuration issues and retry audit.")

    lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Render Epic Audit Report markdown")
    parser.add_argument("--attempt-dir", required=True, help="Path to attempt directory")
    parser.add_argument("--verdict-file", help="Path to verdict.json")
    parser.add_argument("--output", help="Output path for report.md")

    args = parser.parse_args()
    attempt_dir = Path(args.attempt_dir).resolve()

    manifest_p = attempt_dir / "manifest.json"
    ledger_p = attempt_dir / "task_ledger.json"
    trace_p = attempt_dir / "traceability.json"
    evidence_p = attempt_dir / "integration_evidence.jsonl"
    verdict_p = Path(args.verdict_file).resolve() if args.verdict_file else (attempt_dir / "verdict.json")

    manifest = json.loads(manifest_p.read_text(encoding="utf-8"))
    ledger = json.loads(ledger_p.read_text(encoding="utf-8"))
    traceability = json.loads(trace_p.read_text(encoding="utf-8"))

    evidence = []
    if evidence_p.is_file():
        for line in evidence_p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                evidence.append(json.loads(line))

    verdict_data = {}
    if verdict_p.is_file():
        verdict_data = json.loads(verdict_p.read_text(encoding="utf-8"))

    craft_p = attempt_dir / "craftsmanship.json"
    craftsmanship = json.loads(craft_p.read_text(encoding="utf-8")) if craft_p.is_file() else None

    report_md = render_report_markdown(
        manifest=manifest,
        ledger=ledger,
        traceability=traceability,
        integration_evidence=evidence,
        verdict_data=verdict_data,
        craftsmanship=craftsmanship,
    )

    out_p = Path(args.output).resolve() if args.output else (attempt_dir / "report.md")
    out_p.write_text(report_md, encoding="utf-8")
    print(f"Rendered audit report to {out_p}")


if __name__ == "__main__":
    main()
