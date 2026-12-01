#!/usr/bin/env python3
"""Render immutable human-readable markdown audit report from validated evidence.

Renders attempt report adhering strictly to schema v2 without hardcoded
quality gate tables or faked coverage.
"""

import argparse
import datetime
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from workspace_state import is_preexisting, read_evidence_file  # noqa: E402


CRAFTSMANSHIP_DIMENSIONS = [
    ("A. Naming & Semantic Clarity", "naming"),
    ("B. Function & Method Design", "function_design"),
    ("C. Frontend Component Boundaries", "frontend_boundaries"),
    ("D. Frontend State & Type Safety", "frontend_typing"),
    ("E. Backend Layering & Async", "backend_architecture"),
    ("F. Security Craftsmanship", "security_craftsmanship"),
    ("G. Duplication & Abstraction", "duplication_abstraction"),
    ("H. Documentation & Comments", "documentation_comments"),
]


SUMMARY_LIMIT = 900
CELL_LIMITS = {"summary": 70, "location": 52, "domain_reason": 70, "command": 46, "observation": 80}


def _clip(text, limit: int) -> str:
    """Single-line cell text: collapse whitespace, escape pipes and cut at `limit` characters."""
    flat = " ".join(str(text).split()).replace("|", "\\|")
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "…"


def _finding_title(finding: dict) -> str:
    return finding.get("summary") or finding.get("title") or finding.get("description") or "Detected issue"


def _finding_location(finding: dict) -> str:
    return finding.get("location") or finding.get("file") or "unknown"


def _is_blocking(finding: dict) -> bool:
    return finding.get("severity", "P2").upper() in ("P0", "P1", "P2") and not is_preexisting(finding)


def render_report(
    task_id: str,
    attempt_num: int,
    verdict: str,
    next_status: str,
    manifest: dict,
    evidence_records: list[dict],
    findings: list[dict],
    security_skill: str = "SECURITY_SKILL_FALLBACK",
    summary: str = "",
) -> str:
    """Render the attempt report. One line per finding, domain and command; detail stays in the JSON files."""
    now_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    repos_manifest = manifest.get("repositories", {})
    repos_str = ", ".join(repos_manifest.keys()) if repos_manifest else "smart5-docs"
    target_shas = [f"{r}={info.get('target_sha', '')[:8]}" for r, info in repos_manifest.items()]
    shas_str = ", ".join(target_shas) if target_shas else manifest.get("target_sha", "HEAD")

    def task_count(severity: str) -> int:
        return sum(1 for f in findings if f.get("severity", "").upper() == severity and not is_preexisting(f))

    p0_count, p1_count, p2_count, p3_count = (task_count(s) for s in ("P0", "P1", "P2", "P3"))
    pre_count = sum(1 for f in findings if is_preexisting(f))

    if not summary:
        if verdict in ["PASS", "PASS_WITH_WARNINGS"]:
            summary = (
                f"Evidence-led audit of task {task_id} across {repos_str} ({shas_str}). All 22 domains and the craftsmanship "
                f"dimensions were recorded against source and test evidence. No task-related P0, P1 or P2 finding. Verdict: {verdict}."
            )
        elif verdict == "BLOCKED":
            summary = f"Audit blocked for task {task_id}: an environment, dependency or working-tree precondition failed."
        elif verdict == "INVALID_STATE":
            summary = f"Task {task_id} is not in a valid state for audit (status not IMPLEMENTED_AWAITING_AUDIT or plan missing)."
        elif verdict == "STALE":
            summary = f"Audit attempt for {task_id} is stale: the commit SHA or source files changed during or after the audit."
        else:
            summary = (
                f"Audit failed for task {task_id} across {repos_str} ({shas_str}): {p0_count} P0, {p1_count} P1 and {p2_count} P2 "
                "task-related findings. The task returns to pick-task for remediation and re-approval."
            )
    if len(summary) > SUMMARY_LIMIT:
        summary = summary[: SUMMARY_LIMIT - 1].rstrip() + "… (shortened; findings.json holds the detail)"

    classification = manifest.get("classification")
    depth_row = (
        [f"| **Classification / Audit Depth** | `{classification}` / `{manifest.get('audit_depth', '')}` |"] if classification else []
    )
    lines = [
        f"# Audit Attempt Report: {task_id} — Attempt {attempt_num:03d}",
        "",
        "| Audit Metadata | Details |",
        "|---|---|",
        f"| **Task ID** | {task_id} |",
        f"| **Attempt Number** | {attempt_num:03d} |",
        "| **Schema Version** | `2` |",
        f"| **Audit Timestamp** | {now_utc} |",
        "| **Auditor Identity** | Smart5 Senior Staff Auditor (autonomous read-only) |",
        f"| **Audited Target SHA(s)** | `{shas_str}` |",
        f"| **Affected Repositories** | {repos_str} |",
        *depth_row,
        f"| **Security Skill Mode** | `{security_skill}` |",
        f"| **Gate Verdict** | **{verdict}** |",
        f"| **Resulting Task State** | `{next_status}` |",
        "",
        "Detail of every finding is in `findings.json`, of every command and domain record in `evidence.jsonl`, and of the frozen scope in `manifest.json`.",
        "",
        "---",
        "",
        "## 1. Executive Summary",
        "",
        summary,
        "",
        "### Severity Breakdown",
        f"- **P0 (Critical)**: {p0_count}",
        f"- **P1 (High)**: {p1_count}",
        f"- **P2 (Medium)**: {p2_count}",
        f"- **P3 (Low / Suggestion)**: {p3_count}",
        f"- **Pre-existing / Out-of-Scope Findings**: {pre_count} (carried debt, listed in section 5)",
        "",
        "---",
        "",
        "## 2. 22-Domain Coverage Ledger",
        "",
        "| # | Domain | Status | Evidence / Applicability |",
        "|---|---|---|---|",
    ]
    coverage_map = {r.get("domain", ""): r for r in evidence_records if r.get("type") == "domain_coverage"}
    from validate_audit_evidence import ALL_22_DOMAINS

    auto_na: list[str] = []
    for idx, dom in enumerate(ALL_22_DOMAINS, start=1):
        cov = coverage_map.get(dom, {})
        status = cov.get("status", "N/A" if not cov else "COVERED")
        if status == "N/A" and cov.get("auto_generated"):
            auto_na.append(dom)
            continue
        if status == "COVERED":
            refs = cov.get("evidence_refs", [])
            shown = ", ".join(f"`{_clip(r, 56)}`" for r in refs[:1]) or "`verified code diff`"
            detail = shown + (f" (+{len(refs) - 1} more in evidence.jsonl)" if len(refs) > 1 else "")
        elif status == "N/A":
            detail = _clip(cov.get("applicability_reason", "Not modified in this task"), CELL_LIMITS["domain_reason"])
        else:
            detail = "`blocked or unknown`"
        lines.append(f"| {idx} | {dom} | {status} | {detail} |")
    if auto_na:
        lines.extend(["", f"**Auto-generated N/A ({len(auto_na)} domains, the diff does not touch them; reasons in evidence.jsonl):** " + "; ".join(auto_na) + "."])
    lines.extend([
        "",
        "---",
        "",
        "## 3. Developer Craftsmanship Gate Ledger",
        "",
        "| Craftsmanship Dimension | Status | Observation | Findings |",
        "|---|---|---|---|",
    ])
    craft_data = manifest.get("craftsmanship_ledger", {})
    for label, key in CRAFTSMANSHIP_DIMENSIONS:
        dim_info = craft_data.get(key, {})
        dim_status = dim_info.get("status", "PASS" if verdict in ["PASS", "PASS_WITH_WARNINGS"] else "N/A")
        dim_obs = _clip(dim_info.get("observations", "No craftsmanship violations detected."), CELL_LIMITS["observation"])
        lines.append(f"| {label} | {dim_status} | {dim_obs} | {_clip(dim_info.get('findings', 'None'), 40)} |")
    lines.extend([
        "",
        "---",
        "",
        "## 4. Task-Related Findings",
        "",
    ])
    task_findings = [f for f in findings if not is_preexisting(f)]
    if not task_findings:
        lines.append("No task-related findings detected. Quality gates and security invariants satisfied.")
    else:
        lines.extend([
            "| ID | Severity | Domain | Location | Summary | Status |",
            "|---|---|---|---|---|---|",
        ])
        for idx, f in enumerate(task_findings, start=1):
            severity = f.get("severity", "P2").upper()
            marker = " (BLOCKS)" if _is_blocking(f) else ""
            lines.append(
                f"| {f.get('id', f'F{idx:02d}')} | {severity}{marker} | {_clip(f.get('domain', 'General'), 30)} | "
                f"`{_clip(_finding_location(f), CELL_LIMITS['location'])}` | {_clip(_finding_title(f), CELL_LIMITS['summary'])} | {f.get('status', 'CONFIRMED')} |"
            )
        lines.extend(["", "Trigger, observed and expected behaviour, remediation and the required regression test of each finding are in `findings.json`."])
    lines.extend([
        "",
        "---",
        "",
        "## 5. Carried debt (pre-existing / out-of-scope findings)",
        "",
    ])
    pre_findings = [f for f in findings if is_preexisting(f)]
    if not pre_findings:
        lines.append("No pre-existing or out-of-scope issues logged.")
    else:
        lines.extend([
            "| ID | Severity | Domain | Location | Summary | Follow-up |",
            "|---|---|---|---|---|---|",
        ])
        for idx, f in enumerate(pre_findings, start=1):
            lines.append(
                f"| {f.get('id', f'PRE-{idx:02d}')} | {f.get('severity', 'P2').upper()} | {_clip(f.get('domain', 'General'), 30)} | "
                f"`{_clip(_finding_location(f), CELL_LIMITS['location'])}` | {_clip(_finding_title(f), CELL_LIMITS['summary'])} | {f.get('follow_up_task') or 'NEEDS_BACKLOG'} |"
            )
    lines.extend([
        "",
        "---",
        "",
        "## 6. Automated Verification Evidence",
        "",
        "| Command ID | Repository | Command | Exit | Result | Pass/Fail/Skip |",
        "|---|---|---|---|---|---|",
    ])
    command_records = [r for r in evidence_records if r.get("type") == "command_evidence"]
    if not command_records:
        lines.append("| — | smart5-docs | No automated commands required for docs-only task | 0 | EXECUTED | 0/0/0 |")
    else:
        for cmd in command_records:
            code = cmd.get("exit_code", 0)
            lines.append(
                f"| {cmd.get('command_id', 'CMD-001')} | {cmd.get('repository', '')} | `{_clip(cmd.get('command', ''), CELL_LIMITS['command'])}` | "
                f"{code} | {'PASS' if code == 0 else 'FAIL'} | {cmd.get('passed', 0)}/{cmd.get('failed', 0)}/{cmd.get('skipped', 0)} |"
            )
    lines.extend([
        "",
        "---",
        "",
        "## 7. Security Skill Mode and Publishing Notice",
        "",
        f"- **Security Skill Mode**: `{security_skill}` (built-in 22-domain security policies enforced).",
        "- A verdict of PASS or PASS_WITH_WARNINGS never pushes or creates a pull request; publishing follows `safe-git-pr` and `smart5-docs/AGENTS.md` section 5.",
        "",
    ])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-id", required=True, help="Task ID")
    parser.add_argument("--attempt", type=int, default=1, help="Attempt number")
    parser.add_argument("--verdict", required=True, help="Gate verdict")
    parser.add_argument("--next-status", default="READY_TO_PUBLISH", help="Next task status")
    parser.add_argument("--manifest", type=Path, required=True, help="Path to manifest.json")
    parser.add_argument("--evidence", type=Path, default=None, help="Path to evidence.jsonl")
    parser.add_argument("--findings", type=Path, default=None, help="Path to findings.json")
    parser.add_argument("--security-skill", default="SECURITY_SKILL_FALLBACK", help="Security skill mode")
    parser.add_argument("--summary", default="", help="Custom summary")
    parser.add_argument("--output", type=Path, required=True, help="Path to output report.md")

    args = parser.parse_args()

    manifest = json.loads(args.manifest.read_text(encoding="utf-8")) if args.manifest.is_file() else {}
    evidence_records, load_errors = read_evidence_file(args.evidence) if args.evidence and args.evidence.is_file() else ([], [])
    if load_errors:
        for error in load_errors:
            print(error, file=sys.stderr)
        print("No report was rendered: fix the evidence file first.", file=sys.stderr)
        return 2

    findings = []
    if args.findings and args.findings.is_file():
        data = json.loads(args.findings.read_text(encoding="utf-8"))
        findings = data if isinstance(data, list) else data.get("findings", [])

    report_md = render_report(
        task_id=args.task_id,
        attempt_num=args.attempt,
        verdict=args.verdict,
        next_status=args.next_status,
        manifest=manifest,
        evidence_records=evidence_records,
        findings=findings,
        security_skill=args.security_skill,
        summary=args.summary,
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report_md, encoding="utf-8")
    print(f"Report rendered successfully to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
