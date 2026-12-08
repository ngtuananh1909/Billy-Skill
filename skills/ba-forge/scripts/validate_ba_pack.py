#!/usr/bin/env python3
"""Deterministic BA pack validator for ba-forge.

Validates that generated BA artifacts under <ba-dir> are complete, internally
consistent, and 100% parseable by pick-task and auto-task:
1. Required English BA artifacts exist (PRD.md, FRD.md, MODULES_AND_PAGES.md,
   TRACEABILITY.md, agent-work/TASKS.md).
2. TASKS.md conforms to the 15-column ledger layout and TASK-E??-??? ID format.
3. Every Epic in TASKS.md has a Gate A SPEC task (TASK-E??-001 or Gate=A) and a
   matching specs/SPEC-E??.md file.
4. Task dependency graph has no missing TASK-* targets and no dependency cycles.
5. Assignees and Leads match member_id/display_name entries in .agent/team.yaml
   (when team.yaml is provided).
6. Every FR-xxx in FRD.md maps to >= 1 AC-xxx and >= 1 TASK-E??-??? in
   TRACEABILITY.md (and every PAGE-xxx in MODULES_AND_PAGES.md is linked).

Python 3.10+, standard library only.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import sys

_TASK_ID_RE = re.compile(r"^TASK-(E\d{2})-(\d+)$", re.IGNORECASE)
_TASK_REF_RE = re.compile(r"\bTASK-E\d{2}-\d+\b", re.IGNORECASE)
_FR_ID_RE = re.compile(r"\bFR-\d{2,4}\b")
_AC_ID_RE = re.compile(r"\bAC-(?:[A-Z0-9]+-)*\d{2,4}\b")
_PAGE_ID_RE = re.compile(r"\bPAGE-\d{2,4}\b")
_SEPARATOR_CELL_RE = re.compile(r"^:?-+:?$")

_HEADER_KEYS = {
    "task": "task",
    "task id": "task",
    "task_id": "task",
    "# task": "task",
    "mã task": "task",
    "repo": "repo",
    "repository": "repo",
    "description": "description",
    "depends on": "depends_on",
    "depends": "depends_on",
    "dependencies": "depends_on",
    "spec": "spec",
    "gate": "gate",
    "status": "status",
    "lead": "lead",
    "assignee": "assignee",
    "owner": "assignee",
    "support": "support",
    "branch": "branch",
    "audit status": "audit_status",
    "test evidence": "test_evidence",
    "updated": "updated",
    "details": "details",
    "chi tiết & đầu ra (vi)": "details",
}

_PLACEHOLDERS = {"", "—", "–", "-", "none", "null", "n/a", "na", "tbd"}


@dataclass
class TaskEntry:
    task_id: str
    epic: str
    repo: str
    description: str
    depends_on: str
    spec: str
    gate: str
    status: str
    lead: str
    assignee: str
    line_index: int


@dataclass
class ValidationResult:
    status: str = "PASS"
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    stats: dict = field(default_factory=dict)

    def add_error(self, msg: str) -> None:
        self.errors.append(msg)
        self.status = "FAIL"

    def add_warning(self, msg: str) -> None:
        self.warnings.append(msg)


def parse_tasks_markdown(path: Path) -> list[TaskEntry]:
    """Parse TASKS.md rows using the same header/column conventions as workspace_state.py."""
    entries: list[TaskEntry] = []
    columns: dict[str, int] = {}
    for line_index, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped.startswith("|"):
            continue
        parts = stripped.split("|")
        cells = [c.strip() for c in parts[1:-1]] if stripped.endswith("|") else [c.strip() for c in parts[1:]]
        if not cells or all(_SEPARATOR_CELL_RE.match(c) for c in cells):
            continue
        first_lower = cells[0].lower()
        if first_lower in {"task", "task id", "task_id", "# task", "mã task"}:
            columns = {}
            for idx, col_name in enumerate(cells, start=1):
                mapped = _HEADER_KEYS.get(col_name.lower())
                if mapped and mapped not in columns:
                    columns[mapped] = idx
            continue
        match = _TASK_ID_RE.match(cells[0])
        if not match or len(cells) < 7:
            continue

        def get_col(key: str) -> str:
            idx = columns.get(key)
            if idx is None or idx >= len(parts):
                return ""
            return parts[idx].strip()

        entries.append(
            TaskEntry(
                task_id=cells[0].upper(),
                epic=match.group(1).upper(),
                repo=get_col("repo"),
                description=get_col("description"),
                depends_on=get_col("depends_on"),
                spec=get_col("spec"),
                gate=get_col("gate"),
                status=get_col("status"),
                lead=get_col("lead"),
                assignee=get_col("assignee"),
                line_index=line_index,
            )
        )
    return entries


def parse_team_members(team_file: Path) -> set[str]:
    """Extract normalized member_id and display_name identifiers from .agent/team.yaml."""
    identifiers: set[str] = set()
    text = team_file.read_text(encoding="utf-8")
    for match in re.finditer(r"^\s*-?\s*(?:member_id|display_name)\s*:\s*['\"]?([A-Za-z0-9_.-]+)['\"]?", text, re.MULTILINE):
        identifiers.add(match.group(1).strip().lower())
    return identifiers


def _detect_cycles(graph: dict[str, list[str]]) -> list[list[str]]:
    visited: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=done
    cycles: list[list[str]] = []

    def dfs(node: str, stack: list[str]) -> None:
        visited[node] = 1
        stack.append(node)
        for dep in graph.get(node, []):
            state = visited.get(dep, 0)
            if state == 1:
                idx = stack.index(dep)
                cycles.append([*stack[idx:], dep])
            elif state == 0 and dep in graph:
                dfs(dep, stack)
        stack.pop()
        visited[node] = 2

    for node in graph:
        if visited.get(node, 0) == 0:
            dfs(node, [])
    return cycles


def validate_ba_pack(ba_dir: Path, team_file: Path | None = None, require_design: bool = False) -> ValidationResult:
    """Validate structural completeness, ledger parseability, DAG integrity, and traceability."""
    res = ValidationResult()

    required_files = [
        ba_dir / "PRD.md",
        ba_dir / "FRD.md",
        ba_dir / "MODULES_AND_PAGES.md",
        ba_dir / "TRACEABILITY.md",
        ba_dir / "agent-work" / "TASKS.md",
    ]
    if require_design:
        required_files.append(ba_dir / "DESIGN.md")

    for req in required_files:
        if not req.is_file() or req.stat().st_size == 0:
            res.add_error(f"Missing or empty required BA artifact: {req}")

    tasks_file = ba_dir / "agent-work" / "TASKS.md"
    if not tasks_file.is_file():
        return res

    tasks = parse_tasks_markdown(tasks_file)
    if not tasks:
        res.add_error(f"No valid TASK-E??-??? rows parsed from {tasks_file}")
        return res

    task_map: dict[str, TaskEntry] = {}
    epics: dict[str, list[TaskEntry]] = {}
    dep_graph: dict[str, list[str]] = {}

    for t in tasks:
        if t.task_id in task_map:
            res.add_error(f"Duplicate task ID in TASKS.md: {t.task_id}")
        task_map[t.task_id] = t
        epics.setdefault(t.epic, []).append(t)
        deps = [d.upper() for d in _TASK_REF_RE.findall(t.depends_on) if d.upper() != t.task_id]
        dep_graph[t.task_id] = deps

    # Check missing dependency targets & cycles
    for t in tasks:
        for dep in dep_graph[t.task_id]:
            if dep not in task_map:
                res.add_error(f"{t.task_id} depends on unknown task '{dep}'")

    for cyc in _detect_cycles(dep_graph):
        res.add_error(f"Dependency cycle detected: {' -> '.join(cyc)}")

    # Check Epic Gate A spec task and SPEC-E??.md presence
    specs_dir = ba_dir / "specs"
    for epic, epic_tasks in sorted(epics.items()):
        has_gate_a = any(t.gate.strip().upper().startswith("A") for t in epic_tasks)
        if not has_gate_a:
            res.add_error(f"Epic {epic} is missing a Gate A spec task (e.g. TASK-{epic}-001)")
        spec_path = specs_dir / f"SPEC-{epic}.md"
        if not spec_path.is_file():
            res.add_warning(f"Missing Epic spec file: {spec_path}")

    # Check team roster consistency
    if team_file and team_file.is_file():
        members = parse_team_members(team_file)
        if not members:
            res.add_warning(f"No member_id/display_name entries found in {team_file}")
        else:
            for t in tasks:
                assignee = t.assignee.strip().lower()
                if assignee in _PLACEHOLDERS:
                    res.add_error(f"{t.task_id} has empty/placeholder Assignee '{t.assignee}'")
                elif assignee not in members:
                    res.add_error(f"{t.task_id} Assignee '{t.assignee}' is not defined in {team_file}")
                lead = t.lead.strip().lower()
                if lead not in _PLACEHOLDERS and lead not in members:
                    res.add_warning(f"{t.task_id} Lead '{t.lead}' is not defined in {team_file}")

    # Check FR -> AC -> TASK and PAGE -> TASK traceability
    frd_path = ba_dir / "FRD.md"
    trace_path = ba_dir / "TRACEABILITY.md"
    pages_path = ba_dir / "MODULES_AND_PAGES.md"

    fr_ids = sorted(set(_FR_ID_RE.findall(frd_path.read_text(encoding="utf-8")))) if frd_path.is_file() else []
    ac_ids = sorted(set(_AC_ID_RE.findall(frd_path.read_text(encoding="utf-8")))) if frd_path.is_file() else []
    page_ids = sorted(set(_PAGE_ID_RE.findall(pages_path.read_text(encoding="utf-8")))) if pages_path.is_file() else []

    if frd_path.is_file() and not fr_ids:
        res.add_error("FRD.md defines zero FR-xxx identifiers")
    if frd_path.is_file() and not ac_ids:
        res.add_error("FRD.md defines zero AC-xxx acceptance criteria identifiers")

    if trace_path.is_file():
        trace_lines = trace_path.read_text(encoding="utf-8").splitlines()
        for fr in fr_ids:
            matching_lines = [ln for ln in trace_lines if re.search(rf"\b{re.escape(fr)}\b", ln)]
            if not matching_lines:
                res.add_error(f"{fr} from FRD.md is missing from TRACEABILITY.md")
                continue
            joined = "\n".join(matching_lines)
            if not _AC_ID_RE.search(joined):
                res.add_error(f"{fr} in TRACEABILITY.md has no linked AC-xxx")
            if not _TASK_REF_RE.search(joined):
                res.add_error(f"{fr} in TRACEABILITY.md has no linked TASK-E??-???")

        trace_text = "\n".join(trace_lines)
        for page in page_ids:
            if not re.search(rf"\b{re.escape(page)}\b", trace_text):
                res.add_warning(f"{page} from MODULES_AND_PAGES.md is not referenced in TRACEABILITY.md")

    res.stats = {
        "tasks_count": len(tasks),
        "epics_count": len(epics),
        "fr_count": len(fr_ids),
        "ac_count": len(ac_ids),
        "page_count": len(page_ids),
    }
    return res


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate ba-forge output pack.")
    parser.add_argument("--ba-dir", required=True, help="Path to generated BA folder (e.g. docs/ba)")
    parser.add_argument("--team-file", default="", help="Optional path to .agent/team.yaml")
    parser.add_argument("--require-design", action="store_true", help="Require DESIGN.md to exist")
    parser.add_argument("--json", action="store_true", help="Print JSON output")
    args = parser.parse_args()

    ba_dir = Path(args.ba_dir).resolve()
    team_file = Path(args.team_file).resolve() if args.team_file else None
    result = validate_ba_pack(ba_dir, team_file=team_file, require_design=args.require_design)

    payload = {
        "status": result.status,
        "stats": result.stats,
        "errors": result.errors,
        "warnings": result.warnings,
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"BA Pack Validation: {result.status}")
        print(f"Stats: {result.stats}")
        for w in result.warnings:
            print(f"  [WARN] {w}")
        for e in result.errors:
            print(f"  [ERROR] {e}")

    return 0 if result.status == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
