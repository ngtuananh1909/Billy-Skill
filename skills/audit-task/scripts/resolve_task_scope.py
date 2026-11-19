#!/usr/bin/env python3
"""Resolve task scope, check workspace eligibility, and freeze audit manifest.

Validates task ID, checks status in TASKS.md, inspects affected repositories,
verifies clean worktrees, resolves base and target SHAs, and writes manifest.json.
"""

import argparse
import datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess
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


def parse_tasks_ledger(tasks_file: Path, task_id: str) -> dict:
    if not tasks_file.is_file():
        return {}
    content = tasks_file.read_text(encoding="utf-8")
    for line in content.splitlines():
        if f"| {task_id} |" in line or f"|{task_id}|" in line:
            parts = [p.strip() for p in line.split("|")]
            # Table format: | Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
            # parts has leading and trailing empty strings
            parts = [p for p in parts if p]
            if len(parts) >= 7:
                return {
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
    return {}


def resolve_scope(workspace_root: Path, task_id: str) -> dict:
    ineligibility_reasons = []
    docs_root = workspace_root / "smart5-docs"
    tasks_file = docs_root / "agent-work" / "TASKS.md"
    task_info = parse_tasks_ledger(tasks_file, task_id)

    if not task_info:
        ineligibility_reasons.append(f"Task {task_id} not found in {tasks_file}")

    task_status = normalize_status(task_info.get("status", ""))
    if task_status and task_status != "IMPLEMENTED_AWAITING_AUDIT":
        ineligibility_reasons.append(
            f"Task status is '{task_status}', expected 'IMPLEMENTED_AWAITING_AUDIT'"
        )

    # Resolve SPEC and Plan
    spec_name = task_info.get("spec", "")
    if spec_name and not spec_name.endswith(".md"):
        spec_name = f"{spec_name}.md"
    spec_path = docs_root / "specs" / spec_name if spec_name else None
    spec_sha256 = compute_sha256(spec_path) if spec_path and spec_path.is_file() else ""
    if not spec_sha256 and spec_name:
        ineligibility_reasons.append(f"SPEC file missing or empty: specs/{spec_name}")

    plan_path = docs_root / "agent-work" / "plans" / f"{task_id}.md"
    plan_sha256 = compute_sha256(plan_path)
    if not plan_sha256:
        ineligibility_reasons.append(f"Implementation plan missing: agent-work/plans/{task_id}.md")

    # Determine affected repositories
    repo_col = task_info.get("repo_column", "").lower()
    target_repo_names = []
    if "backend" in repo_col:
        target_repo_names.append("smart5-backend")
    if "frontend" in repo_col:
        target_repo_names.append("smart5-frontend")
    if "gateway" in repo_col:
        target_repo_names.append("smart5-gateway")
    if "docs" in repo_col or "primary repo" in repo_col or not target_repo_names:
        target_repo_names.append("smart5-docs")
    if "all" in repo_col:
        target_repo_names = ["smart5-backend", "smart5-frontend", "smart5-gateway", "smart5-docs"]

    # Also include smart5-docs if docs are tracked/modified
    if "smart5-docs" not in target_repo_names:
        target_repo_names.append("smart5-docs")

    repos_manifest = {}
    all_changed_files = []

    for r_name in target_repo_names:
        r_path = workspace_root / r_name
        if not r_path.is_dir() or not (r_path / ".git").is_dir():
            ineligibility_reasons.append(f"Repository {r_name} not found or not a git repo at {r_path}")
            continue

        # Check working tree cleanliness
        status_res = git_cmd(r_path, "status", "--porcelain")
        dirty = bool(status_res.stdout.strip())
        if dirty:
            ineligibility_reasons.append(f"Repository {r_name} has uncommitted changes (dirty worktree)")

        branch_res = git_cmd(r_path, "branch", "--show-current")
        branch = branch_res.stdout.strip()

        head_res = git_cmd(r_path, "rev-parse", "HEAD")
        target_sha = head_res.stdout.strip()
        if not target_sha:
            ineligibility_reasons.append(f"Failed to resolve target HEAD SHA for {r_name}")

        # Base SHA: merge base with origin/main or main
        base_res = git_cmd(r_path, "merge-base", "origin/main", "HEAD")
        if base_res.returncode != 0:
            base_res = git_cmd(r_path, "merge-base", "main", "HEAD")
        base_sha = base_res.stdout.strip() or target_sha

        # List changed files between base and target
        diff_files_res = git_cmd(r_path, "diff", "--name-status", f"{base_sha}..{target_sha}" if base_sha != target_sha else "HEAD~1..HEAD")
        changed = []
        if diff_files_res.returncode == 0 and diff_files_res.stdout.strip():
            for line in diff_files_res.stdout.splitlines():
                parts = line.strip().split(maxsplit=1)
                if len(parts) == 2:
                    change_type, f_rel = parts
                    changed.append({"repository": r_name, "path": f_rel, "change_type": change_type})
                    all_changed_files.append({"repository": r_name, "path": f_rel, "change_type": change_type})

        # Commits on branch
        log_res = git_cmd(r_path, "log", "--oneline", f"{base_sha}..{target_sha}" if base_sha != target_sha else "-n", "1")
        commits = [c.strip() for c in log_res.stdout.splitlines() if c.strip()]

        repos_manifest[r_name] = {
            "path": f"../{r_name}",
            "branch": branch,
            "base_sha": base_sha,
            "target_sha": target_sha,
            "dirty": dirty,
            "commits": commits,
            "changed_files_count": len(changed),
        }

    now_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    manifest = {
        "$schema": "https://smart5.ethostech.edu.vn/schemas/audit-manifest.schema.json",
        "schema_version": 2,
        "task_id": task_id,
        "spec_id": task_info.get("spec", ""),
        "spec_sha256": spec_sha256,
        "plan_path": str(plan_path.relative_to(workspace_root)) if plan_path and plan_path.is_file() else f"smart5-docs/agent-work/plans/{task_id}.md",
        "plan_sha256": plan_sha256,
        "audit_started_at": now_utc,
        "is_eligible": len(ineligibility_reasons) == 0,
        "ineligibility_reasons": ineligibility_reasons,
        "repositories": repos_manifest,
        "changed_files": all_changed_files,
        "dependency_cone": {
            "callers": [],
            "consumers": [],
            "schemas": [],
            "migrations": [],
            "tests": [],
            "contracts": [],
        },
    }

    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-id", required=True, help="Task ID (e.g. TASK-E01-002)")
    parser.add_argument("--workspace", type=Path, default=Path("."), help="Workspace root directory")
    parser.add_argument("--output", type=Path, default=None, help="Output manifest.json path")
    args = parser.parse_args()

    workspace_root = args.workspace.resolve()
    manifest = resolve_scope(workspace_root, args.task_id)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"Manifest written to {args.output}")

    print(json.dumps(manifest, indent=2))
    return 0 if manifest["is_eligible"] else 1


if __name__ == "__main__":
    sys.exit(main())
