#!/usr/bin/env python3
"""Trace Epic Acceptance Criteria to tasks, code files, and automated tests.

Phase 3 of /audit-epic:
- Reads smart5-docs/specs/SPEC-<EPIC-ID>.md
- Extracts all Acceptance Criteria (AC-xxx)
- Maps each criterion to implementing tasks in TASKS.md and audit manifests
- Checks for associated test files and execution records
- Emits traceability.json
"""

import argparse
import json
from pathlib import Path
import re
import sys


def parse_acceptance_criteria(spec_file: Path) -> list[dict]:
    """Extract Acceptance Criteria from SPEC markdown."""
    if not spec_file.is_file():
        return []

    content = spec_file.read_text(encoding="utf-8")
    lines = content.splitlines()

    criteria = []
    # Pattern to match lines like:
    # - **AC-E01-1 (Account Ingestion)**: Uploading a valid CSV...
    # - AC-E00-1: GET /api/v1/...
    # **AC-E01-01**: Description...
    ac_regex = re.compile(
        r"^(?:[-*]\s*)?(?:\*\*)?(AC-(?:E\d{2}-\d+|[A-Za-z0-9_-]+))(?:\s*\((.*?)\))?(?:\*\*)?:?\s*(.*)$"
    )

    in_ac_section = False

    for line in lines:
        stripped = line.strip()

        # Check section headers
        if stripped.lower().startswith(("# acceptance criteria", "## acceptance criteria", "### acceptance criteria")) or \
           "acceptance criteria" in stripped.lower() and stripped.startswith("#"):
            in_ac_section = True
            continue
        elif in_ac_section and stripped.startswith("#"):
            # Exited AC section if next major section begins
            if re.match(r"^#{1,3}\s+\d+\.", stripped) or stripped.startswith("## "):
                in_ac_section = False

        match = ac_regex.match(stripped)
        if match:
            ac_id = match.group(1)
            # Filter out non-criterion AC references (like AC-022 in prose if not a bullet)
            if not stripped.startswith(("-", "*", "**AC-")):
                if not in_ac_section:
                    continue

            name = match.group(2) or ""
            desc = match.group(3) or ""
            full_desc = f"{name}: {desc}" if name and desc else (desc or name)

            # Avoid duplicates
            if not any(c["ac_id"] == ac_id for c in criteria):
                criteria.append(
                    {
                        "ac_id": ac_id,
                        "description": full_desc.strip(),
                    }
                )

    # Fallback: if no ACs matched with strict pattern, search for any "AC-" in the whole file
    if not criteria:
        for line in lines:
            matches = re.findall(r"\b(AC-E\d{2}-\d+)\b", line)
            for m in matches:
                if not any(c["ac_id"] == m for c in criteria):
                    criteria.append({"ac_id": m, "description": line.strip()})

    return criteria


def discover_task_tests(
    workspace_root: Path,
    task_id: str,
) -> list[str]:
    """Find test files associated with a task from audit directory or codebase."""
    tests = []
    audits_dir = workspace_root / "smart5-docs" / "agent-work" / "audits" / task_id

    # Check attempt manifests and evidence
    if audits_dir.is_dir():
        for attempt_dir in audits_dir.glob("attempt-*"):
            manifest_file = attempt_dir / "manifest.json"
            if manifest_file.is_file():
                try:
                    data = json.loads(manifest_file.read_text(encoding="utf-8"))
                    repos = data.get("repositories", {})
                    repo_list = list(repos.values()) if isinstance(repos, dict) else (repos if isinstance(repos, list) else [])
                    for repo in repo_list:
                        if isinstance(repo, dict):
                            for f in repo.get("changed_files", []):
                                if "test" in f.lower() or f.endswith("_test.py") or f.endswith(".test.ts"):
                                    tests.append(f)
                    for f in data.get("changed_files", []):
                        if "test" in f.lower() or f.endswith("_test.py") or f.endswith(".test.ts"):
                            tests.append(f)
                    cone_tests = data.get("dependency_cone", {}).get("tests", [])
                    if isinstance(cone_tests, list):
                        tests.extend(cone_tests)
                except Exception:
                    pass

            evidence_file = attempt_dir / "evidence.jsonl"
            if evidence_file.is_file():
                try:
                    for line in evidence_file.read_text(encoding="utf-8").splitlines():
                        if not line.strip():
                            continue
                        ev = json.loads(line)
                        for ref in ev.get("evidence_refs", []):
                            if "test" in ref.lower() or ref.endswith("_test.py") or ref.endswith(".test.ts"):
                                tests.append(ref)
                except Exception:
                    pass

    return sorted(list(set(tests)))


def trace_requirements(
    workspace_root: Path,
    manifest: dict,
    ledger: dict | None = None,
) -> dict:
    epic_id = manifest.get("epic_id", "")
    docs_dir = workspace_root / "smart5-docs"
    spec_file = docs_dir / "specs" / f"SPEC-{epic_id}.md"

    criteria = parse_acceptance_criteria(spec_file)
    task_ids = manifest.get("task_ids", [])

    # Map tasks to ACs
    items = []
    verified_count = 0
    partial_count = 0
    unmapped_count = 0

    # Build map of task -> tests
    task_test_map = {}
    for tid in task_ids:
        task_test_map[tid] = discover_task_tests(workspace_root, tid)

    spec_content = spec_file.read_text(encoding="utf-8") if spec_file.is_file() else ""

    # Also parse authoritative TRACEABILITY.md if present
    traceability_file = docs_dir / "agent-work" / "TRACEABILITY.md"
    tr_map: dict[str, list[str]] = {}
    if traceability_file.is_file():
        for line in traceability_file.read_text(encoding="utf-8").splitlines():
            if "|" in line and "AC-" in line and "TASK-" in line:
                parts = [p.strip() for p in line.split("|")]
                parts = [p for p in parts if p]
                ac_match = [p for p in parts if p.startswith("AC-")]
                task_match = [p for p in parts if p.startswith("TASK-")]
                if ac_match and task_match:
                    for tm in task_match:
                        tr_map.setdefault(ac_match[0], []).append(tm)

    for c in criteria:
        ac_id = c["ac_id"]
        # Find which tasks mention or implement this AC
        implementing_tasks = []
        if ac_id in tr_map:
            for tm in tr_map[ac_id]:
                if tm in task_ids and tm not in implementing_tasks:
                    implementing_tasks.append(tm)

        if not implementing_tasks:
            for tid in task_ids:
                if re.search(rf"\b{re.escape(ac_id)}\b", spec_content):
                    # Look for co-occurrence in lines or tables
                    for line in spec_content.splitlines():
                        if ac_id in line and tid in line and tid not in implementing_tasks:
                            implementing_tasks.append(tid)

        if not implementing_tasks and task_ids:
            # Check if AC number loosely correlates to task number (e.g. AC-E01-1 -> TASK-E01-001 or TASK-E01-002)
            match_num = re.search(r"-(\d+)$", ac_id)
            if match_num:
                num = int(match_num.group(1))
                candidate_task = f"TASK-{epic_id}-{num:03d}"
                if candidate_task in task_ids:
                    implementing_tasks.append(candidate_task)

        # Collect code and test files
        test_cases = []
        for tid in implementing_tasks:
            test_cases.extend(task_test_map.get(tid, []))

        # Check for matching test files directly in test directories
        if not test_cases:
            backend_tests = workspace_root / "smart5-backend" / "tests"
            if backend_tests.is_dir():
                for tp in backend_tests.glob(f"*{epic_id.lower()}*.py"):
                    test_cases.append(str(tp.relative_to(workspace_root)))

        # Determine status
        if implementing_tasks and test_cases:
            status = "VERIFIED"
            verified_count += 1
        elif implementing_tasks:
            status = "PARTIAL"
            partial_count += 1
        else:
            status = "UNMAPPED"
            unmapped_count += 1

        items.append(
            {
                "ac_id": ac_id,
                "description": c["description"],
                "implementing_tasks": implementing_tasks,
                "test_cases": sorted(list(set(test_cases))),
                "status": status,
            }
        )

    return {
        "schema_version": 2,
        "epic_id": epic_id,
        "total_criteria": len(items),
        "verified_criteria": verified_count,
        "partial_criteria": partial_count,
        "unmapped_criteria": unmapped_count,
        "items": items,
    }


def main():
    parser = argparse.ArgumentParser(description="Trace Epic Acceptance Criteria")
    parser.add_argument("--manifest", required=True, help="Path to manifest.json")
    parser.add_argument("--workspace", default=".", help="Workspace root directory")
    parser.add_argument("--ledger", help="Optional path to task_ledger.json")
    parser.add_argument("--output", help="Output path for traceability.json")

    args = parser.parse_args()
    manifest_p = Path(args.manifest).resolve()
    workspace_root = Path(args.workspace).resolve()

    if not manifest_p.is_file():
        print(f"Error: manifest file not found: {manifest_p}", file=sys.stderr)
        sys.exit(1)

    manifest = json.loads(manifest_p.read_text(encoding="utf-8"))
    ledger = None
    if args.ledger and Path(args.ledger).is_file():
        ledger = json.loads(Path(args.ledger).read_text(encoding="utf-8"))

    trace = trace_requirements(workspace_root=workspace_root, manifest=manifest, ledger=ledger)

    output_json = json.dumps(trace, indent=2)
    if args.output:
        out_p = Path(args.output)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(output_json, encoding="utf-8")
        print(f"Traceability written to {out_p}")
    else:
        print(output_json)


if __name__ == "__main__":
    main()
