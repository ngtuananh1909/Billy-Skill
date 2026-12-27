#!/usr/bin/env python3
"""Fail-closed audit evidence validator.

Validates manifest, 22-domain coverage ledger, command execution records,
and findings. Rejects faked coverage, empty evidence, placeholders,
unjustified N/A, and scope creep.
"""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from workspace_state import read_evidence_file  # noqa: E402

ALL_22_DOMAINS = [
    "Requirements, Traceability & KB Drift",
    "Business Correctness",
    "Authentication & Sessions",
    "Authorization & RBAC",
    "Input & Output Safety",
    "Evidence & File Handling",
    "Data & Privacy (PII)",
    "AI & Model Security",
    "AI Quality & Governance",
    "RAG & Chatbot Provenance",
    "API & Contract Compatibility",
    "Database & Migrations",
    "Frontend UI States",
    "Accessibility (WCAG 2.1 AA) & UX",
    "Performance & Resilience",
    "Observability & Audit Log",
    "Infrastructure & Containers",
    "CI & Supply Chain",
    "Dependencies & Licenses",
    "Testing Quality",
    "Maintainability & Hygiene",
    "Backup & Recovery",
]

PLACEHOLDER_PATTERNS = [
    re.compile(r"inspected via local commit diff", re.IGNORECASE),
    re.compile(r"no blockers detected", re.IGNORECASE),
    re.compile(r"\[path:lines?\]", re.IGNORECASE),
    re.compile(r"\[notes?\]", re.IGNORECASE),
    re.compile(r"\[todo\]", re.IGNORECASE),
    re.compile(r"\[brief title\]", re.IGNORECASE),
]




# Free-form notes auditors attach to an attempt. `note` and `environment_constraint` carry no verdict weight;
# `gate_integrity_blocker` is read by derive_verdict.py: it never ends in a pass (BLOCKED, unless STALE or INVALID_STATE came first).
NOTE_RECORD_TYPES = frozenset({"note", "environment_constraint", "gate_integrity_blocker"})


def _has_override(reason: str) -> bool:
    """An explicit, non-empty human justification: 'OVERRIDE: <why this domain does not apply>'."""
    match = re.match(r"^\s*OVERRIDE\s*:\s*(.+\S)", reason, re.IGNORECASE)
    return bool(match)


def check_for_placeholders(text: str) -> list[str]:
    violations = []
    for pat in PLACEHOLDER_PATTERNS:
        if pat.search(text):
            violations.append(pat.pattern)
    return violations


def validate_evidence(
    manifest_data: dict,
    evidence_records: list[dict],
    findings_data: list[dict],
    workspace_root: Path | None = None,
) -> tuple[bool, list[str]]:
    errors = []

    # 1. Validate manifest
    if not manifest_data:
        return False, ["Manifest is empty or missing"]

    task_id = manifest_data.get("task_id", "")
    if not re.match(r"^TASK-(?:(?:AD|BUG|HF|CH)-\d{8}-[0-9a-f]{4}|(?:E\d{2}|TEST|[A-Za-z0-9]+)-\d+)$", task_id):
        errors.append(f"Invalid task_id format in manifest: '{task_id}'")

    repos_manifest = manifest_data.get("repositories", {})
    if not repos_manifest:
        errors.append("Manifest specifies zero target repositories")

    # Check live repo status if workspace provided
    if workspace_root:
        for r_name, r_info in repos_manifest.items():
            r_path = workspace_root / r_name
            if not r_path.is_dir():
                errors.append(f"Target repository {r_name} directory does not exist at {r_path}")
                continue

            target_sha = r_info.get("target_sha")
            rev_res = subprocess.run(
                ["git", "-C", str(r_path), "rev-parse", "HEAD"],
                capture_output=True,
                text=True,
                check=False,
            )
            live_sha = rev_res.stdout.strip()
            if live_sha != target_sha:
                errors.append(
                    f"STALE SHA: {r_name} HEAD is {live_sha}, but manifest was frozen at {target_sha}"
                )

            # Check for dirty worktree
            status_res = subprocess.run(
                ["git", "-C", str(r_path), "status", "--porcelain"],
                capture_output=True,
                text=True,
                check=False,
            )
            if status_res.stdout.strip():
                errors.append(f"DIRTY WORKTREE: {r_name} has uncommitted changes")

    # 2. Extract and validate coverage records
    coverage_map = {}
    command_records = []
    for position, rec in enumerate(evidence_records, start=1):
        rec_type = rec.get("type") if isinstance(rec, dict) else None
        if rec_type == "domain_coverage":
            dom = rec.get("domain", "")
            coverage_map[dom] = rec
        elif rec_type == "command_evidence":
            command_records.append(rec)
        elif isinstance(rec_type, str) and rec_type in NOTE_RECORD_TYPES:
            continue  # context for the reader (derive_verdict.py reads only gate_integrity_blocker)
        else:
            # A record the verdict engine would ignore (for example a failed command typed "command") is
            # evidence that is silently lost, so it is rejected instead.
            errors.append(
                f"UNKNOWN_EVIDENCE_TYPE: evidence record {position} has type {rec_type!r}; "
                "expected 'domain_coverage', 'command_evidence' or a note type (" + ", ".join(sorted(NOTE_RECORD_TYPES)) + ")"
            )

    # If coverage ledger is embedded in manifest or provided as a list
    if not coverage_map and "coverage_ledger" in manifest_data:
        for item in manifest_data["coverage_ledger"]:
            dom = item.get("domain", "")
            coverage_map[dom] = item

    # Domains the diff touches (frozen into the manifest by resolve_task_scope.py). Older manifests have none.
    applicable_domains = {
        item["domain"]
        for item in manifest_data.get("domain_applicability", [])
        if isinstance(item, dict) and item.get("applies")
    }

    # Check 22 domains
    for domain in ALL_22_DOMAINS:
        # Match leniently on domain name
        matched_key = None
        for k in coverage_map:
            if k.lower().replace("&", "and") == domain.lower().replace("&", "and") or k in domain or domain in k:
                matched_key = k
                break

        if not matched_key:
            errors.append(f"MISSING_DOMAIN: Required domain '{domain}' not found in coverage ledger")
            continue

        cov = coverage_map[matched_key]
        status = cov.get("status", "").upper()

        if status not in ["COVERED", "N/A", "BLOCKED"]:
            errors.append(f"INVALID_STATUS: Domain '{domain}' has invalid status '{status}' (expected COVERED, N/A, BLOCKED)")

        if status == "UNKNOWN":
            errors.append(f"UNKNOWN_DOMAIN: Domain '{domain}' is marked UNKNOWN (must cause BLOCKED)")

        if status == "COVERED":
            refs = cov.get("evidence_refs", [])
            if not refs:
                errors.append(f"UNPROVEN_COVERAGE: Domain '{domain}' is marked COVERED but has empty evidence_refs")
            for ref in refs:
                ph = check_for_placeholders(ref)
                if ph:
                    errors.append(f"PLACEHOLDER_REJECTED: Domain '{domain}' contains placeholder '{ph}' in evidence: '{ref}'")

        if status == "N/A":
            reason = cov.get("applicability_reason", "").strip()
            if not reason:
                errors.append(f"UNJUSTIFIED_NA: Domain '{domain}' is marked N/A but lacks an applicability_reason")
            ph = check_for_placeholders(reason)
            if ph:
                errors.append(f"PLACEHOLDER_REJECTED: Domain '{domain}' contains placeholder '{ph}' in N/A reason")
            if domain in applicable_domains and not _has_override(reason):
                errors.append(
                    f"UNJUSTIFIED_NA_FOR_APPLICABLE_DOMAIN: Domain '{domain}' is touched by the diff "
                    "(see manifest domain_applicability) but is marked N/A without an 'OVERRIDE: <reason>' justification"
                )

    # 3. Validate command evidence
    target_shas = [
        str(info.get("target_sha", "")).lower()
        for info in repos_manifest.values()
        if isinstance(info, dict) and info.get("target_sha")
    ]
    for cmd in command_records:
        if "exit_code" not in cmd or cmd["exit_code"] is None:
            errors.append(f"COMMAND_MISSING_EXIT_CODE: Command {cmd.get('command_id')} has no exit_code")
        command_id = cmd.get("command_id", "?")
        if not str(cmd.get("command", "")).strip():
            errors.append(f"INVALID_COMMAND_RECORD: Command {command_id} has an empty command")
        recorded_sha = str(cmd.get("commit_sha", "")).strip().lower()
        if not recorded_sha:
            errors.append(f"INVALID_COMMAND_RECORD: Command {command_id} has no commit_sha, so it cannot be tied to the audited commit")
        else:
            if recorded_sha == "unknown_sha" or not re.fullmatch(r"[0-9a-f]{7,40}", recorded_sha):
                errors.append(f"INVALID_COMMAND_RECORD: Command {command_id} has commit_sha '{cmd.get('commit_sha')}', which is not a commit SHA")
            elif target_shas and not any(sha.startswith(recorded_sha) or recorded_sha.startswith(sha) for sha in target_shas):
                errors.append(f"INVALID_COMMAND_RECORD: Command {command_id} ran at {recorded_sha[:12]}, which is not a target SHA of this audit")
        cmd_repo = cmd.get("repository", "")
        if cmd_repo and cmd_repo not in repos_manifest:
            errors.append(f"SCOPE_CREEP_DETECTED: Command executed in repo '{cmd_repo}' which is not in manifest")

    # 4. Validate findings
    for idx, f in enumerate(findings_data):
        fid = f.get("id", f"F-{idx+1}")
        sev = f.get("severity", "").upper()
        if sev not in ["P0", "P1", "P2", "P3"]:
            errors.append(f"INVALID_SEVERITY: Finding {fid} has invalid severity '{sev}' (expected P0, P1, P2, P3)")

        if not f.get("domain"):
            errors.append(f"MISSING_DOMAIN: Finding {fid} has no domain")
        if not f.get("description") and not f.get("summary"):
            errors.append(f"MISSING_DESCRIPTION: Finding {fid} has no description or summary")

        # Scope creep check in findings
        loc = f.get("location", "")
        if ":" in loc:
            repo_part = loc.split(":", 1)[0].strip()
            if repo_part and repo_part not in repos_manifest:
                errors.append(f"SCOPE_CREEP_DETECTED: Finding {fid} references repo '{repo_part}' not in manifest")

    return len(errors) == 0, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True, help="Path to manifest.json")
    parser.add_argument("--evidence", type=Path, default=None, help="Path to evidence.jsonl")
    parser.add_argument("--findings", type=Path, default=None, help="Path to findings.json")
    parser.add_argument("--workspace", type=Path, default=None, help="Workspace root directory to verify live git state")
    args = parser.parse_args()

    manifest_data = {}
    if args.manifest.is_file():
        manifest_data = json.loads(args.manifest.read_text(encoding="utf-8"))

    evidence_records, load_errors = read_evidence_file(args.evidence) if args.evidence and args.evidence.is_file() else ([], [])

    findings_data = []
    if args.findings and args.findings.is_file():
        findings_data = json.loads(args.findings.read_text(encoding="utf-8"))
        if isinstance(findings_data, dict):
            findings_data = findings_data.get("findings", [])

    is_valid, errors = validate_evidence(
        manifest_data=manifest_data,
        evidence_records=evidence_records,
        findings_data=findings_data,
        workspace_root=args.workspace,
    )

    errors = [*load_errors, *errors]
    if load_errors or not is_valid:
        print("EVIDENCE VALIDATION FAILED (Fail-Closed):")
        for err in errors:
            print(f"  - {err}")
        return 1

    print("EVIDENCE VALIDATION PASSED (Fail-Closed checks satisfied).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
