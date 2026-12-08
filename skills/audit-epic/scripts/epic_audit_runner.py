#!/usr/bin/env python3
"""Unified CLI Orchestrator for /audit-epic <EPIC-ID>.

Coordinates Phases 0-7:
- Phase 0: Input validation & eligibility
- Phase 1: Freeze scope manifest (manifest.json)
- Phase 2: Verify task audit ledger (task_ledger.json)
- Phase 3: Trace acceptance criteria (traceability.json)
- Phase 4: Cross-repo integration checks (integration_evidence.jsonl)
- Phase 5 & 6: Craftsmanship evaluation & verdict derivation (verdict.json, findings.json)
- Phase 7: Immutable report rendering (report.md) & proposal
"""

import argparse
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from workspace_state import load_project_config  # noqa: E402

# Import modular helper functions
from resolve_epic_scope import resolve_epic_scope, normalize_epic_id, validate_epic_id
from verify_task_ledger import verify_task_ledger
from trace_epic_requirements import trace_requirements
from run_integration_checks import resolve_attribution_since, run_all_integration_checks
from validate_epic_evidence import (
    validate_attempt_directory,
    validate_craftsmanship,
    validate_findings,
)
from derive_epic_verdict import derive_epic_verdict
from render_epic_report import render_report_markdown


def get_next_attempt_dir(epic_audits_dir: Path) -> tuple[int, Path]:
    existing_attempts = []
    if epic_audits_dir.is_dir():
        for d in epic_audits_dir.iterdir():
            if d.is_dir() and d.name.startswith("attempt-"):
                match = re.search(r"attempt-(\d+)", d.name)
                if match:
                    existing_attempts.append(int(match.group(1)))

    next_num = max(existing_attempts, default=0) + 1
    attempt_dir = epic_audits_dir / f"attempt-{next_num:03d}"
    return next_num, attempt_dir


def _load_and_validate_inputs(
    epic_id: str,
    craftsmanship_path: Path | None,
    findings_path: Path | None,
) -> tuple[list[dict], dict | None, list[str]]:
    errors: list[str] = []
    base_findings: list[dict] = []
    craftsmanship: dict | None = None

    if findings_path is not None:
        if not findings_path.is_file():
            errors.append(f"Findings file not found: {findings_path}")
        else:
            try:
                loaded_f = json.loads(findings_path.read_text(encoding="utf-8"))
                f_errs = validate_findings(loaded_f)
                if f_errs:
                    errors.extend(f_errs)
                else:
                    base_findings = loaded_f
            except (OSError, json.JSONDecodeError) as exc:
                errors.append(f"Invalid findings JSON: {exc}")

    if craftsmanship_path is not None:
        if not craftsmanship_path.is_file():
            errors.append(f"Craftsmanship file not found: {craftsmanship_path}")
        else:
            try:
                loaded_c = json.loads(craftsmanship_path.read_text(encoding="utf-8"))
                c_errs = validate_craftsmanship(loaded_c, base_findings, expected_epic_id=epic_id)
                if c_errs:
                    errors.extend(c_errs)
                else:
                    craftsmanship = loaded_c
            except (OSError, json.JSONDecodeError) as exc:
                errors.append(f"Invalid craftsmanship JSON: {exc}")

    return base_findings, craftsmanship, errors


def build_summary(
    epic_id: str,
    manifest: dict,
    attempt_num: int,
    verdict_data: dict,
    ledger: dict,
    traceability: dict,
    integration_results: list[dict],
    attribution_since: str | None,
    attempt_dir: Path | None = None,
    dry_run: bool = False,
) -> dict:
    findings = verdict_data.get("findings", [])
    summary = {
        "epic_id": epic_id,
        "spec_id": manifest.get("spec_id"),
        "attempt": attempt_num,
        "snapshot_type": manifest.get("snapshot_type"),
        "verdict": verdict_data.get("verdict"),
        "proposed_status": verdict_data.get("proposed_status"),
        "rationale": verdict_data.get("rationale"),
        "tasks_summary": ledger.get("tasks_summary"),
        "ancestry_summary": ledger.get("ancestry_summary"),
        "traceability_summary": {
            "total": traceability.get("total_criteria"),
            "verified": traceability.get("verified_criteria"),
            "partial": traceability.get("partial_criteria"),
            "unmapped": traceability.get("unmapped_criteria"),
            "sources": traceability.get("sources", {}),
        },
        "integration_summary": [
            {
                "check_id": r.get("check_id", ""),
                "status": r.get("status", "PASS" if r.get("passed") else "FAIL"),
                "exit_code": r.get("exit_code"),
            }
            for r in integration_results
        ],
        "attribution_since": attribution_since,
        "findings_count": {
            "P0": sum(1 for f in findings if f.get("severity") == "P0"),
            "P1": sum(1 for f in findings if f.get("severity") == "P1"),
            "P2": sum(1 for f in findings if f.get("severity") == "P2"),
            "P3": sum(1 for f in findings if f.get("severity") == "P3"),
        },
        "authority_rule": verdict_data.get("authority_rule"),
    }
    if attempt_dir is not None:
        summary["attempt_dir"] = str(attempt_dir)
    if dry_run:
        summary["dry_run"] = True
    return summary


def run_epic_audit(
    epic_id_raw: str,
    workspace_root: Path,
    snapshot_type_override: str | None = None,
    dry_run: bool = False,
    craftsmanship_path: Path | None = None,
    findings_path: Path | None = None,
    skip_gates: bool = False,
    since: str | None = None,
) -> dict:
    epic_id = normalize_epic_id(epic_id_raw)
    if not validate_epic_id(epic_id):
        return {
            "verdict": "INVALID_EPIC",
            "proposed_status": "INVALID_EPIC",
            "rationale": f"Invalid Epic ID format: {epic_id_raw}. Must match E01, E02...",
            "epic_id": epic_id_raw,
        }

    base_findings, craftsmanship, input_errors = _load_and_validate_inputs(
        epic_id=epic_id,
        craftsmanship_path=craftsmanship_path,
        findings_path=findings_path,
    )
    if input_errors:
        return {
            "verdict": "BLOCKED",
            "proposed_status": "BLOCKED",
            "rationale": f"Invalid input(s): {'; '.join(input_errors)}",
            "epic_id": epic_id,
        }

    cfg = load_project_config(workspace_root)
    if cfg.source == "missing":
        return {
            "verdict": "BLOCKED",
            "proposed_status": "MISSING_TEAM_CONFIG",
            "rationale": "No .agent/team.yaml or task ledger found. Scan workspace, ask user, and create .agent/team.yaml.",
            "epic_id": epic_id,
        }
    docs_dir = cfg.docs_path(workspace_root)
    epic_audits_dir = docs_dir / "agent-work" / "epic-audits" / epic_id

    attempt_num, attempt_dir = get_next_attempt_dir(epic_audits_dir)

    # Phase 1: Resolve scope and manifest
    manifest = resolve_epic_scope(
        workspace_root=workspace_root,
        epic_id_raw=epic_id,
        snapshot_type_override=snapshot_type_override,
        attempt=attempt_num,
    )

    if "error" in manifest:
        return {
            "verdict": manifest.get("error_type", "INVALID_EPIC"),
            "proposed_status": manifest.get("error_type", "INVALID_EPIC"),
            "rationale": manifest["error"],
            "epic_id": epic_id,
        }

    # Phase 2: Verify task ledger
    ledger = verify_task_ledger(workspace_root=workspace_root, manifest=manifest)

    # Phase 3: Trace requirements
    traceability = trace_requirements(workspace_root=workspace_root, manifest=manifest, ledger=ledger)

    # Phase 4: Cross-repo integration checks
    attribution_since = resolve_attribution_since(
        workspace_root=workspace_root,
        task_ids=manifest.get("task_ids", []),
        override_since=since,
    )
    integration_results = run_all_integration_checks(
        workspace_root=workspace_root,
        manifest=manifest,
        skip_gates=skip_gates,
        since=attribution_since,
    )

    # Phase 5 & 6: Derive verdict and findings
    verdict_data = derive_epic_verdict(
        manifest=manifest,
        ledger=ledger,
        traceability=traceability,
        integration_evidence=integration_results,
        base_findings=base_findings,
        craftsmanship=craftsmanship,
    )

    findings = verdict_data.get("findings", [])

    # If dry run, do not write to disk
    if dry_run:
        return build_summary(
            epic_id=epic_id,
            manifest=manifest,
            attempt_num=attempt_num,
            verdict_data=verdict_data,
            ledger=ledger,
            traceability=traceability,
            integration_results=integration_results,
            attribution_since=attribution_since,
            dry_run=True,
        )

    # Write attempt directory (never reuse an existing directory)
    attempt_dir.parent.mkdir(parents=True, exist_ok=True)
    attempt_dir.mkdir(exist_ok=False)

    manifest_file = attempt_dir / "manifest.json"
    ledger_file = attempt_dir / "task_ledger.json"
    trace_file = attempt_dir / "traceability.json"
    evidence_file = attempt_dir / "integration_evidence.jsonl"
    findings_file = attempt_dir / "findings.json"
    verdict_file = attempt_dir / "verdict.json"
    report_file = attempt_dir / "report.md"

    manifest_file.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    ledger_file.write_text(json.dumps(ledger, indent=2), encoding="utf-8")
    trace_file.write_text(json.dumps(traceability, indent=2), encoding="utf-8")

    with evidence_file.open("w", encoding="utf-8") as f:
        for r in integration_results:
            f.write(json.dumps(r) + "\n")

    findings_file.write_text(json.dumps(findings, indent=2), encoding="utf-8")
    verdict_file.write_text(json.dumps(verdict_data, indent=2), encoding="utf-8")
    if craftsmanship is not None:
        (attempt_dir / "craftsmanship.json").write_text(json.dumps(craftsmanship, indent=2), encoding="utf-8")

    # Validate evidence bundle
    val_res = validate_attempt_directory(attempt_dir)
    if not val_res["valid"]:
        print(f"Warning: Evidence validation issues in {attempt_dir}:", file=sys.stderr)
        for err in val_res["errors"]:
            print(f"  - {err}", file=sys.stderr)

    # Phase 7: Render markdown report
    report_md = render_report_markdown(
        manifest=manifest,
        ledger=ledger,
        traceability=traceability,
        integration_evidence=integration_results,
        verdict_data=verdict_data,
        craftsmanship=craftsmanship,
    )
    report_file.write_text(report_md, encoding="utf-8")

    return build_summary(
        epic_id=epic_id,
        manifest=manifest,
        attempt_num=attempt_num,
        verdict_data=verdict_data,
        ledger=ledger,
        traceability=traceability,
        integration_results=integration_results,
        attribution_since=attribution_since,
        attempt_dir=attempt_dir,
        dry_run=False,
    )


def print_cli_summary(res: dict):
    print("=" * 60)
    print(f" SMART5 EPIC AUDIT: {res.get('epic_id')} — Attempt {res.get('attempt')}")
    print("=" * 60)
    print(f"  Snapshot Type:    {res.get('snapshot_type')}")
    print(f"  Verdict:          {res.get('verdict')}")
    print(f"  Proposed Status:  {res.get('proposed_status')}")
    print("-" * 60)
    ts = res.get("tasks_summary", {})
    print(f"  Tasks:            {ts.get('completed', 0)}/{ts.get('total', 0)} completed (v2: {ts.get('v2_audited', 0)}, legacy: {ts.get('legacy_v1', 0)}, inc: {ts.get('incomplete', 0)})")
    tr = res.get("traceability_summary", {})
    print(f"  Traceability:     {tr.get('verified', 0)}/{tr.get('total', 0)} ACs verified (unmapped: {tr.get('unmapped', 0)})")
    fc = res.get("findings_count", {})
    print(f"  Findings:         P0: {fc.get('P0', 0)} | P1: {fc.get('P1', 0)} | P2: {fc.get('P2', 0)} | P3: {fc.get('P3', 0)}")
    print("-" * 60)
    print(f"  Rationale: {res.get('rationale')}")
    print("-" * 60)
    if res.get("attempt_dir"):
        print(f"  Audit Report: {res.get('attempt_dir')}/report.md")
    print(f"  Authority Notice: {res.get('authority_rule')}")
    print("=" * 60)


def main():
    parser = argparse.ArgumentParser(description="Audit Epic orchestrator (/audit-epic)")
    parser.add_argument("epic_id", help="Epic ID, e.g. E01, E00")
    parser.add_argument("--workspace", default=".", help="Workspace root directory")
    parser.add_argument("--snapshot-type", choices=["INTEGRATED_MAIN", "FEATURE_BRANCH"], default=None)
    parser.add_argument("--craftsmanship", help="Path to 8-axis craftsmanship JSON input")
    parser.add_argument("--findings", help="Path to epic findings JSON array")
    parser.add_argument("--skip-gates", action="store_true", help="Record Phase 4 gates as NOT_RUN (verdict BLOCKED)")
    parser.add_argument("--since", help="Override H1 attribution scan start date (YYYY-MM-DD)")
    parser.add_argument("--dry-run", action="store_true", help="Run without writing report files")
    parser.add_argument("--json", action="store_true", help="Output raw JSON to stdout")

    args = parser.parse_args()
    workspace_root = Path(args.workspace).resolve()
    craftsmanship_path = Path(args.craftsmanship).resolve() if args.craftsmanship else None
    findings_path = Path(args.findings).resolve() if args.findings else None

    res = run_epic_audit(
        epic_id_raw=args.epic_id,
        workspace_root=workspace_root,
        snapshot_type_override=args.snapshot_type,
        dry_run=args.dry_run,
        craftsmanship_path=craftsmanship_path,
        findings_path=findings_path,
        skip_gates=args.skip_gates,
        since=args.since,
    )

    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print_cli_summary(res)

    # Return 0 for any valid audit evaluation, 1 for fatal errors
    if res.get("verdict") in ("INVALID_EPIC", "BLOCKED"):
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
