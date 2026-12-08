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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from workspace_state import load_project_config  # noqa: E402


AC_ID_RE = re.compile(r"\b(AC-[A-Z0-9]+(?:-[A-Z0-9]+)*)\b")
AC_EXACT_RE = re.compile(r"^AC-[A-Z0-9]+(?:-[A-Z0-9]+)*$")
TASK_ID_RE = re.compile(r"\b(TASK-[A-Z0-9-]+)\b")
BULLET_OR_BOLD_AC_RE = re.compile(
    r"^(?:[-*]\s+\*{0,2}|\*\*)(AC-[A-Z0-9]+(?:-[A-Z0-9]+)*)(?:\s*\((.*?)\))?(?:\*\*)?(?::|\s|$)\s*(.*)$"
)


def _split_md_row(line: str) -> list[str]:
    parts = line.strip().split("|")
    if parts and parts[0] == "":
        parts = parts[1:]
    if parts and parts[-1] == "":
        parts = parts[:-1]
    return [p.strip() for p in parts]


def parse_acceptance_criteria(spec_file: Path) -> list[dict]:
    """Extract Acceptance Criteria from SPEC markdown (tables, Linked AC row, or bullet/bold lines)."""
    if not spec_file.is_file():
        return []

    content = spec_file.read_text(encoding="utf-8")
    criteria: list[dict] = []
    by_id: dict[str, dict] = {}

    def _upsert(ac_id: str, desc: str, prefer_replace: bool = False) -> None:
        cleaned_desc = desc.strip()
        if ac_id in by_id:
            if prefer_replace and cleaned_desc:
                by_id[ac_id]["description"] = cleaned_desc
            return
        entry = {"ac_id": ac_id, "description": cleaned_desc}
        by_id[ac_id] = entry
        criteria.append(entry)

    for line in content.splitlines():
        stripped = line.strip()
        if not stripped:
            continue

        if stripped.startswith("|"):
            cells = _split_md_row(stripped)
            if not cells:
                continue
            first_clean = cells[0].replace("*", "").replace("`", "").strip()
            if first_clean.lower() == "linked acceptance criteria":
                rest = " | ".join(cells[1:]).strip()
                for ac_id in AC_ID_RE.findall(rest):
                    _upsert(ac_id, rest)
            elif AC_EXACT_RE.match(first_clean):
                desc = cells[1] if len(cells) > 1 else ""
                _upsert(first_clean, desc, prefer_replace=True)
            continue

        match = BULLET_OR_BOLD_AC_RE.match(stripped)
        if match:
            ac_id = match.group(1)
            name = match.group(2) or ""
            desc = match.group(3) or ""
            full_desc = f"{name}: {desc}" if name and desc else (desc or name)
            _upsert(ac_id, full_desc)

    return criteria


def parse_traceability_table(traceability_file: Path) -> dict[str, list[str]]:
    """Parse TRACEABILITY.md tables using their AC and Task header columns."""
    tr_map: dict[str, list[str]] = {}
    if not traceability_file.is_file():
        return tr_map

    ac_col: int | None = None
    task_col: int | None = None

    for line in traceability_file.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            ac_col = None
            task_col = None
            continue

        cells = _split_md_row(stripped)
        if not cells:
            continue

        # Separator row like |---|---|
        if all(re.fullmatch(r":?-{2,}:?", c.replace(" ", "")) for c in cells if c):
            continue

        headers = [c.replace("*", "").replace("`", "").strip() for c in cells]
        if "AC" in headers and "Task" in headers:
            ac_col = headers.index("AC")
            task_col = headers.index("Task")
            continue

        if ac_col is None or task_col is None:
            continue
        if ac_col >= len(cells) or task_col >= len(cells):
            continue

        ac_ids = AC_ID_RE.findall(cells[ac_col])
        task_ids = TASK_ID_RE.findall(cells[task_col])
        if ac_ids and task_ids:
            for ac_id in ac_ids:
                bucket = tr_map.setdefault(ac_id, [])
                for tid in task_ids:
                    if tid not in bucket:
                        bucket.append(tid)

    return tr_map


def discover_task_tests(
    workspace_root: Path,
    task_id: str,
) -> list[str]:
    """Find test files associated with a task from audit directory or codebase."""
    tests = []
    cfg = load_project_config(workspace_root)
    docs_dir = cfg.docs_path(workspace_root) if cfg.source != "missing" else (workspace_root / "smart5-docs")
    audits_dir = docs_dir / "agent-work" / "audits" / task_id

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
    cfg = load_project_config(workspace_root)
    docs_dir = cfg.docs_path(workspace_root) if cfg.source != "missing" else (workspace_root / "smart5-docs")
    docs_rel = cfg.docs_root if cfg.source != "missing" and cfg.docs_root else "smart5-docs"
    task_ids = manifest.get("task_ids", [])

    spec_entries = manifest.get("spec_files") or [
        {"spec_id": f"SPEC-{epic_id}", "path": f"{docs_rel}/specs/SPEC-{epic_id}.md"}
    ]

    criteria: list[dict] = []
    seen_ac_ids: set[str] = set()
    sources: dict[str, int] = {}

    for entry in spec_entries:
        sid = entry.get("spec_id", "")
        raw_path = Path(entry.get("path", ""))
        sp = raw_path if raw_path.is_absolute() else (workspace_root / raw_path)
        parsed = parse_acceptance_criteria(sp)
        added_for_spec = 0
        for c in parsed:
            if c["ac_id"] not in seen_ac_ids:
                seen_ac_ids.add(c["ac_id"])
                criteria.append({**c, "spec_id": sid})
                added_for_spec += 1
        sources[sid] = added_for_spec

    # Build map of task -> tests
    task_test_map = {tid: discover_task_tests(workspace_root, tid) for tid in task_ids}

    # Parse authoritative TRACEABILITY.md using AC and Task header columns
    traceability_file = docs_dir / "agent-work" / "TRACEABILITY.md"
    tr_map = parse_traceability_table(traceability_file)

    # Map spec_id -> task_ids whose Spec cell names that spec
    task_specs: dict[str, list[str]] = manifest.get("task_specs", {})
    spec_to_tasks: dict[str, list[str]] = {}
    for tid in task_ids:
        for sid in task_specs.get(tid, []):
            spec_to_tasks.setdefault(sid, []).append(tid)

    items = []
    verified_count = 0
    partial_count = 0
    unmapped_count = 0

    for c in criteria:
        ac_id = c["ac_id"]
        spec_id = c.get("spec_id", "")

        implementing_tasks: list[str] = []
        for tm in tr_map.get(ac_id, []):
            if tm in task_ids and tm not in implementing_tasks:
                implementing_tasks.append(tm)

        if not implementing_tasks:
            for tid in spec_to_tasks.get(spec_id, []):
                if tid not in implementing_tasks:
                    implementing_tasks.append(tid)

        # Collect test files from implementing tasks
        test_cases = []
        for tid in implementing_tasks:
            test_cases.extend(task_test_map.get(tid, []))

        # Check for matching test files directly in test directories
        if not test_cases:
            candidate_repos = [
                r.path for r in cfg.repositories if r.role not in ("docs", "kb")
            ] if cfg.source in ("team_yaml", "on_disk_ba") else ["smart5-backend", "smart5-AI"]
            for repo in candidate_repos:
                repo_base = workspace_root if repo in ("", ".") else (workspace_root / repo)
                repo_tests = repo_base / "tests"
                if repo_tests.is_dir():
                    for tp in sorted(repo_tests.glob(f"*{epic_id.lower()}*.py")):
                        test_cases.append(str(tp.relative_to(workspace_root)))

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
                "spec_id": spec_id,
                "description": c["description"],
                "implementing_tasks": implementing_tasks,
                "test_cases": sorted(list(set(test_cases))),
                "status": status,
            }
        )

    return {
        "schema_version": 2,
        "epic_id": epic_id,
        "sources": sources,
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
