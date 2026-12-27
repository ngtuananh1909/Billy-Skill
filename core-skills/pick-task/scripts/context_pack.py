#!/usr/bin/env python3
"""Build a bounded reading pack for one task instead of reading whole ledger files.

Reading TASKS.md (89 KB), DECISIONS.md (76 KB) and KNOWLEDGE_MAP.json (70 KB) in full cost roughly
60 000 tokens before the first line of code. This script prints only what the task needs:

* the task row and the rows of its dependencies (with their status, so blockers are visible);
* the list of tasks in its epic, one line each;
* the SPEC outline and acceptance-criteria ids, and whether the SPEC digest is still the approved one;
* the DECISIONS, QUESTIONS and HANDOFF entries that name the task, its dependencies or its SPEC;
* the knowledge-base files to read (core pack plus the routes for the repositories it touches), with
  entries that are overdue or not approved flagged STALE;
* a KB_READ_RECEIPT filled from the same facts.

The pack stays inside a byte budget (default 40 000). The task row, the header and the receipt are never
dropped; everything else is added in priority order. Whatever does not fit is counted, the first 12 ids
are listed, and a blocking question that was cut still makes the receipt say ASK_USER.
Python 3.10+, standard library only.

Exit codes: 0 pack printed, 2 usage error or unknown task.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import datetime
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from workspace_state import (  # noqa: E402
    TaskRow,
    config_repos_for,
    dec_sections,
    find_task_row,
    find_workspace_root,
    load_project_config,
    parse_task_rows,
    repos_for,
    sha256_file,
    spec_approval_state,
    spec_ids,
)

DEFAULT_MAX_BYTES = 40000
ENTRY_CAP_BYTES = 1800
EPIC_DESCRIPTION_CHARS = 90
OMITTED_LISTED = 12

# Task type of the KNOWLEDGE_MAP routes that each repository role implies.
ROLE_TASK_TYPE = {
    "backend": "backend",
    "frontend": "frontend",
    "gateway": "gateway",
    "ai": "ai",
    "tooling": "operations",
}
_AC_RE = re.compile(r"AC-[A-Z0-9]+(?:-[A-Z0-9]+)*-\d+")
_BLOCKING_RE = re.compile(r"Blocking\*{0,2}\s*:\s*\**\s*(yes|true)\b|Status\*{0,2}\s*:\s*\**\s*(BLOCKING|BLOCKED)\b", re.IGNORECASE)
_TASK_ID_IN_TEXT = re.compile(
    r"TASK-(?:(?:AD|BUG|HF|CH)-\d{8}-[0-9a-f]{4}|(?!(?:AD|BUG|HF|CH)-\d{8}-[0-9a-f]{4})[A-Z0-9]+-\d+)"
)


class PackError(Exception):
    """The pack cannot be built (unknown task, missing ledger)."""


@dataclass
class ContextPack:
    markdown: str
    bytes: int
    omitted: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    included_decisions: list[str] = field(default_factory=list)
    included_questions: list[str] = field(default_factory=list)
    kb_files: list[str] = field(default_factory=list)
    receipt: str = ""


@dataclass
class Unit:
    """One optional piece of the pack: it is included whole or listed as omitted."""

    key: str  # sort key inside its section
    section: str
    text: str
    label: str  # id shown when omitted
    meta: dict = field(default_factory=dict)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def _clip(text: str, limit: int) -> str:
    raw = text.strip()
    if len(raw.encode("utf-8")) <= limit:
        return raw
    clipped = raw.encode("utf-8")[:limit].decode("utf-8", "ignore").rstrip()
    return clipped + "\n…(truncated; the full entry is in the source file)"


def _mentions(task_id: str, text: str) -> bool:
    return re.search(rf"(?<![A-Z0-9-]){re.escape(task_id)}(?!\w)", text) is not None


# Parsing the ledgers ---------------------------------------------------------------------


def _dependencies(row: TaskRow, rows: dict[str, TaskRow]) -> list[str]:
    found = []
    for task_id in _TASK_ID_IN_TEXT.findall(row.depends_on):
        if task_id != row.task_id and task_id not in found:
            found.append(task_id)
    return found


def _split_entries(text: str, heading_re: re.Pattern[str]) -> list[tuple[str, str, str]]:
    """(id, heading line, body) sections of a ledger whose entries start with a matching heading."""
    matches = list(heading_re.finditer(text))
    entries = []
    for position, match in enumerate(matches):
        end = matches[position + 1].start() if position + 1 < len(matches) else len(text)
        following = re.search(r"^#{1,3}\s", text[match.end():end], re.MULTILINE)
        if following:
            end = match.end() + following.start()
        entries.append((match.group(1), match.group(0).strip(), text[match.end():end].strip()))
    return entries


def _relevance(task_id: str, dependencies: list[str], spec: list[str], heading: str, body: str) -> tuple[int, int] | None:
    """(tier, -score) of a DECISIONS entry: 0 names the task, 1 a dependency, 2 the SPEC, or None."""
    text = heading + "\n" + body
    if _mentions(task_id, text):
        affected = re.search(r"^- \*\*Affected\*\*:.*$", body, re.MULTILINE)
        score = (2 if _mentions(task_id, heading) else 0) + (2 if affected and _mentions(task_id, affected.group(0)) else 0) + 1
        return 0, -score
    if any(_mentions(dep, text) for dep in dependencies):
        score = sum(2 for dep in dependencies if _mentions(dep, heading)) + 1
        return 1, -score
    if any(re.search(rf"(?<![A-Z0-9-]){re.escape(s)}(?![-A-Z0-9])", heading) for s in spec):
        return 2, -1
    return None


# Sections -------------------------------------------------------------------------------------


def _task_section(row: TaskRow) -> str:
    lines = [
        "## Task",
        f"- **{row.task_id}**: {row.description}",
        f"- Repo: {row.repo} | Gate: {row.gate} | Status: {row.status} | Lead: {row.lead} | Assignee: {row.assignee}",
        f"- Depends on: {row.depends_on}",
        f"- Spec: {row.spec} | Branch: {row.branch}",
    ]
    if row.details:
        lines.append(f"- Details: {row.details}")
    return "\n".join(lines)


def _dependency_section(dependencies: list[str], rows: dict[str, TaskRow]) -> str:
    if not dependencies:
        return "## Dependencies\nNo task ids in the Depends-on cell (free-text dependencies are not resolved)."
    lines = ["## Dependencies"]
    for dep in dependencies:
        dep_row = rows.get(dep)
        if dep_row is None:
            lines.append(f"- `{dep}`: not found in the ledger")
        else:
            lines.append(f"- `{dep}` {dep_row.status}: {dep_row.description[:EPIC_DESCRIPTION_CHARS]} ({dep_row.repo})")
    return "\n".join(lines)


def _epic_section(row: TaskRow, rows: list[TaskRow], tasks_text: str) -> str:
    epic = row.task_id.split("-")[1] if row.task_id.count("-") >= 2 else ""
    title_match = re.search(rf"^##\s+{re.escape(epic)}\s+—\s+(.+)$", tasks_text, re.MULTILINE)
    heading = f"## Epic {epic}" + (f" — {title_match.group(1).strip()}" if title_match else "")
    lines = [heading]
    for other in rows:
        if other.task_id.startswith(f"TASK-{epic}-"):
            lines.append(f"- `{other.task_id}` {other.status}: {other.description[:EPIC_DESCRIPTION_CHARS]}")
    return "\n".join(lines)


def _spec_section(row: TaskRow, docs: Path, decisions: str) -> tuple[str, str, list[str]]:
    """(core text with binding and AC ids, outline text, conflict notes)."""
    ids = spec_ids(row.spec)
    if not ids:
        return "## SPEC\nThe task names no SPEC (Spec cell: " + (row.spec or "empty") + ").", "", []
    core, outline, conflicts = ["## SPEC"], ["## SPEC outline"], []
    # "A" and "A (owner approval)" write the SPEC; "A-ext (security review)" consumes one.
    writes_the_spec = bool(re.fullmatch(r"A(\s*\(.*\))?", row.gate.strip(), re.IGNORECASE))
    if writes_the_spec:
        core.append("- Gate A task: the SPEC is this task's own output, so a missing or unapproved SPEC is expected and is not a conflict.")
    for spec_id in ids:
        path = docs / "specs" / f"{spec_id}.md"
        if not path.is_file():
            core.append(f"- {spec_id}: SPEC file missing: specs/{spec_id}.md")
            if not writes_the_spec:
                conflicts.append(f"{spec_id} file is missing")
            continue
        state, dec = spec_approval_state(decisions, spec_id, sha256_file(path))
        status = f"{state} ({dec})" if dec else state
        core.append(f"- {spec_id}: binding {status}; file `specs/{spec_id}.md`")
        if state in ("CHANGED_AFTER_APPROVAL", "NOT_APPROVED", "UNBOUND_AFTER_BINDING") and not writes_the_spec:
            conflicts.append(f"{spec_id} is {state}")
        text = path.read_text(encoding="utf-8")
        headings = [line.strip() for line in text.splitlines() if re.match(r"^#{1,2}\s+\S", line)]
        acs: dict[str, str] = {}
        for line in text.splitlines():
            for ac in _AC_RE.findall(line):
                acs.setdefault(ac, re.sub(r"[*`]", "", line).strip(" -")[:110])
        if acs:
            core.append("  - Acceptance criteria: " + "; ".join(acs))
        outline.append(f"{spec_id}:")
        outline.extend(f"- {heading}" for heading in headings)
    return "\n".join(core), "\n".join(outline) if len(outline) > 1 else "", conflicts


def _kb_section(
    workspace: Path,
    row: TaskRow,
    extra_domains: list[str],
    today: str,
    kb_root: str = "",
    repo_names: list[str] | None = None,
) -> tuple[str, list[str], list[str], list[str], list[str]]:
    """(markdown, kb files, stale notes, core files, entry summaries)."""
    if not kb_root:
        return "## Knowledge base\nNo knowledge base configured in .agent/team.yaml.", [], [], [], []
    map_path = workspace / kb_root / "KNOWLEDGE_MAP.json"
    if not map_path.is_file():
        return f"## Knowledge base\n{kb_root}/KNOWLEDGE_MAP.json not found; read {kb_root}/START_HERE.md directly.", [], ["KNOWLEDGE_MAP.json not found"], [], []
    try:
        knowledge = json.loads(map_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return f"## Knowledge base\n{kb_root}/KNOWLEDGE_MAP.json is unreadable.", [], ["KNOWLEDGE_MAP.json unreadable"], [], []
    entries = {e.get("path"): e for e in knowledge.get("entries", [])}
    core = list(knowledge.get("core_pack", []))
    paths = list(core)
    cfg = load_project_config(workspace)
    resolved_repos = repo_names if repo_names is not None else config_repos_for(row.repo, cfg)
    role_by_name = {r.name: r.role.lower() for r in cfg.repositories if r.name and r.role}
    task_types = [
        ROLE_TASK_TYPE[role_by_name.get(r, r.lower())]
        for r in resolved_repos
        if role_by_name.get(r, r.lower()) in ROLE_TASK_TYPE
    ] + list(extra_domains)
    for repo in resolved_repos:
        paths.extend(knowledge.get("repository_routes", {}).get(repo, []))
    for task_type in task_types:
        paths.extend(knowledge.get("task_type_routes", {}).get(task_type, {}).get("required_domains", []))
    ordered = list(dict.fromkeys(paths))
    lines = ["## Knowledge base (read these; the whole map is not needed)"]
    stale, summaries = [], []
    for path in ordered:
        entry = entries.get(path)
        if entry is None:
            lines.append(f"- `{path}` UNREGISTERED in the map")
            stale.append(f"{path} is not registered")
            continue
        kb_id, status, reviewed, due = entry["kb_id"], entry.get("status", "?"), entry.get("last_reviewed_at", "?"), entry.get("review_due_at", "")
        flag = ""
        if status != "approved":
            flag = f" STALE (status {status})"
        elif due and due < today:
            flag = f" STALE (review overdue since {due})"
        if flag:
            stale.append(f"{kb_id}{flag.replace(' STALE', '')}")
        lines.append(f"- {kb_id} `{path}` ({status}, reviewed {reviewed}){flag}")
        summaries.append(f"{kb_id} ({status}, reviewed {reviewed})")
    return "\n".join(lines), ordered, stale, core, summaries


def _receipt(
    task: TaskRow,
    core: list[str],
    kb_files: list[str],
    spec_list: list[str],
    decisions: list[str],
    questions: list[str],
    blocking: list[str],
    stale: list[str],
    conflicts: list[str],
    missing: list[str],
    summaries: list[str],
    omitted_count: int,
) -> str:
    domain_files = [f for f in kb_files if f not in core]
    sources = ["agent-work/TASKS.md"]
    sources += [f"specs/{s}.md" for s in spec_list]
    if decisions:
        sources.append("agent-work/DECISIONS.md (" + ", ".join(decisions) + ")")
    if questions:
        sources.append("agent-work/QUESTIONS.md (" + ", ".join(questions) + ")")
    problems = []
    if blocking:
        problems.append("blocking question(s) " + ", ".join(blocking))
    problems += [f"stale KB: {item}" for item in stale]
    problems += conflicts
    problems += [f"{name} not found" for name in missing]
    if omitted_count:
        problems.append(f"{omitted_count} pack entries omitted for the byte budget (read the sources if they matter)")
    decision = "ASK_USER" if (blocking or stale or conflicts) else "PROCEED"
    lines = [
        "KB_READ_RECEIPT",
        f"- Task: {task.task_id} ({task.description[:70]})",
        f"- Core pack: {', '.join(core) if core else 'not resolved'}",
        f"- Domain pack: {', '.join(domain_files) if domain_files else 'none resolved'}",
        f"- Authoritative task/spec sources: {', '.join(sources)}",
        f"- Knowledge versions/statuses: {'; '.join(summaries) if summaries else 'not resolved'}",
        f"- Conflicts or missing knowledge: {'; '.join(problems) if problems else 'none'}",
        f"- Decision: {decision}",
    ]
    return "\n".join(lines)


# Building the pack ----------------------------------------------------------------------------


def build_pack(
    workspace: Path,
    task_id: str,
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
    today: str | None = None,
    extra_domains: list[str] | tuple[str, ...] = (),
) -> ContextPack:
    cfg = load_project_config(workspace)
    if cfg.source == "missing":
        raise PackError(
            f"No .agent/team.yaml or task ledger found under {workspace}; "
            "scan workspace, ask user for project config, and write .agent/team.yaml first."
        )
    docs = cfg.docs_path(workspace)
    work = docs / "agent-work"
    tasks_path = work / "TASKS.md"
    if not tasks_path.is_file():
        raise PackError(f"{tasks_path} not found; verify docs_root in .agent/team.yaml")
    row = find_task_row(tasks_path, task_id)
    if row is None:
        raise PackError(f"{task_id} not found in the ledger (matched on the Task cell)")
    today = today or datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    tasks_text = tasks_path.read_text(encoding="utf-8")
    all_rows = parse_task_rows(tasks_text)
    by_id = {r.task_id: r for r in all_rows}
    dependencies = _dependencies(row, by_id)

    decisions_text, questions_text, handoff_text = (_read(work / n) for n in ("DECISIONS.md", "QUESTIONS.md", "HANDOFF.md"))
    missing = [name for name in ("DECISIONS.md", "QUESTIONS.md", "HANDOFF.md") if not (work / name).is_file()]
    spec_core, spec_outline, spec_conflicts = _spec_section(row, docs, decisions_text)
    kb_text, kb_files, stale, core, summaries = _kb_section(
        workspace,
        row,
        list(extra_domains),
        today,
        kb_root=cfg.kb_root,
        repo_names=config_repos_for(row.repo, cfg),
    )
    spec_list = spec_ids(row.spec)

    units: list[Unit] = []

    def add(section: str, key: str, text: str, label: str, **meta) -> None:
        units.append(Unit(key, section, text, label, dict(meta)))

    # Priority order of the optional units (earlier = kept first).
    add("deps", "0", _dependency_section(dependencies, by_id), "section: dependencies")
    add("spec", "0", spec_core, "section: SPEC binding and acceptance criteria")
    add("kb", "0", kb_text, "section: knowledge-base files")

    question_entries = []
    for q_id, heading, body in _split_entries(questions_text, re.compile(r"^###\s+(Q-\d+)\b.*$", re.MULTILINE)):
        if _mentions(task_id, heading + "\n" + body):
            blocking = bool(_BLOCKING_RE.search(body))
            question_entries.append((q_id, heading, body, blocking))
    for q_id, heading, body, blocking in sorted(question_entries, key=lambda item: (not item[3], item[0])):
        flag = "BLOCKING " if blocking else ""
        add("questions", q_id, f"#### {flag}{heading.lstrip('# ').strip()}\n{_clip(body, ENTRY_CAP_BYTES)}", q_id, id=q_id, blocking=blocking)

    ranked = []
    for dec_id, heading, body in dec_sections(decisions_text):
        relevance = _relevance(task_id, dependencies, spec_list, heading, body)
        if relevance:
            ranked.append((relevance, -int(re.sub(r"\D", "", dec_id) or 0), dec_id, heading, body))
    for _relevance_key, _number, dec_id, heading, body in sorted(ranked, key=lambda item: (item[0], item[1])):
        add("decisions", dec_id, f"#### {heading.lstrip('# ').strip()}\n{_clip(body, ENTRY_CAP_BYTES)}", dec_id, id=dec_id)

    hand = _split_entries(handoff_text, re.compile(r"^##\s+(\d{4}-\d{2}-\d{2})\b.*$", re.MULTILINE))
    for index, (date, heading, body) in enumerate(hand):
        if index == 0 or _mentions(task_id, heading + "\n" + body):
            add("handoff", f"{index:04d}", f"#### {heading.lstrip('# ').strip()}\n{_clip(body, ENTRY_CAP_BYTES)}", f"HANDOFF {date}", id=date)

    add("epic", "0", _epic_section(row, all_rows, tasks_text), "section: epic task list")
    if spec_outline:
        add("outline", "0", spec_outline, "section: SPEC outline")

    header = f"# Context pack for {task_id}\nGenerated {today}. Sources are read-only slices of the docs and knowledge base repos; open the source file when a slice is cut."
    if missing:
        header += "\nSources not found: " + ", ".join(f"agent-work/{name}" for name in missing) + "."
    task_text = _task_section(row)
    section_order = ["deps", "spec", "outline", "kb", "epic", "questions", "decisions", "handoff"]
    section_titles = {"questions": "## Open questions about this task", "decisions": "## Decisions that apply", "handoff": "## Handoff notes"}

    def render(included: list[Unit]) -> tuple[str, ContextPack]:
        included_keys = {id(u) for u in included}
        omitted = [u.label for u in units if id(u) not in included_keys]
        decisions = [u.meta["id"] for u in included if u.section == "decisions"]
        questions = sorted(u.meta["id"] for u in included if u.section == "questions")
        # A blocking question stops the receipt even when the byte budget left it out of the pack.
        blocking = sorted(u.meta["id"] for u in units if u.section == "questions" and u.meta["blocking"])
        receipt = _receipt(row, core, kb_files, spec_list, decisions, questions, blocking, stale, spec_conflicts, missing, summaries, len(omitted))
        parts = [header, task_text]
        for section in section_order:
            members = [u for u in included if u.section == section]
            if not members:
                continue
            if section in section_titles:
                parts.append(section_titles[section])
            parts.extend(u.text for u in members)
        if omitted:
            shown = ", ".join(omitted[:OMITTED_LISTED]) + (f" and {len(omitted) - OMITTED_LISTED} more" if len(omitted) > OMITTED_LISTED else "")
            parts.append(f"## Omitted\n{len(omitted)} entries omitted for the byte budget: {shown}.")
        parts.append("## KB_READ_RECEIPT (fill in 'Conflicts' before relying on it)\n```text\n" + receipt + "\n```")
        markdown = "\n\n".join(parts) + "\n"
        pack = ContextPack(
            markdown=markdown,
            bytes=len(markdown.encode("utf-8")),
            omitted=omitted,
            dependencies=dependencies,
            included_decisions=decisions,
            included_questions=questions,
            kb_files=kb_files,
            receipt=receipt,
        )
        return markdown, pack

    included: list[Unit] = []
    for unit in units:
        _text, candidate = render(included + [unit])
        if candidate.bytes <= max_bytes:
            included.append(unit)
    _text, pack = render(included)
    # sort units inside each section so the output order is stable (priority order is already stable)
    return pack


# Command line ---------------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--task-id", required=True, help="Task ID, e.g. TASK-E03-010")
    parser.add_argument("--workspace", type=Path, default=None, help="Workspace root (default: found from the current directory)")
    parser.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_BYTES, help=f"Byte budget (default {DEFAULT_MAX_BYTES})")
    parser.add_argument("--extra-domain", action="append", default=[], metavar="TASK_TYPE", help="Also read the KB route of this task type, e.g. security (repeatable)")
    parser.add_argument("--output", type=Path, default=None, help="Write the pack to this file instead of stdout")
    args = parser.parse_args()
    workspace = args.workspace.resolve() if args.workspace else find_workspace_root()
    try:
        pack = build_pack(workspace, args.task_id, max_bytes=args.max_bytes, extra_domains=args.extra_domain)
    except PackError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(pack.markdown, encoding="utf-8")
        print(f"Wrote {pack.bytes} bytes to {args.output} ({len(pack.omitted)} entries omitted)", file=sys.stderr)
    else:
        sys.stdout.write(pack.markdown)
    return 0


if __name__ == "__main__":
    sys.exit(main())
