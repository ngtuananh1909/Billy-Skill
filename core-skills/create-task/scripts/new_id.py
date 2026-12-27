#!/usr/bin/env python3
"""Generate collision-free ad-hoc task IDs and optionally append 18-col rows to TASKS.md.

Dry-run by default: prints the generated ID and proposed row without modifying the file.
With --apply, appends the row strictly under `## Ad-hoc Backlog / Hotfix / Bugs`
(creating the section and 18-column table header if absent).

Standard library only (Python 3.10+).
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import secrets
import sys

TYPE_PREFIXES: dict[str, str] = {
    "bug": "BUG",
    "hotfix": "HF",
    "backlog": "AD",
    "chore": "CH",
}

ADHOC_SECTION_HEADING = "## Ad-hoc Backlog / Hotfix / Bugs"

TABLE_COLUMNS = [
    "Task",
    "Repo",
    "Description",
    "Depends on",
    "Spec",
    "Gate",
    "Status",
    "Lead",
    "Assignee",
    "Support",
    "Branch",
    "Audit Status",
    "Test evidence",
    "Updated",
    "Chi tiết & Đầu ra (VI)",
    "Tên Task",
    "Sprint",
    "Manual Test (VI)",
]

TABLE_HEADER_LINE = "| " + " | ".join(TABLE_COLUMNS) + " |"
TABLE_SEP_LINE = "|" + "|".join("---" for _ in TABLE_COLUMNS) + "|"

EXISTING_TASK_ID_RE = re.compile(
    r"\bTASK-(?:[A-Z0-9]+-\d+|(?:AD|BUG|HF|CH)-\d{8}-[0-9a-fA-F]{4})\b"
)
DATE_RE = re.compile(r"^\d{8}$")


def sanitize_cell(value: str, fallback: str = "—") -> str:
    """Keep markdown table cells single-line and pipe-safe."""
    cleaned = " ".join(value.replace("|", "\\|").splitlines()).strip()
    return cleaned if cleaned else fallback


def validate_date(date_str: str | None) -> str:
    """Return validated YYYYMMDD date string (UTC today when omitted)."""
    if date_str is None:
        return datetime.now(timezone.utc).strftime("%Y%m%d")
    if not DATE_RE.match(date_str):
        raise ValueError(f"Invalid --date '{date_str}': expected YYYYMMDD.")
    datetime.strptime(date_str, "%Y%m%d")
    return date_str


def collect_existing_ids(text: str) -> set[str]:
    """Extract all existing TASK-* IDs from TASKS.md content (case-normalized)."""
    return {match.group(0).upper() for match in EXISTING_TASK_ID_RE.finditer(text)}


def generate_unique_id(task_type: str, date_str: str, existing_ids: set[str], max_attempts: int = 256) -> str:
    """Generate a unique TASK-{AD,BUG,HF,CH}-YYYYMMDD-<hex4> ID avoiding collisions."""
    prefix = TYPE_PREFIXES[task_type]
    for _ in range(max_attempts):
        suffix = secrets.token_hex(2)  # 4 lowercase hex chars
        candidate = f"TASK-{prefix}-{date_str}-{suffix}"
        if candidate.upper() not in existing_ids:
            return candidate
    raise RuntimeError(
        f"Failed to generate a unique {prefix} task ID after {max_attempts} attempts for date {date_str}."
    )


def build_row(
    task_id: str,
    task_type: str,
    date_str: str,
    *,
    repo: str,
    title: str,
    desc_vi: str,
    depends_on: str,
    assignee: str,
    sprint: str,
    manual_test: str,
) -> str:
    """Build an 18-column markdown table row matching <docs_root>/agent-work/TASKS.md."""
    iso_date = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]}"
    effective_title = title.strip() or f"Ad-hoc {task_type} task"
    short_name = effective_title if len(effective_title) <= 60 else effective_title[:57].rstrip() + "..."
    cells = [
        task_id,
        sanitize_cell(repo, "TBD"),
        sanitize_cell(effective_title),
        sanitize_cell(depends_on, "None"),
        "None",
        "B",
        "📥 BACKLOG",
        "—",
        sanitize_cell(assignee, "—"),
        "—",
        "—",
        "—",
        "—",
        iso_date,
        sanitize_cell(desc_vi or effective_title),
        sanitize_cell(short_name),
        sanitize_cell(sprint, "Ad-hoc"),
        sanitize_cell(manual_test, "—"),
    ]
    if len(cells) != len(TABLE_COLUMNS):
        raise AssertionError(f"Expected {len(TABLE_COLUMNS)} cells, got {len(cells)}")
    return "| " + " | ".join(cells) + " |"


def insert_row_into_adhoc_section(text: str, row: str) -> tuple[str, str]:
    """Insert row strictly inside `## Ad-hoc Backlog / Hotfix / Bugs`.

    Returns (updated_text, action) where action is one of:
    - "appended_to_existing_section"
    - "created_table_in_existing_section"
    - "created_section_and_table"
    """
    lines = text.splitlines()
    heading_idx: int | None = None
    for idx, line in enumerate(lines):
        if line.strip() == ADHOC_SECTION_HEADING:
            heading_idx = idx
            break

    if heading_idx is None:
        prefix = text.rstrip("\n")
        block = (
            f"{ADHOC_SECTION_HEADING}\n\n"
            f"{TABLE_HEADER_LINE}\n"
            f"{TABLE_SEP_LINE}\n"
            f"{row}\n"
        )
        if prefix:
            return f"{prefix}\n\n{block}", "created_section_and_table"
        return block, "created_section_and_table"

    section_end = len(lines)
    for idx in range(heading_idx + 1, len(lines)):
        if lines[idx].startswith("## "):
            section_end = idx
            break

    last_table_line_idx: int | None = None
    for idx in range(heading_idx + 1, section_end):
        if lines[idx].lstrip().startswith("|"):
            last_table_line_idx = idx

    if last_table_line_idx is not None:
        updated = lines[: last_table_line_idx + 1] + [row] + lines[last_table_line_idx + 1 :]
        trailing = "\n" if text.endswith("\n") or not updated else ""
        return "\n".join(updated) + trailing, "appended_to_existing_section"

    insert_at = section_end
    table_lines = [
        "",
        TABLE_HEADER_LINE,
        TABLE_SEP_LINE,
        row,
        "",
    ]
    # Trim extra blank lines right before next heading to keep formatting neat
    while insert_at > heading_idx + 1 and lines[insert_at - 1].strip() == "":
        insert_at -= 1
    updated = lines[:insert_at] + table_lines + lines[insert_at:]
    trailing = "\n" if text.endswith("\n") else ""
    return "\n".join(updated) + trailing, "created_table_in_existing_section"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate collision-free ad-hoc task IDs and optionally append to TASKS.md."
    )
    parser.add_argument(
        "--type",
        dest="task_type",
        required=True,
        choices=tuple(TYPE_PREFIXES.keys()),
        help="Ad-hoc task type: bug, hotfix, backlog, or chore.",
    )
    parser.add_argument(
        "--tasks-file",
        required=True,
        type=Path,
        help="Path to agent-work/TASKS.md.",
    )
    parser.add_argument("--repo", default="TBD", help="Target repository label (e.g., Backend, Frontend, AI).")
    parser.add_argument("--title", default="", help="Short English title / description.")
    parser.add_argument("--desc-vi", default="", help="Vietnamese detail & expected output for column 15.")
    parser.add_argument("--depends-on", default="None", help="Explicit TASK-... IDs or None.")
    parser.add_argument("--assignee", default="—", help="Owner/assignee member ID.")
    parser.add_argument("--sprint", default="Ad-hoc", help="Sprint label (e.g., S1, Ad-hoc).")
    parser.add_argument("--manual-test", default="—", help="Actionable Vietnamese manual verification steps.")
    parser.add_argument("--date", default=None, help="Override UTC date as YYYYMMDD (for deterministic tests).")
    parser.add_argument("--apply", action="store_true", help="Write the new row into TASKS.md (dry-run by default).")
    parser.add_argument("--json", action="store_true", help="Print structured JSON output.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        date_str = validate_date(args.date)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    tasks_file: Path = args.tasks_file
    if not tasks_file.is_file():
        print(f"ERROR: TASKS.md file not found: {tasks_file}", file=sys.stderr)
        return 2

    original_text = tasks_file.read_text(encoding="utf-8")
    existing_ids = collect_existing_ids(original_text)
    task_id = generate_unique_id(args.task_type, date_str, existing_ids)
    row = build_row(
        task_id,
        args.task_type,
        date_str,
        repo=args.repo,
        title=args.title,
        desc_vi=args.desc_vi,
        depends_on=args.depends_on,
        assignee=args.assignee,
        sprint=args.sprint,
        manual_test=args.manual_test,
    )

    updated_text, section_action = insert_row_into_adhoc_section(original_text, row)
    if args.apply:
        tasks_file.write_text(updated_text, encoding="utf-8")

    payload = {
        "task_id": task_id,
        "type": args.task_type,
        "tasks_file": str(tasks_file),
        "section": ADHOC_SECTION_HEADING,
        "section_action": section_action,
        "applied": bool(args.apply),
        "mode": "apply" if args.apply else "dry-run",
        "existing_id_count": len(existing_ids),
        "row": row,
    }

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        status_label = "APPLIED" if args.apply else "DRY-RUN"
        print(f"[{status_label}] Generated ID: {task_id}")
        print(f"Section: {ADHOC_SECTION_HEADING} ({section_action})")
        print(f"Row: {row}")
        if not args.apply:
            print("Re-run with --apply to write this row into TASKS.md.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
