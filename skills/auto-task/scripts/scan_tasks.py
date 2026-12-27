#!/usr/bin/env python3
"""Member-scoped task scanner and fail-closed dependency evaluator for auto-task.

Reads .agent/member.local.yaml, smart5-docs/agent-work/TASKS.md, QUESTIONS.md,
and claims/*.json to rank actionable tasks for the current team member.
Python 3.10+, standard library only.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from workspace_state import TaskRow, find_workspace_root, load_project_config, parse_task_rows  # noqa: E402

_PLACEHOLDER_VALUES = {"", "—", "–", "-", "none", "null", "n/a", "na", "tbd"}
_NO_DEPS_VALUES = {"", "—", "–", "-", "none", "null", "n/a", "na"}

_TASK_ID_RE = re.compile(
    r"\bTASK-(?:(?:AD|BUG|HF|CH)-\d{8}-[0-9a-f]{4}|(?!(?:AD|BUG|HF|CH)-\d{8}-[0-9a-f]{4})[A-Z0-9]+-\d+)\b",
    re.IGNORECASE,
)
_ADHOC_ID_RE = re.compile(
    r"^TASK-(?:AD|BUG|HF|CH)-\d{8}-[0-9a-f]{4}$",
    re.IGNORECASE,
)
_SHORTHAND_TASK_RE = re.compile(r"(?<![A-Z0-9-])E(\d{2})-(\d{3})\b", re.IGNORECASE)
_SPEC_ID_RE = re.compile(r"\bSPEC-E(\d{2})(?:-[A-Z0-9]+)*\b", re.IGNORECASE)
_EPIC_RANGE_RE = re.compile(r"\bE(\d{2})\s*[–\-]\s*E(\d{2})\b", re.IGNORECASE)
_EPIC_SINGLE_RE = re.compile(r"(?<![A-Z0-9-])E(\d{2})(?![A-Z0-9-])", re.IGNORECASE)
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")

_BLOCKING_RE = re.compile(
    r"Blocking\*{0,2}\s*:\s*\**\s*(yes|true)\b|Status\*{0,2}\s*:\s*\**\s*(BLOCKING|BLOCKED)\b",
    re.IGNORECASE,
)
_ANSWERED_RE = re.compile(r"Status\*{0,2}\s*:\s*\**\s*ANSWERED\b", re.IGNORECASE)

MID_FLIGHT_PRIORITY: dict[str, tuple[int, str]] = {
    "READY_TO_PUBLISH": (0, "safe-git-pr"),
    "IMPLEMENTED_AWAITING_AUDIT": (1, "audit-task"),
    "AUDIT_FAIL": (2, "pick-task"),
    "APPROVED": (3, "pick-task"),
    "AWAITING_APPROVAL": (4, "pick-task"),
    "SPEC_DRAFT": (5, "pick-task"),
    "IN_PROGRESS": (6, "pick-task"),
    "PAUSED": (7, "pick-task"),
}


def resolve_docs_root(workspace_root: Path) -> Path:
    """Resolve documentation root via .agent/team.yaml or on-disk project layout."""
    cfg = load_project_config(workspace_root)
    if cfg.source != "missing" and cfg.docs_root:
        return cfg.docs_path(workspace_root)
    return workspace_root / "docs" / "ba"


def resolve_member_id(workspace_root: Path, member_override: str | None = None) -> tuple[str | None, dict]:
    """Resolve current member_id from override or .agent/member.local.yaml."""
    if member_override and member_override.strip():
        return member_override.strip().lower(), {"source": "cli_override"}

    member_file = workspace_root / ".agent" / "member.local.yaml"
    if not member_file.is_file():
        return None, {
            "error_code": "MISSING_IDENTITY",
            "message": f"Local identity file not found at {member_file}.",
        }

    content = member_file.read_text(encoding="utf-8")
    match = re.search(r"^member_id:\s*['\"]?([A-Za-z0-9_-]+)['\"]?", content, re.MULTILINE)
    if not match:
        return None, {
            "error_code": "MISSING_IDENTITY",
            "message": f"member_id field is missing or empty in {member_file}.",
        }

    return match.group(1).strip().lower(), {"source": str(member_file)}


def parse_epic_from_task_id(task_id: str) -> str:
    cleaned = task_id.strip()
    if _ADHOC_ID_RE.match(cleaned):
        return "ADHOC"
    match = re.match(r"^TASK-(E\d{2})-\d+$", cleaned, re.IGNORECASE)
    return match.group(1).upper() if match else ""


def _epic_sort_key(task_id: str, line_index: int) -> tuple[int, int]:
    epic = parse_epic_from_task_id(task_id)
    epic_num = int(epic[1:]) if epic.startswith("E") and epic[1:].isdigit() else 999
    return (epic_num, line_index)


def is_task_owned_by(row: TaskRow, member_id: str) -> bool:
    """Match Assignee first; fallback to Lead only when Assignee is empty/placeholder."""
    target = member_id.strip().lower()
    assignee = row.assignee.strip().lower()
    if assignee not in _PLACEHOLDER_VALUES:
        return assignee == target
    lead = row.lead.strip().lower()
    if lead not in _PLACEHOLDER_VALUES:
        return lead == target
    return False


def _mask_span(chars: list[str], start: int, end: int) -> None:
    for idx in range(start, end):
        chars[idx] = " "


def _resolve_spec_task(spec_id: str, epic_num: str, all_rows: list[TaskRow], row_map: dict[str, TaskRow]) -> TaskRow | None:
    # Standard epic spec rows follow TASK-E??-001; fallback checks Gate A rows referencing spec_id.
    default_id = f"TASK-E{epic_num}-001"
    if default_id in row_map:
        return row_map[default_id]
    upper_spec = spec_id.upper()
    for candidate in all_rows:
        if candidate.gate.strip().upper().startswith("A") and upper_spec in candidate.spec.upper():
            return candidate
    return None


def evaluate_dependencies(row: TaskRow, all_rows: list[TaskRow], row_map: dict[str, TaskRow]) -> dict:
    """Evaluate formal ID/Epic/SPEC dependencies and detect residual free-text."""
    raw = (row.depends_on or "").strip()
    cleaned = _MD_LINK_RE.sub(r"\1", raw)
    if cleaned.lower() in _NO_DEPS_VALUES:
        return {
            "raw": raw,
            "satisfied": True,
            "needs_semantic_check": False,
            "unmet": [],
            "free_text": [],
            "preceding_incomplete": [],
        }

    unmet: list[str] = []
    checked_tasks: set[str] = set()
    masked = list(cleaned)

    def check_task(tid: str, label: str | None = None) -> None:
        if tid == row.task_id.upper() or tid in checked_tasks:
            return
        checked_tasks.add(tid)
        target = row_map.get(tid)
        prefix = f"{label} -> {tid}" if label else tid
        if target is None:
            unmet.append(f"{prefix} (MISSING_IN_LEDGER)")
        elif target.status != "DONE":
            unmet.append(f"{prefix} ({target.status})")

    # 1. Explicit TASK-... references (epic and ad-hoc hash IDs)
    for match in _TASK_ID_RE.finditer(cleaned):
        tid = match.group(0).upper()
        check_task(tid)
        _mask_span(masked, match.start(), match.end())

    # 2. Shorthand E??-??? references (e.g. E01-002)
    for match in _SHORTHAND_TASK_RE.finditer("".join(masked)):
        tid = f"TASK-E{match.group(1).upper()}-{match.group(2)}"
        check_task(tid)
        _mask_span(masked, match.start(), match.end())

    # 3. SPEC-E?? references
    for match in _SPEC_ID_RE.finditer("".join(masked)):
        spec_id = match.group(0).upper()
        epic_num = match.group(1)
        target = _resolve_spec_task(spec_id, epic_num, all_rows, row_map)
        if target is None:
            unmet.append(f"{spec_id} (SPEC_TASK_NOT_FOUND)")
        elif target.status != "DONE":
            unmet.append(f"{spec_id} -> {target.task_id} ({target.status})")
        _mask_span(masked, match.start(), match.end())

    # Group rows by epic for fast lookup
    epic_rows: dict[str, list[TaskRow]] = {}
    for candidate in all_rows:
        epic_id = parse_epic_from_task_id(candidate.task_id)
        if epic_id:
            epic_rows.setdefault(epic_id, []).append(candidate)

    checked_epics: set[str] = set()

    def check_epic(epic_id: str) -> None:
        if epic_id in checked_epics:
            return
        checked_epics.add(epic_id)
        members = [r for r in epic_rows.get(epic_id, []) if r.task_id.upper() != row.task_id.upper()]
        if not members:
            unmet.append(f"{epic_id} (NO_TASKS_IN_EPIC)")
            return
        incomplete = [f"{r.task_id} ({r.status})" for r in members if r.status != "DONE"]
        if incomplete:
            preview = ", ".join(incomplete[:5])
            suffix = f" (+{len(incomplete) - 5} more)" if len(incomplete) > 5 else ""
            unmet.append(f"{epic_id} incomplete: {preview}{suffix}")

    # 4. Epic ranges (e.g. E01–E16)
    for match in _EPIC_RANGE_RE.finditer("".join(masked)):
        start_num = int(match.group(1))
        end_num = int(match.group(2))
        if start_num <= end_num:
            for num in range(start_num, end_num + 1):
                check_epic(f"E{num:02d}")
        else:
            check_epic(f"E{start_num:02d}")
            check_epic(f"E{end_num:02d}")
        _mask_span(masked, match.start(), match.end())

    # 5. Single Epic tokens (e.g. E03)
    for match in _EPIC_SINGLE_RE.finditer("".join(masked)):
        check_epic(f"E{match.group(1)}")
        _mask_span(masked, match.start(), match.end())

    # 6. Residual free-text inspection (fail-closed)
    remainder = "".join(masked)
    remainder = re.sub(r"[,;:+/&()\[\].\-–]+", " ", remainder)
    remainder = re.sub(r"\b(complete|must|tasks|task|and|or|only)\b", " ", remainder, flags=re.IGNORECASE)
    remainder = re.sub(r"\s+", " ", remainder).strip()

    free_text = [remainder] if remainder else []
    needs_semantic_check = bool(free_text)

    own_epic = parse_epic_from_task_id(row.task_id)
    preceding_incomplete: list[str] = []
    if needs_semantic_check and own_epic:
        for candidate in epic_rows.get(own_epic, []):
            if candidate.line_index < row.line_index and candidate.status != "DONE":
                preceding_incomplete.append(candidate.task_id)

    return {
        "raw": raw,
        "satisfied": (len(unmet) == 0) and (not needs_semantic_check),
        "needs_semantic_check": needs_semantic_check,
        "unmet": unmet,
        "free_text": free_text,
        "preceding_incomplete": preceding_incomplete,
    }


def load_active_claims(claims_dir: Path) -> dict[str, dict]:
    claims: dict[str, dict] = {}
    if not claims_dir.is_dir():
        return claims
    for path in sorted(claims_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict) and data.get("status") == "ACTIVE":
            task_id = str(data.get("task_id") or path.stem).strip().upper()
            claims[task_id] = data
    return claims


def load_blocking_questions(questions_file: Path) -> dict[str, list[str]]:
    """Map TASK-ID -> list of blocking question headings/snippets from QUESTIONS.md."""
    blockers: dict[str, list[str]] = {}
    if not questions_file.is_file():
        return blockers

    content = questions_file.read_text(encoding="utf-8")
    for section in re.split(r"\n(?=#{2,3}\s+)", content):
        if _ANSWERED_RE.search(section):
            continue
        if not _BLOCKING_RE.search(section):
            continue
        heading = section.splitlines()[0].strip() if section.splitlines() else "BLOCKING"
        for tid in set(m.group(0).upper() for m in _TASK_ID_RE.finditer(section)):
            blockers.setdefault(tid, []).append(heading)
    return blockers


def inspect_docs_git(docs_root: Path) -> dict:
    if not (docs_root / ".git").exists():
        return {"is_git": False, "branch": None, "clean": None}

    def run(*args: str) -> tuple[int, str]:
        proc = subprocess.run(
            ["git", "-C", str(docs_root), *args],
            capture_output=True,
            text=True,
            check=False,
        )
        return proc.returncode, proc.stdout.strip()

    _, branch = run("branch", "--show-current")
    _, porcelain = run("status", "--porcelain")
    return {
        "is_git": True,
        "branch": branch or None,
        "clean": porcelain == "",
    }


def _row_to_summary(row: TaskRow, deps: dict, *, recommended_action: str, reasons: list[str] | None = None) -> dict:
    return {
        "task_id": row.task_id,
        "epic": parse_epic_from_task_id(row.task_id),
        "repo": row.repo,
        "description": row.description,
        "status": row.status,
        "raw_status": row.raw_status,
        "lead": row.lead,
        "assignee": row.assignee,
        "branch": row.branch,
        "spec": row.spec,
        "gate": row.gate,
        "recommended_action": recommended_action,
        "dependencies": deps,
        "reasons": reasons or [],
        "line_index": row.line_index,
    }


def scan_workspace(
    workspace_root: Path,
    member_id: str | None = None,
    epic_filter: str | None = None,
) -> dict:
    """Scan TASKS.md and return prioritized actionable, needs_check, and blocked tasks."""
    cfg = load_project_config(workspace_root)
    if cfg.source == "missing":
        return {
            "ok": False,
            "error_code": "MISSING_TEAM_CONFIG",
            "message": "No .agent/team.yaml or task ledger found. Scan the workspace, ask the user for project/team config, and write .agent/team.yaml.",
        }

    resolved_member, identity_meta = resolve_member_id(workspace_root, member_id)
    if not resolved_member:
        return {
            "ok": False,
            "error_code": identity_meta.get("error_code", "MISSING_IDENTITY"),
            "message": identity_meta.get("message", "Missing local identity."),
        }

    docs_root = cfg.docs_path(workspace_root)
    tasks_file = docs_root / "agent-work" / "TASKS.md"
    if not tasks_file.is_file():
        return {
            "ok": False,
            "error_code": "MISSING_TASKS_LEDGER",
            "message": f"TASKS.md not found at {tasks_file}.",
        }

    all_rows = parse_task_rows(tasks_file)
    row_map = {r.task_id.upper(): r for r in all_rows}
    claims = load_active_claims(docs_root / "agent-work" / "claims")
    question_blockers = load_blocking_questions(docs_root / "agent-work" / "QUESTIONS.md")
    git_info = inspect_docs_git(docs_root)

    normalized_epic = epic_filter.strip().upper() if epic_filter else None
    if normalized_epic and not normalized_epic.startswith("E"):
        normalized_epic = f"E{int(normalized_epic):02d}" if normalized_epic.isdigit() else normalized_epic

    mid_flight: list[dict] = []
    eligible: list[dict] = []
    needs_check: list[dict] = []
    blocked: list[dict] = []
    done_count = 0
    merged_count = 0

    for row in all_rows:
        if not is_task_owned_by(row, resolved_member):
            continue
        if normalized_epic and parse_epic_from_task_id(row.task_id) != normalized_epic:
            continue
        if row.status == "DONE":
            done_count += 1
            continue
        if row.status == "MERGED":
            merged_count += 1
            continue

        deps = evaluate_dependencies(row, all_rows, row_map)
        tid_upper = row.task_id.upper()
        reasons: list[str] = []

        claim = claims.get(tid_upper)
        if claim and str(claim.get("member_id", "")).strip().lower() != resolved_member:
            reasons.append(f"CLAIMED_BY_OTHER ({claim.get('member_id')})")

        if tid_upper in question_blockers:
            reasons.append(f"BLOCKING_QUESTION ({'; '.join(question_blockers[tid_upper])})")

        if row.status == "BLOCKED":
            reasons.append("STATUS_BLOCKED")

        if row.status in MID_FLIGHT_PRIORITY:
            if reasons:
                blocked.append(_row_to_summary(row, deps, recommended_action="unblock", reasons=reasons))
            else:
                _, action = MID_FLIGHT_PRIORITY[row.status]
                mid_flight.append(_row_to_summary(row, deps, recommended_action=action))
            continue

        for unmet_dep in deps["unmet"]:
            reasons.append(f"BLOCKED_DEPENDENCY: {unmet_dep}")

        if reasons:
            blocked.append(_row_to_summary(row, deps, recommended_action="wait", reasons=reasons))
        elif deps["needs_semantic_check"]:
            needs_check.append(
                _row_to_summary(
                    row,
                    deps,
                    recommended_action="verify-deps-then-pick-task",
                    reasons=[f"NEEDS_SEMANTIC_CHECK: {', '.join(deps['free_text'])}"],
                )
            )
        else:
            eligible.append(_row_to_summary(row, deps, recommended_action="pick-task"))

    mid_flight.sort(
        key=lambda item: (
            MID_FLIGHT_PRIORITY[item["status"]][0],
            *_epic_sort_key(item["task_id"], item["line_index"]),
        )
    )
    ready_first = lambda item: (0 if item["status"] == "READY" else 1, *_epic_sort_key(item["task_id"], item["line_index"]))
    eligible.sort(key=ready_first)
    needs_check.sort(key=ready_first)
    blocked.sort(key=lambda item: _epic_sort_key(item["task_id"], item["line_index"]))

    return {
        "ok": True,
        "member_id": resolved_member,
        "identity_source": identity_meta["source"],
        "epic_filter": normalized_epic,
        "git": git_info,
        "summary": {
            "owned_done": done_count,
            "merged": merged_count,
            "mid_flight": len(mid_flight),
            "eligible": len(eligible),
            "needs_check": len(needs_check),
            "blocked": len(blocked),
        },
        "mid_flight": mid_flight,
        "eligible": eligible,
        "needs_check": needs_check,
        "blocked": blocked,
    }


def render_markdown(report: dict) -> str:
    if not report.get("ok"):
        return f"**Error (`{report.get('error_code')}`):** {report.get('message')}\n"

    s = report["summary"]
    lines = [
        f"## Smart5 Task Scan (`member_id`: `{report['member_id']}`)",
        "",
        f"- **smart5-docs Git:** branch `{report['git'].get('branch')}` | clean `{report['git'].get('clean')}`",
        f"- **Summary:** {s['mid_flight']} mid-flight | {s['eligible']} eligible | {s['needs_check']} needs-check | {s['blocked']} blocked | {s['owned_done']} done | {s.get('merged', 0)} merged",
        "",
    ]

    def add_section(title: str, items: list[dict], show_reasons: bool = False) -> None:
        lines.append(f"### {title} ({len(items)})")
        if not items:
            lines.append("_None._\n")
            return
        if show_reasons:
            lines.append("| Task | Repo | Status | Depends on | Reason / Note |")
            lines.append("|---|---|---|---|---|")
            for item in items:
                note = "; ".join(item["reasons"])
                if item["dependencies"]["preceding_incomplete"]:
                    note += f" (preceding incomplete: {', '.join(item['dependencies']['preceding_incomplete'][:5])})"
                lines.append(
                    f"| {item['task_id']} | {item['repo']} | {item['raw_status']} | {item['dependencies']['raw']} | {note} |"
                )
        else:
            lines.append("| Task | Repo | Status | Next Action | Description |")
            lines.append("|---|---|---|---|---|")
            for item in items:
                desc = item["description"][:80] + ("…" if len(item["description"]) > 80 else "")
                lines.append(
                    f"| {item['task_id']} | {item['repo']} | {item['raw_status']} | `{item['recommended_action']}` | {desc} |"
                )
        lines.append("")

    add_section("Mid-Flight (Priority #1)", report["mid_flight"])
    add_section("Eligible (Ready to Pick)", report["eligible"])
    add_section("Needs Semantic Dependency Check", report["needs_check"], show_reasons=True)
    add_section("Blocked", report["blocked"], show_reasons=True)
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=None, help="Workspace root containing smart5-docs")
    parser.add_argument("--member", type=str, default=None, help="Override member_id from .agent/member.local.yaml")
    parser.add_argument("--epic", type=str, default=None, help="Filter tasks to a single Epic (e.g. E07)")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")
    args = parser.parse_args()

    workspace = (args.workspace or find_workspace_root()).resolve()
    report = scan_workspace(workspace, member_id=args.member, epic_filter=args.epic)

    if args.as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(render_markdown(report))

    if not report.get("ok"):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
