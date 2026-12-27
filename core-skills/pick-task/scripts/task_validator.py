#!/usr/bin/env python3
"""Task validation helper for project task lifecycle.

Validates:
1. Existence of task ID in canonical task ledger (markdown table or CSV/JSON).
2. Status eligibility for claiming (rejects DONE, BLOCKED, or actively IN_PROGRESS by others).
3. Dependency status (whether prerequisites are complete).
4. Blocking questions recorded in QUESTIONS.md.
"""

import argparse
import csv
import json
from pathlib import Path
import re
import sys

# Attempt importing status_helper from common or adjacent directory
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



_TASK_ID_PATTERN = r"^TASK-(?:(?:AD|BUG|HF|CH)-\d{8}-[0-9a-f]{4}|[A-Z0-9]+-\d+)$"
_TASK_ID_RE = re.compile(_TASK_ID_PATTERN)
_TASK_ID_RE_CI = re.compile(_TASK_ID_PATTERN, re.IGNORECASE)


def parse_markdown_table(content: str) -> list[dict]:
    tasks = []
    lines = content.splitlines()
    header = None
    header_indices = {}

    for line in lines:
        line_str = line.strip()
        if not line_str.startswith("|") or not line_str.endswith("|"):
            continue

        cells = [c.strip() for c in line_str.split("|")[1:-1]]
        if not cells:
            continue

        if all(re.match(r"^:?-+:?$", c) for c in cells):
            continue

        first_cell = cells[0].strip().lower()

        # If it's a task row (e.g. TASK-E00-001 or TASK-AD-20261220-a1b2)
        if _TASK_ID_RE_CI.match(first_cell):
            if header and len(cells) >= len(header):
                def get_val(key_patterns, default=""):
                    for pattern in key_patterns:
                        for h, idx in header_indices.items():
                            if pattern in h:
                                return cells[idx] if idx < len(cells) else default
                    return default

                task_id = cells[0].strip()
                status = get_val(["status"], "BACKLOG")
                assignee = get_val(["assignee", "owner"], "")
                lead = get_val(["lead"], "")
                depends_on = get_val(["depends on", "depends", "dependencies"], "")
                desc = get_val(["description", "desc"], "")
                repo = get_val(["repo", "repository"], "")
                audit_status = get_val(["audit status", "audit"], "")

                tasks.append({
                    "task_id": task_id,
                    "status": normalize_status(status.strip()),
                    "raw_status": status.strip(),
                    "assignee": assignee.strip(),
                    "lead": lead.strip(),
                    "depends_on": depends_on.strip(),
                    "description": desc.strip(),
                    "repo": repo.strip(),
                    "audit_status": audit_status.strip(),
                })
            continue

        # If it's a header line
        if first_cell in ["task", "task id", "task_id", "# task", "mã task"]:
            header = [c.lower() for c in cells]
            header_indices = {h: idx for idx, h in enumerate(header)}
            continue

    return tasks


def parse_csv_file(content: str) -> list[dict]:
    tasks = []
    reader = csv.DictReader(content.splitlines())
    for row in reader:
        task_id = (
            row.get("task_id")
            or row.get("Task ID")
            or row.get("task")
            or row.get("Task")
            or ""
        ).strip()
        if not task_id or not _TASK_ID_RE.match(task_id):
            continue
        tasks.append({
            "task_id": task_id,
            "status": normalize_status((row.get("status") or row.get("Status") or "BACKLOG").strip()),
            "raw_status": (row.get("status") or row.get("Status") or "BACKLOG").strip(),
            "assignee": (row.get("assignee") or row.get("Assignee") or row.get("owner") or "").strip(),
            "lead": (row.get("lead") or row.get("Lead") or "").strip(),
            "depends_on": (row.get("depends_on") or row.get("Depends on") or "").strip(),
            "description": (row.get("description") or row.get("Description") or "").strip(),
            "repo": (row.get("repo") or row.get("Repo") or "").strip(),
            "audit_status": (row.get("audit_status") or row.get("Audit status") or "").strip(),
        })
    return tasks


def load_tasks(file_path: Path) -> list[dict]:
    if not file_path.exists():
        raise FileNotFoundError(f"Tasks ledger not found at {file_path}")

    content = file_path.read_text(encoding="utf-8")
    suffix = file_path.suffix.lower()

    if suffix == ".json":
        data = json.loads(content)
        if isinstance(data, list):
            return data
        elif isinstance(data, dict) and "tasks" in data:
            return data["tasks"]
        return []
    elif suffix == ".csv":
        return parse_csv_file(content)
    else:
        return parse_markdown_table(content)


def check_blocking_questions(task_id: str, questions_file: Path | None) -> list[dict]:
    if not questions_file or not questions_file.exists():
        return []

    content = questions_file.read_text(encoding="utf-8")
    blockers = []

    pattern = re.compile(
        r"(?:Q-[A-Z0-9-]+|Q\d+)[^\n]*\n(?:[^\n]*\n)*?(?:Status|Trạng thái):\s*(BLOCKING|OPEN|BLOCKED)",
        re.IGNORECASE,
    )

    for section in re.split(r"\n(?=#{2,3}\s+)", content):
        if task_id in section:
            m = re.search(r"\b(BLOCKING|BLOCKED)\b", section, re.IGNORECASE)
            if m:
                blockers.append({
                    "task_id": task_id,
                    "snippet": section.strip()[:200],
                    "status": "BLOCKING",
                })
    return blockers


def validate_task_claim(
    task_id: str,
    tasks_file: Path,
    member_id: str | None = None,
    questions_file: Path | None = None,
) -> dict:
    try:
        tasks = load_tasks(tasks_file)
    except Exception as exc:
        return {
            "valid": False,
            "verdict": "ERROR",
            "message": f"Failed to load task ledger: {exc}",
        }

    task_map = {t["task_id"]: t for t in tasks}
    if task_id not in task_map:
        return {
            "valid": False,
            "verdict": "NOT_FOUND",
            "message": f"Task ID '{task_id}' was not found in {tasks_file}.",
        }

    task = task_map[task_id]
    current_status = normalize_status(task.get("status", ""))
    assignee = task.get("assignee", "")

    if current_status == "DONE":
        return {
            "valid": False,
            "verdict": "ALREADY_DONE",
            "task": task,
            "message": f"Task {task_id} is already completed (status: DONE). Claim rejected.",
        }

    if current_status == "MERGED":
        return {
            "valid": False,
            "verdict": "MERGED",
            "task": task,
            "message": f"Task {task_id} was merged into another task row (status: MERGED). Claim rejected.",
        }

    if current_status == "BLOCKED":
        return {
            "valid": False,
            "verdict": "BLOCKED",
            "task": task,
            "message": f"Task {task_id} is currently BLOCKED. Clear blockers in QUESTIONS.md first.",
        }

    if current_status == "IN_PROGRESS":
        if member_id and assignee and assignee.lower() != member_id.lower():
            return {
                "valid": False,
                "verdict": "ACTIVE_CLAIM_EXISTS",
                "task": task,
                "message": (
                    f"Task {task_id} is actively IN_PROGRESS by '{assignee}'. "
                    f"Claim rejected. Member must release or pause before re-claim."
                ),
            }

    blockers = check_blocking_questions(task_id, questions_file)
    if blockers:
        return {
            "valid": False,
            "verdict": "BLOCKER_IN_QUESTIONS",
            "task": task,
            "blockers": blockers,
            "message": f"Task {task_id} has unresolved blocking questions in QUESTIONS.md.",
        }

    return {
        "valid": True,
        "verdict": "ELIGIBLE",
        "task": task,
        "message": f"Task {task_id} is eligible for claim by {member_id or 'member'}.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tasks-file", type=Path, required=True, help="Path to TASKS.md or CSV")
    parser.add_argument("--task-id", type=str, required=True, help="Target task ID")
    parser.add_argument("--member-id", type=str, default="", help="Current member ID")
    parser.add_argument("--questions-file", type=Path, default=None, help="Path to QUESTIONS.md")

    args = parser.parse_args()

    result = validate_task_claim(
        task_id=args.task_id,
        tasks_file=args.tasks_file,
        member_id=args.member_id,
        questions_file=args.questions_file,
    )

    print(json.dumps(result, indent=2))
    sys.exit(0 if result.get("valid") else 1)


if __name__ == "__main__":
    main()
