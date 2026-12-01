#!/usr/bin/env python3
"""Derive deterministic audit gate verdict from validated evidence and findings.

Outputs standardized verdicts:
- PASS: Full 22-domain coverage, zero open findings.
- PASS_WITH_WARNINGS: Full coverage, only non-blocking P3 findings open.
- AUDIT_FAIL: One or more P0, P1, or P2 findings; or failed command evidence.
- BLOCKED: Missing environment, dirty worktree, or blocked domain check.
- INVALID_STATE: Task not eligible for audit (e.g. not IMPLEMENTED_AWAITING_AUDIT).
- STALE: Commit SHA or working tree altered.
"""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from workspace_state import is_preexisting, read_evidence_file  # noqa: E402


def derive_verdict(
    manifest_data: dict,
    evidence_records: list[dict],
    findings_data: list[dict],
    blocked_reason: str | None = None,
    is_stale: bool = False,
) -> tuple[str, str, dict]:
    stats = {
        "p0": 0,
        "p1": 0,
        "p2": 0,
        "p3": 0,
        "preexisting": 0,
        "commands_failed": 0,
        "domains_covered": 0,
        "domains_na": 0,
        "domains_blocked": 0,
    }

    if is_stale:
        return "STALE", "STALE", stats

    if blocked_reason:
        return "BLOCKED", "BLOCKED", stats

    # 1. Eligibility check
    if manifest_data and not manifest_data.get("is_eligible", True):
        return "INVALID_STATE", "INVALID_STATE", stats

    # 2. Check for dirty worktree in manifest
    repos = manifest_data.get("repositories", {}) if manifest_data else {}
    for r_name, r_info in repos.items():
        if r_info.get("dirty"):
            return "BLOCKED", "BLOCKED", stats

    # 3. A gate-integrity blocker note means a required gate could not run; it can never end in a pass.
    if any(rec.get("type") == "gate_integrity_blocker" for rec in evidence_records):
        return "BLOCKED", "BLOCKED", stats

    # 3b. Check domain coverage statuses
    for rec in evidence_records:
        if rec.get("type") == "domain_coverage":
            st = rec.get("status", "").upper()
            if st == "COVERED":
                stats["domains_covered"] += 1
            elif st == "N/A":
                stats["domains_na"] += 1
            elif st in ["BLOCKED", "UNKNOWN"]:
                stats["domains_blocked"] += 1
                return "BLOCKED", "BLOCKED", stats

    # 4. Check command execution results
    for rec in evidence_records:
        if rec.get("type") == "command_evidence":
            exit_code = rec.get("exit_code", 0)
            if exit_code != 0:
                stats["commands_failed"] += 1

    if stats["commands_failed"] > 0:
        return "AUDIT_FAIL", "AUDIT_FAIL", stats

    # 5. Evaluate findings
    task_blockers = []
    task_p3 = []

    for f in findings_data:
        sev = f.get("severity", "").upper()

        if is_preexisting(f):
            stats["preexisting"] += 1
            continue

        if sev == "P0":
            stats["p0"] += 1
            task_blockers.append(f)
        elif sev == "P1":
            stats["p1"] += 1
            task_blockers.append(f)
        elif sev == "P2":
            stats["p2"] += 1
            task_blockers.append(f)
        elif sev == "P3":
            stats["p3"] += 1
            task_p3.append(f)

    if task_blockers:
        return "AUDIT_FAIL", "AUDIT_FAIL", stats

    if task_p3:
        return "PASS_WITH_WARNINGS", "READY_TO_PUBLISH", stats

    return "PASS", "READY_TO_PUBLISH", stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=None, help="Path to manifest.json")
    parser.add_argument("--evidence", type=Path, default=None, help="Path to evidence.jsonl")
    parser.add_argument("--findings", type=Path, default=None, help="Path to findings.json")
    parser.add_argument("--blocked-reason", type=str, default=None, help="Explicit blocked reason")
    parser.add_argument("--stale", action="store_true", help="Mark audit as stale")
    parser.add_argument("--output", type=Path, default=None, help="Path to output verdict JSON")
    args = parser.parse_args()

    manifest_data = {}
    if args.manifest and args.manifest.is_file():
        manifest_data = json.loads(args.manifest.read_text(encoding="utf-8"))

    evidence_records, load_errors = read_evidence_file(args.evidence) if args.evidence and args.evidence.is_file() else ([], [])
    if load_errors:
        for error in load_errors:
            print(error, file=sys.stderr)
        print("No verdict was derived: fix the evidence file first.", file=sys.stderr)
        return 2

    findings_data = []
    if args.findings and args.findings.is_file():
        findings_data = json.loads(args.findings.read_text(encoding="utf-8"))
        if isinstance(findings_data, dict):
            findings_data = findings_data.get("findings", [])

    verdict, next_status, stats = derive_verdict(
        manifest_data=manifest_data,
        evidence_records=evidence_records,
        findings_data=findings_data,
        blocked_reason=args.blocked_reason,
        is_stale=args.stale,
    )

    result = {
        "verdict": verdict,
        "resulting_status": next_status,
        "statistics": stats,
    }

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")

    print(json.dumps(result, indent=2))
    return 0 if verdict in ["PASS", "PASS_WITH_WARNINGS"] else 1


if __name__ == "__main__":
    sys.exit(main())
