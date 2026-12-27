#!/usr/bin/env python3
"""Helper script to transition task status to DONE before publish in safe-git-pr Phase 1.

Enforces:
1. Resolving the active task ID from arguments, CURRENT.md, or git branch.
2. Updating smart5-docs/agent-work/TASKS.md to status '✅ DONE'.
3. Updating smart5-docs/agent-work/CURRENT.md to status 'DONE'.
4. Allowing the updated status to be committed and pushed as part of the publish turn.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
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
    from status_helper import format_status, normalize_status
except ImportError:
    def format_status(raw: str | None) -> str:
        return "✅ DONE"


_TASK_ID_PATTERN = r"TASK-(?:(?:AD|BUG|HF|CH)-\d{8}-[0-9a-f]{4}|[A-Z0-9]+-\d+)"


def find_workspace_root(start_dir: Path | None = None) -> Path:
    current = (start_dir or Path.cwd()).resolve()
    for p in [current, *current.parents]:
        if (p / ".agent" / "team.yaml").is_file():
            return p
    for p in [current, *current.parents]:
        if (p / "docs" / "ba" / "agent-work" / "TASKS.md").is_file():
            return p
    for p in [current, *current.parents]:
        if (p / "smart5-docs").is_dir():
            return p
    return current


def resolve_docs_root(workspace_root: Path) -> Path | None:
    team_file = workspace_root / ".agent" / "team.yaml"
    if team_file.is_file():
        match = re.search(r"^docs_root:\s*['\"]?([^\n'\"]+)['\"]?", team_file.read_text(encoding="utf-8"), re.MULTILINE)
        if match:
            candidate = workspace_root / match.group(1).strip()
            if candidate.is_dir():
                return candidate
    for rel in ("docs/ba", "docs", "smart5-docs"):
        candidate = workspace_root / rel
        if (candidate / "agent-work" / "TASKS.md").is_file() or (rel == "smart5-docs" and candidate.is_dir()):
            return candidate
    return None


def resolve_active_task_id(workspace_root: Path, repo_path: Path | None = None) -> str | None:
    # 1. From CURRENT.md
    docs_root = resolve_docs_root(workspace_root)
    current_file = (docs_root / "agent-work" / "CURRENT.md") if docs_root else None
    if current_file and current_file.is_file():
        content = current_file.read_text(encoding="utf-8")
        match = re.search(rf"^task:\s*({_TASK_ID_PATTERN})", content, re.MULTILINE | re.IGNORECASE)
        if match:
            return match.group(1).upper()

    # 2. From Git branch of current repository
    if repo_path and (repo_path / ".git").is_dir():
        res = subprocess.run(
            ["git", "-C", str(repo_path), "branch", "--show-current"],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0:
            branch = res.stdout.strip()
            match = re.search(rf"({_TASK_ID_PATTERN})", branch, re.IGNORECASE)
            if match:
                return match.group(1).upper()

    return None


def mark_task_done(workspace_root: Path, task_id: str) -> dict:
    docs_root = resolve_docs_root(workspace_root)
    if docs_root is None:
        return {
            "status": "ERROR",
            "message": f"No .agent/team.yaml or docs ledger found under {workspace_root}. Scan workspace, ask user, and create .agent/team.yaml.",
        }
    tasks_file = docs_root / "agent-work" / "TASKS.md"
    current_file = docs_root / "agent-work" / "CURRENT.md"

    if not tasks_file.is_file():
        return {"status": "ERROR", "message": f"TASKS.md not found at {tasks_file}"}

    today_str = datetime.now().strftime("%Y-%m-%d")
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Update TASKS.md
    tasks_content = tasks_file.read_text(encoding="utf-8")
    updated_lines = []
    task_found = False

    for line in tasks_content.splitlines():
        parts = line.split("|")
        # Match on the Task cell only: other cells (e.g. "Depends on") may cite the same ID.
        # A 14-column row splits into 16 parts: Status is parts[7], Updated is parts[14].
        if line.strip().startswith("|") and len(parts) >= 16 and parts[1].strip().upper() == task_id.upper():
            task_found = True
            parts[7] = f" {format_status('DONE')} "
            parts[14] = f" {today_str} "
            updated_lines.append("|".join(parts))
            continue
        updated_lines.append(line)

    if not task_found:
        return {"status": "TASK_NOT_FOUND", "message": f"Task {task_id} not found in {tasks_file}"}

    tasks_file.write_text("\n".join(updated_lines) + "\n", encoding="utf-8")

    # Update CURRENT.md
    if current_file.is_file():
        c_lines = current_file.read_text(encoding="utf-8").splitlines()
        new_c_lines = []
        in_frontmatter = False

        for line in c_lines:
            if line.strip() == "```yaml":
                in_frontmatter = True
                new_c_lines.append(line)
                continue
            if in_frontmatter and line.strip() == "```":
                in_frontmatter = False
                new_c_lines.append(line)
                continue
            if in_frontmatter:
                if line.startswith("status:"):
                    new_c_lines.append("status: DONE")
                elif line.startswith("updated_at_utc:"):
                    new_c_lines.append(f"updated_at_utc: {now_utc}")
                else:
                    new_c_lines.append(line)
            else:
                new_c_lines.append(line)

        current_file.write_text("\n".join(new_c_lines) + "\n", encoding="utf-8")

    return {
        "status": "SUCCESS",
        "task_id": task_id,
        "new_status": format_status("DONE"),
        "updated_date": today_str,
        "message": f"Successfully updated task {task_id} to DONE in TASKS.md and CURRENT.md",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", default=None, help="Workspace root directory")
    parser.add_argument("--repo", default=None, help="Current repository path")
    parser.add_argument("--task-id", default=None, help="Task ID to mark as DONE")

    args = parser.parse_args()
    workspace_root = find_workspace_root(Path(args.workspace) if args.workspace else None)
    repo_path = Path(args.repo).resolve() if args.repo else None

    task_id = args.task_id or resolve_active_task_id(workspace_root, repo_path)
    if not task_id:
        print("ERROR: Could not resolve active task ID from args, CURRENT.md, or git branch.", file=sys.stderr)
        return 1

    res = mark_task_done(workspace_root, task_id)
    print(json.dumps(res, indent=2))
    return 0 if res.get("status") == "SUCCESS" else 2


if __name__ == "__main__":
    sys.exit(main())
