#!/usr/bin/env python3
"""Audit runner and report orchestrator for Smart5 audit-task workflow v2.

Orchestrates scope resolution, automated evidence collection, fail-closed
validation, verdict derivation, and human-readable report rendering into
immutable attempt directories:
  smart5-docs/agent-work/audits/<TASK-ID>/attempt-<NNN>/
    ├── manifest.json
    ├── evidence.jsonl
    ├── findings.json
    └── report.md
"""

import argparse
import json
from pathlib import Path
import re
import sys

# Ensure local script directory is on sys.path
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from audit_preflight import format_report, run_preflight
from capture_command_evidence import redact_sensitive_data
from derive_verdict import derive_verdict
from render_audit_report import render_report
from resolve_task_scope import resolve_scope
from validate_audit_evidence import validate_evidence
from workspace_state import read_evidence_file


def get_next_attempt_target(audits_dir: Path, task_id: str) -> tuple[int, Path]:
    task_dir = audits_dir / task_id
    task_dir.mkdir(parents=True, exist_ok=True)

    numbers = []

    # Check legacy files: attempt-001.md
    for p in task_dir.glob("attempt-*.md"):
        m = re.match(r"^attempt-(\d+)\.md$", p.name)
        if m:
            numbers.append(int(m.group(1)))

    # Check v2 directories: attempt-001/
    for p in task_dir.iterdir():
        if p.is_dir():
            m = re.match(r"^attempt-(\d+)$", p.name)
            if m:
                numbers.append(int(m.group(1)))

    next_num = max(numbers, default=0) + 1
    attempt_dir = task_dir / f"attempt-{next_num:03d}"
    attempt_dir.mkdir(parents=True, exist_ok=True)
    return next_num, attempt_dir


def redact_record(value: object) -> object:
    """The value with every string masked by capture_command_evidence's patterns (DSN passwords, tokens, keys)."""
    if isinstance(value, str):
        return redact_sensitive_data(value)[0]
    if isinstance(value, list):
        return [redact_record(item) for item in value]
    if isinstance(value, dict):
        return {key: redact_record(item) for key, item in value.items()}
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-id", type=str, required=True, help="Task ID being audited")
    parser.add_argument("--commit-sha", type=str, default="", help="Exact commit SHA being audited")
    parser.add_argument("--audits-dir", type=Path, required=True, help="Path to smart5-docs/agent-work/audits")
    parser.add_argument("--workspace", type=Path, default=None, help="Path to workspace root")
    parser.add_argument("--manifest-file", type=Path, default=None, help="Pre-generated manifest.json path")
    parser.add_argument("--evidence-file", type=Path, default=None, help="Pre-generated evidence.jsonl path")
    parser.add_argument("--findings-file", type=Path, default=None, help="Path to JSON findings file")
    parser.add_argument("--security-skill", type=str, default="SECURITY_SKILL_FALLBACK", help="Security skill mode")
    parser.add_argument("--affected-repos", nargs="*", default=None, help="Explicit repository list override")
    parser.add_argument("--limited-coverage", action="store_true", help="Audit has low-risk omitted paths (legacy)")
    parser.add_argument("--blocked", type=str, default=None, help="Blocked reason if audit cannot proceed")
    parser.add_argument("--stale", action="store_true", help="Mark audit as stale")
    parser.add_argument("--summary", type=str, default="", help="Custom summary for audit report")
    parser.add_argument(
        "--accept-undeclared", action="append", default=[], metavar="REPO:PATH",
        help="Agree that a changed file outside the plan's declared files is acceptable (repeatable); recorded in verdict.json",
    )

    args = parser.parse_args()

    workspace_root = args.workspace.resolve() if args.workspace else None
    # Only a blocker or stale record the auditor asked for may skip the evidence aborts below. The flags
    # that validation itself derives later (MISSING_DOMAIN, STALE) must not.
    recorded_blocker = bool(args.blocked) or args.stale

    # 0. Phase 0 preflight. A failed precondition (unbound plan, wrong status, dirty tree, stale
    # ledger SHA, missing tools) stops here, before any attempt directory exists. An auditor who
    # explicitly records --blocked or --stale still gets an immutable attempt.
    # Offline runs (pre-generated manifest, no --workspace) cannot read the ledger, so the preflight
    # is skipped and the skip is recorded in the result instead of passing silently.
    if args.blocked or args.stale:
        preflight_state = "SKIPPED_BLOCKER_RECORD"
    elif workspace_root is None:
        preflight_state = "SKIPPED_NO_WORKSPACE"
        print(
            "PREFLIGHT_SKIPPED: no --workspace was given, so the ledger, plan digests and tree state "
            "were not checked. Run audit_preflight.py first.",
            file=sys.stderr,
        )
    else:
        preflight = run_preflight(workspace_root, args.task_id, accept_undeclared=args.accept_undeclared)
        if not preflight.ok:
            print(format_report(preflight), file=sys.stderr)
            print(
                "PREFLIGHT_FAILED: no attempt directory was created. Fix the failed checks, "
                "or record the blocker with --blocked '<reason>'.",
                file=sys.stderr,
            )
            return 2
        preflight_state = "WARN" if any(c.status == "WARN" for c in preflight.checks) else "PASS"

    # 1. Resolve or load manifest
    manifest_data = {}
    if args.manifest_file and args.manifest_file.is_file():
        manifest_data = json.loads(args.manifest_file.read_text(encoding="utf-8"))
    else:
        manifest_data = resolve_scope(workspace_root or Path(".").resolve(), args.task_id)

    # If commit-sha was explicitly passed, override in manifest
    if args.commit_sha:
        manifest_data["target_sha"] = args.commit_sha

    # 2. Load evidence records. A line that is not a JSON object is reported, never skipped: a truncated
    # line may be the failing command the verdict depends on.
    evidence_records, evidence_load_errors = (
        read_evidence_file(args.evidence_file) if args.evidence_file and args.evidence_file.is_file() else ([], [])
    )
    # A record written by hand or by an older capture script may still hold a secret; mask every string
    # before validation, evidence.jsonl and report.md see it.
    evidence_records = [redact_record(record) for record in evidence_records]

    # 3. Load findings
    findings = []
    if args.findings_file and args.findings_file.is_file():
        try:
            data = json.loads(args.findings_file.read_text(encoding="utf-8"))
            findings = data if isinstance(data, list) else data.get("findings", [])
        except Exception as exc:
            print(json.dumps({"error": f"Failed to load findings file: {exc}"}), file=sys.stderr)
            return 1

    # 4. Fail-closed evidence validation
    # If no evidence records were provided and no findings, fail closed
    is_valid, validation_errors = validate_evidence(
        manifest_data=manifest_data,
        evidence_records=evidence_records,
        findings_data=findings,
        workspace_root=workspace_root if not args.stale else None,
    )
    if evidence_load_errors:
        is_valid = False
        validation_errors = [*evidence_load_errors, *validation_errors]

    # 5. Derive verdict
    blocked_reason = args.blocked
    if not is_valid and not blocked_reason:
        # If validation failed, turn validation errors into findings or blocked
        for v_err in validation_errors:
            if "STALE" in v_err:
                args.stale = True
            elif "DIRTY" in v_err or "MISSING_DOMAIN" in v_err or "UNKNOWN_DOMAIN" in v_err:
                blocked_reason = v_err
            else:
                findings.append({
                    "id": f"VAL-ERR-{len(findings)+1:02d}",
                    "severity": "P1",
                    "domain": "Requirements, Traceability & KB Drift",
                    "summary": f"Evidence Validation Error: {v_err}",
                    "description": v_err,
                    "location": "manifest.json",
                    "is_preexisting": False,
                })

    verdict, next_status, stats = derive_verdict(
        manifest_data=manifest_data,
        evidence_records=evidence_records,
        findings_data=findings,
        blocked_reason=blocked_reason,
        is_stale=args.stale,
    )

    # 5b. Rules that make the evidence unusable abort the run before any attempt directory exists. A recorded
    # blocker or a stale audit still gets its attempt: those are the cases where the evidence is unusable.
    aborting = [
        e
        for e in validation_errors
        if e.startswith(("INVALID_COMMAND_RECORD", "UNJUSTIFIED_NA_FOR_APPLICABLE_DOMAIN", "INVALID_EVIDENCE_LINE", "UNKNOWN_EVIDENCE_TYPE"))
    ]
    if aborting and not recorded_blocker:
        for error in aborting:
            print(f"ABORTED: {error}", file=sys.stderr)
        print("No attempt directory was created. Fix the evidence and run again.", file=sys.stderr)
        return 2

    # 6. Resolve attempt directory and write artifacts
    attempt_num, attempt_dir = get_next_attempt_target(args.audits_dir, args.task_id)

    # Write manifest.json
    manifest_path = attempt_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest_data, indent=2), encoding="utf-8")

    # Write evidence.jsonl
    evidence_path = attempt_dir / "evidence.jsonl"
    with open(evidence_path, "w", encoding="utf-8") as f:
        for rec in evidence_records:
            f.write(json.dumps(rec) + "\n")

    # Write findings.json
    findings_path = attempt_dir / "findings.json"
    findings_path.write_text(json.dumps(findings, indent=2), encoding="utf-8")

    # Render report.md
    report_content = render_report(
        task_id=args.task_id,
        attempt_num=attempt_num,
        verdict=verdict,
        next_status=next_status,
        manifest=manifest_data,
        evidence_records=evidence_records,
        findings=findings,
        security_skill=args.security_skill,
        summary=args.summary,
    )
    report_path = attempt_dir / "report.md"
    report_path.write_text(report_content, encoding="utf-8")

    verdict_record = {
        "schema_version": 1,
        "task_id": args.task_id,
        "attempt": attempt_num,
        "verdict": verdict,
        "resulting_status": next_status,
        "classification": manifest_data.get("classification", ""),
        "audit_depth": manifest_data.get("audit_depth", ""),
        "preflight": preflight_state,
        "accepted_undeclared": list(args.accept_undeclared) if preflight_state in ("PASS", "WARN") else [],
        "statistics": stats,
        "validator_errors": validation_errors,
    }
    (attempt_dir / "verdict.json").write_text(json.dumps(verdict_record, indent=2, ensure_ascii=False), encoding="utf-8")

    result = {
        "task_id": args.task_id,
        "attempt": attempt_num,
        "verdict": verdict,
        "next_status": next_status,
        "attempt_dir": str(attempt_dir),
        "report_path": str(report_path),
        "security_skill": args.security_skill,
        "findings_count": len(findings),
        "statistics": stats,
        "validation_passed": is_valid,
        "preflight": preflight_state,
    }

    print(json.dumps(result, indent=2))
    return 0 if verdict in ["PASS", "PASS_WITH_WARNINGS"] else 1


if __name__ == "__main__":
    sys.exit(main())
