#!/usr/bin/env python3
"""Validate Epic audit evidence artifacts.

Validates that all required files in the attempt directory exist, conform
to the JSON schema contracts, and contain no malformed data.
Fail-closed: returns error if any file is missing or invalid.
"""

import argparse
import json
from pathlib import Path
import re
import sys


def validate_manifest(data: dict) -> list[str]:
    errors = []
    if data.get("schema_version") != 2:
        errors.append(f"manifest.json: schema_version must be 2, got {data.get('schema_version')}")
    epic_id = data.get("epic_id", "")
    if not re.match(r"^E\d{2}$", epic_id):
        errors.append(f"manifest.json: invalid epic_id '{epic_id}' (must match E01, E02...)")
    if not data.get("task_ids"):
        errors.append("manifest.json: task_ids array must not be empty")
    if not data.get("repositories"):
        errors.append("manifest.json: repositories list must not be empty")
    return errors


def validate_ledger(data: dict, manifest_tasks: list[str]) -> list[str]:
    errors = []
    if data.get("schema_version") != 2:
        errors.append(f"task_ledger.json: schema_version must be 2, got {data.get('schema_version')}")
    tasks = data.get("tasks", [])
    if len(tasks) != len(manifest_tasks):
        errors.append(f"task_ledger.json: evaluated tasks count ({len(tasks)}) does not match manifest ({len(manifest_tasks)})")
    ledger_ids = {t.get("task_id") for t in tasks}
    for tid in manifest_tasks:
        if tid not in ledger_ids:
            errors.append(f"task_ledger.json: missing task {tid}")
    return errors


def validate_traceability(data: dict) -> list[str]:
    errors = []
    if data.get("schema_version") != 2:
        errors.append(f"traceability.json: schema_version must be 2, got {data.get('schema_version')}")
    items = data.get("items", [])
    for idx, it in enumerate(items):
        if not it.get("ac_id"):
            errors.append(f"traceability.json item[{idx}]: missing ac_id")
        if it.get("status") not in ("VERIFIED", "PARTIAL", "UNMAPPED"):
            errors.append(f"traceability.json item[{idx}]: invalid status '{it.get('status')}'")
    return errors


def validate_integration_evidence(file_path: Path) -> list[str]:
    errors = []
    if not file_path.is_file():
        errors.append(f"integration_evidence.jsonl missing at {file_path}")
        return errors

    lines = file_path.read_text(encoding="utf-8").splitlines()
    for idx, line in enumerate(lines):
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
            for req in ["timestamp", "command", "exit_code", "passed"]:
                if req not in record:
                    errors.append(f"integration_evidence.jsonl line {idx+1}: missing required field '{req}'")
        except json.JSONDecodeError:
            errors.append(f"integration_evidence.jsonl line {idx+1}: malformed JSON")
    return errors


def validate_findings(data: list) -> list[str]:
    errors = []
    if not isinstance(data, list):
        errors.append("findings.json: root must be an array")
        return errors
    for idx, f in enumerate(data):
        if not isinstance(f, dict):
            errors.append(f"findings.json item[{idx}]: must be an object")
            continue
        if not f.get("id"):
            errors.append(f"findings.json item[{idx}]: missing id")
        if f.get("severity") not in ("P0", "P1", "P2", "P3"):
            errors.append(f"findings.json item[{idx}]: invalid severity '{f.get('severity')}'")
        if not f.get("description"):
            errors.append(f"findings.json item[{idx}]: missing description")
    return errors


def validate_attempt_directory(attempt_dir: Path) -> dict:
    errors = []

    # Check existence
    manifest_p = attempt_dir / "manifest.json"
    ledger_p = attempt_dir / "task_ledger.json"
    trace_p = attempt_dir / "traceability.json"
    evidence_p = attempt_dir / "integration_evidence.jsonl"
    findings_p = attempt_dir / "findings.json"

    manifest_tasks = []
    if not manifest_p.is_file():
        errors.append(f"manifest.json missing in {attempt_dir}")
    else:
        try:
            m_data = json.loads(manifest_p.read_text(encoding="utf-8"))
            errors.extend(validate_manifest(m_data))
            manifest_tasks = m_data.get("task_ids", [])
        except json.JSONDecodeError:
            errors.append("manifest.json: malformed JSON")

    if not ledger_p.is_file():
        errors.append(f"task_ledger.json missing in {attempt_dir}")
    else:
        try:
            l_data = json.loads(ledger_p.read_text(encoding="utf-8"))
            errors.extend(validate_ledger(l_data, manifest_tasks))
        except json.JSONDecodeError:
            errors.append("task_ledger.json: malformed JSON")

    if not trace_p.is_file():
        errors.append(f"traceability.json missing in {attempt_dir}")
    else:
        try:
            t_data = json.loads(trace_p.read_text(encoding="utf-8"))
            errors.extend(validate_traceability(t_data))
        except json.JSONDecodeError:
            errors.append("traceability.json: malformed JSON")

    errors.extend(validate_integration_evidence(evidence_p))

    if not findings_p.is_file():
        errors.append(f"findings.json missing in {attempt_dir}")
    else:
        try:
            f_data = json.loads(findings_p.read_text(encoding="utf-8"))
            errors.extend(validate_findings(f_data))
        except json.JSONDecodeError:
            errors.append("findings.json: malformed JSON")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
    }


def main():
    parser = argparse.ArgumentParser(description="Validate Epic audit evidence directory")
    parser.add_argument("--attempt-dir", required=True, help="Path to attempt directory")

    args = parser.parse_args()
    attempt_dir = Path(args.attempt_dir).resolve()

    res = validate_attempt_directory(attempt_dir)
    if res["valid"]:
        print(f"Evidence validation PASSED for {attempt_dir}")
        sys.exit(0)
    else:
        print(f"Evidence validation FAILED with {len(res['errors'])} errors:", file=sys.stderr)
        for err in res["errors"]:
            print(f"  - {err}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
