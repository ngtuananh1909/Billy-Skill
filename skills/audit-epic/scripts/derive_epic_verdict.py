#!/usr/bin/env python3
"""Derive deterministic Epic audit verdict according to Gate D rules.

Evaluates evidence across repositories, task ledger, traceability,
integration commands, and findings.
Proposes EPIC_READY on PASS / PASS_WITH_WARNINGS (never marks DONE).
"""

import argparse
import json
from pathlib import Path
import re
import sys

# Attempt importing status_helper from common
try:
    _common_path = Path(__file__).resolve().parents[2] / "common"
    if str(_common_path) not in sys.path:
        sys.path.insert(0, str(_common_path))
    from status_helper import normalize_status
except ImportError:
    def normalize_status(raw: str | None) -> str:
        if not raw:
            return "BACKLOG"
        s = raw.replace("`", "").strip()
        cleaned = re.sub(r"^[^\w]+", "", s).strip().upper()
        return cleaned if cleaned else "BACKLOG"



def derive_epic_verdict(
    manifest: dict,
    ledger: dict,
    traceability: dict,
    integration_evidence: list[dict],
    base_findings: list[dict],
) -> dict:
    findings = list(base_findings)

    # 1. Check repository cleanliness
    for repo in manifest.get("repositories", []):
        if not repo.get("clean", True):
            return {
                "verdict": "BLOCKED",
                "proposed_status": "BLOCKED",
                "rationale": f"Working tree in repository '{repo.get('name')}' is dirty. Audit requires clean working trees across all repositories.",
                "authority_rule": "The audit verdict proposes next state. Only human Project Lead (Billy) marks an Epic DONE.",
                "findings": findings,
            }

    # 2. Check task commit ancestry
    for t in ledger.get("tasks", []):
        if normalize_status(t.get("status")) in ("DONE", "READY_TO_PUBLISH"):
            if not t.get("commit_in_target_history", False):
                findings.append(
                    {
                        "id": f"FIND-ANC-{t.get('task_id')}",
                        "category": "TASK_INTEGRATION",
                        "severity": "P0",
                        "title": f"Task commit not found in target branch history",
                        "description": f"Task {t.get('task_id')} target commit '{t.get('commit_sha')}' is not an ancestor of HEAD in current target branch.",
                        "location": f"agent-work/TASKS.md:{t.get('task_id')}",
                        "remediation": f"Ensure branch for {t.get('task_id')} is cleanly integrated into target branch.",
                    }
                )

    # 3. Check integration command failures
    for idx, cmd in enumerate(integration_evidence):
        if not cmd.get("passed", False):
            findings.append(
                {
                    "id": f"FIND-INT-{idx+1:03d}",
                    "category": "CROSS_REPO_INTEGRATION",
                    "severity": "P0",
                    "title": f"Integration command failed: {cmd.get('description', cmd.get('command'))}",
                    "description": f"Command exited with code {cmd.get('exit_code')}: {cmd.get('output_redacted')}",
                    "location": cmd.get("cwd", ""),
                    "remediation": "Resolve integration command failure and re-run check.",
                }
            )

    # 4. Check traceability gaps
    for it in traceability.get("items", []):
        if it.get("status") == "UNMAPPED":
            findings.append(
                {
                    "id": f"FIND-TRC-{it.get('ac_id')}",
                    "category": "REQUIREMENTS_TRACEABILITY",
                    "severity": "P1",
                    "title": f"Acceptance criterion unverified: {it.get('ac_id')}",
                    "description": f"Criterion '{it.get('description')}' has no implementing tasks or verified automated test cases.",
                    "location": f"specs/SPEC-{manifest.get('epic_id')}.md",
                    "remediation": "Assign task to implement criterion or attach automated test oracle.",
                }
            )

    # 5. Check incomplete tasks or legacy v1 tasks
    summary = ledger.get("tasks_summary", {})
    incomplete_tasks = summary.get("incomplete", 0)
    legacy_tasks = summary.get("legacy_v1", 0)

    if incomplete_tasks > 0 or legacy_tasks > 0:
        details = []
        if incomplete_tasks > 0:
            reasons = [f"{t.get('task_id')}: {t['incomplete_reason']}" for t in ledger.get("tasks", []) if t.get("incomplete_reason")]
            shown = "; ".join(reasons[:8]) + (f"; and {len(reasons) - 8} more" if len(reasons) > 8 else "")
            details.append(f"{incomplete_tasks} task(s) incomplete or unaudited" + (f" ({shown})" if shown else ""))
        if legacy_tasks > 0:
            details.append(f"{legacy_tasks} task(s) evaluated under legacy v1 rules without v2 retro-audit")
        return {
            "verdict": "INCOMPLETE",
            "proposed_status": "EPIC_INCOMPLETE",
            "rationale": f"Epic has unfinished tasks: {'; '.join(details)}. All tasks must be completed with valid v2 evidence before an Epic can be closed.",
            "authority_rule": "The audit verdict proposes next state. Only human Project Lead (Billy) marks an Epic DONE.",
            "findings": findings,
        }

    # 6. Tally findings by severity
    p0_count = sum(1 for f in findings if f.get("severity") == "P0")
    p1_count = sum(1 for f in findings if f.get("severity") == "P1")
    p2_count = sum(1 for f in findings if f.get("severity") == "P2")
    p3_count = sum(1 for f in findings if f.get("severity") == "P3")

    # 7. Check for blocking findings
    if p0_count > 0 or p1_count > 0 or p2_count > 0:
        return {
            "verdict": "EPIC_FAIL",
            "proposed_status": "EPIC_FAIL",
            "rationale": f"Epic audit failed with blocking findings: {p0_count} P0, {p1_count} P1, {p2_count} P2. Remediation is required before re-audit.",
            "authority_rule": "The audit verdict proposes next state. Only human Project Lead (Billy) marks an Epic DONE.",
            "findings": findings,
        }

    # 8. Check snapshot type
    snapshot_type = manifest.get("snapshot_type", "FEATURE_BRANCH")
    if snapshot_type != "INTEGRATED_MAIN":
        return {
            "verdict": "PRE_INTEGRATION_PASSED",
            "proposed_status": "PRE_INTEGRATION_PASSED",
            "rationale": "All tasks and cross-repo checks passed on feature branches. Epic is ready for integration into main, but final PASS requires an integrated snapshot on main.",
            "authority_rule": "The audit verdict proposes next state. Only human Project Lead (Billy) marks an Epic DONE.",
            "findings": findings,
        }

    # 9. Clean pass on main
    if p3_count > 0:
        return {
            "verdict": "PASS_WITH_WARNINGS",
            "proposed_status": "EPIC_READY",
            "rationale": f"All tasks and integration checks passed on main. {p3_count} non-blocking P3 suggestion(s) recorded. Proposing EPIC_READY.",
            "authority_rule": "The audit verdict proposes next state. Only human Project Lead (Billy) marks an Epic DONE.",
            "findings": findings,
        }

    return {
        "verdict": "PASS",
        "proposed_status": "EPIC_READY",
        "rationale": "100% of tasks verified with v2 evidence on main. All integration checks passed with zero findings. Proposing EPIC_READY.",
        "authority_rule": "The audit verdict proposes next state. Only human Project Lead (Billy) marks an Epic DONE.",
        "findings": findings,
    }


def main():
    parser = argparse.ArgumentParser(description="Derive Epic audit verdict")
    parser.add_argument("--manifest", required=True, help="Path to manifest.json")
    parser.add_argument("--ledger", required=True, help="Path to task_ledger.json")
    parser.add_argument("--traceability", required=True, help="Path to traceability.json")
    parser.add_argument("--evidence", required=True, help="Path to integration_evidence.jsonl")
    parser.add_argument("--findings", required=True, help="Path to findings.json")
    parser.add_argument("--output", help="Output path for verdict.json")

    args = parser.parse_args()

    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    ledger = json.loads(Path(args.ledger).read_text(encoding="utf-8"))
    traceability = json.loads(Path(args.traceability).read_text(encoding="utf-8"))

    evidence = []
    if Path(args.evidence).is_file():
        for line in Path(args.evidence).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                evidence.append(json.loads(line))

    findings = []
    if Path(args.findings).is_file():
        findings = json.loads(Path(args.findings).read_text(encoding="utf-8"))

    verdict_res = derive_epic_verdict(
        manifest=manifest,
        ledger=ledger,
        traceability=traceability,
        integration_evidence=evidence,
        base_findings=findings,
    )

    output_json = json.dumps(verdict_res, indent=2)
    if args.output:
        Path(args.output).write_text(output_json, encoding="utf-8")
        print(f"Verdict written to {args.output}")
    else:
        print(output_json)


if __name__ == "__main__":
    main()
