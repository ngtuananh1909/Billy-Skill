#!/usr/bin/env python3
"""Resolve Epic scope, inspect repositories, and freeze manifest.json.

Phase 0-1 of /audit-epic:
- Normalizes Epic ID (e.g. e01 -> E01)
- Verifies governing SPEC exists in smart5-docs/specs/SPEC-<EPIC-ID>.md
- Parses all tasks declared under ## <EPIC-ID> in smart5-docs/agent-work/TASKS.md
- Inspects affected git repositories for branch, commit SHA, and cleanliness
- Determines snapshot type (INTEGRATED_MAIN vs FEATURE_BRANCH)
- Emits manifest.json
"""

import argparse
import datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


def compute_sha256(file_path: Path) -> str:
    if not file_path.is_file():
        return ""
    hasher = hashlib.sha256()
    hasher.update(file_path.read_bytes())
    return hasher.hexdigest()


def git_cmd(repo_path: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo_path), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def normalize_epic_id(epic_id_raw: str) -> str:
    raw = epic_id_raw.strip().upper()
    if not raw.startswith("E") and raw.isdigit():
        raw = f"E{int(raw):02d}"
    return raw


def validate_epic_id(epic_id: str) -> bool:
    return bool(re.match(r"^E\d{2}$", epic_id))


def parse_epic_tasks(tasks_file: Path, epic_id: str) -> list[dict]:
    """Parse all tasks under the ## <EPIC-ID> section of TASKS.md."""
    if not tasks_file.is_file():
        return []

    content = tasks_file.read_text(encoding="utf-8")
    lines = content.splitlines()

    in_target_epic = False
    tasks = []

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("## "):
            header = stripped[3:].strip()
            # E.g. "## E01 — Authentication and session"
            if header.startswith(epic_id) or f" {epic_id} " in f" {header} ":
                in_target_epic = True
            else:
                if in_target_epic:
                    break  # Reached next section
            continue

        if not in_target_epic:
            continue

        # Look for table rows: | TASK-E01-001 | ... |
        if f"| TASK-{epic_id}-" in stripped:
            parts = [p.strip() for p in stripped.split("|")]
            parts = [p for p in parts if p]
            if len(parts) >= 7:
                tasks.append(
                    {
                        "task_id": parts[0],
                        "repo_column": parts[1],
                        "description": parts[2],
                        "depends_on": parts[3] if len(parts) > 3 else "",
                        "spec": parts[4] if len(parts) > 4 else "",
                        "gate": parts[5] if len(parts) > 5 else "",
                        "status": parts[6] if len(parts) > 6 else "",
                        "lead": parts[7] if len(parts) > 7 else "",
                        "assignee": parts[8] if len(parts) > 8 else "",
                        "branch": parts[10] if len(parts) > 10 else "",
                        "audit_status": parts[11] if len(parts) > 11 else "",
                    }
                )

    return tasks


def inspect_git_repo(repo_path: Path) -> dict:
    if not repo_path.is_dir() or not (repo_path / ".git").exists():
        return {
            "name": repo_path.name,
            "path": str(repo_path),
            "branch": "unknown",
            "commit_sha": "",
            "clean": False,
            "error": "Not a git repository",
        }

    res_branch = git_cmd(repo_path, "branch", "--show-current")
    branch = res_branch.stdout.strip() or "HEAD"

    res_sha = git_cmd(repo_path, "rev-parse", "HEAD")
    sha = res_sha.stdout.strip()

    res_status = git_cmd(repo_path, "status", "--porcelain")
    is_clean = len(res_status.stdout.strip()) == 0

    return {
        "name": repo_path.name,
        "path": str(repo_path),
        "branch": branch,
        "commit_sha": sha,
        "clean": is_clean,
    }


def resolve_epic_scope(
    workspace_root: Path,
    epic_id_raw: str,
    snapshot_type_override: str | None = None,
    attempt: int = 1,
) -> dict:
    epic_id = normalize_epic_id(epic_id_raw)
    if not validate_epic_id(epic_id):
        return {
            "error": f"Invalid Epic ID format: {epic_id_raw}. Expected format: E01, E02, etc.",
            "error_type": "INVALID_EPIC",
        }

    docs_repo = workspace_root / "smart5-docs"
    spec_file = docs_repo / "specs" / f"SPEC-{epic_id}.md"
    tasks_file = docs_repo / "agent-work" / "TASKS.md"

    if not spec_file.is_file():
        return {
            "error": f"Governing SPEC file not found: {spec_file}",
            "error_type": "INVALID_EPIC",
        }

    tasks = parse_epic_tasks(tasks_file, epic_id)
    if not tasks:
        return {
            "error": f"No tasks found for Epic {epic_id} in {tasks_file}",
            "error_type": "INVALID_EPIC",
        }

    # Inspect primary repositories
    standard_repos = [
        "smart5-backend",
        "smart5-frontend",
        "smart5-gateway",
        "smart5-docs",
    ]
    repo_infos = []
    all_on_main = True

    for rname in standard_repos:
        rpath = workspace_root / rname
        if rpath.is_dir():
            info = inspect_git_repo(rpath)
            # Use relative path if within workspace
            try:
                info["path"] = str(rpath.relative_to(workspace_root))
            except ValueError:
                info["path"] = str(rpath)
            repo_infos.append(info)
            if info["branch"] not in ("main", "master"):
                all_on_main = False

    if snapshot_type_override:
        snapshot_type = snapshot_type_override
    else:
        snapshot_type = "INTEGRATED_MAIN" if all_on_main else "FEATURE_BRANCH"

    spec_sha = compute_sha256(spec_file)

    manifest = {
        "schema_version": 2,
        "epic_id": epic_id,
        "spec_id": f"SPEC-{epic_id}",
        "spec_sha256": spec_sha,
        "title": f"Epic {epic_id}",
        "attempt": attempt,
        "auditor": {
            "name": "AuditEpicEngine",
            "version": "2.0.0",
            "member_id": "Billy",
        },
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "snapshot_type": snapshot_type,
        "repositories": repo_infos,
        "task_ids": [t["task_id"] for t in tasks],
    }

    return manifest


def main():
    parser = argparse.ArgumentParser(description="Resolve Epic audit scope and freeze manifest")
    parser.add_argument("--epic-id", required=True, help="Epic ID, e.g. E01")
    parser.add_argument("--workspace", default=".", help="Workspace root directory")
    parser.add_argument("--snapshot-type", choices=["INTEGRATED_MAIN", "FEATURE_BRANCH"], default=None)
    parser.add_argument("--attempt", type=int, default=1, help="Attempt number")
    parser.add_argument("--output", help="Output path for manifest.json")

    args = parser.parse_args()
    workspace_root = Path(args.workspace).resolve()

    manifest = resolve_epic_scope(
        workspace_root=workspace_root,
        epic_id_raw=args.epic_id,
        snapshot_type_override=args.snapshot_type,
        attempt=args.attempt,
    )

    if "error" in manifest:
        print(f"Error: {manifest['error']}", file=sys.stderr)
        if args.output:
            Path(args.output).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        sys.exit(1)

    output_json = json.dumps(manifest, indent=2)
    if args.output:
        out_p = Path(args.output)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(output_json, encoding="utf-8")
        print(f"Manifest written to {out_p}")
    else:
        print(output_json)


if __name__ == "__main__":
    main()
