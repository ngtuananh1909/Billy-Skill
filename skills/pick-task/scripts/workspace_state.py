#!/usr/bin/env python3
"""Shared workspace helpers for the Smart5 pick-task and audit-task skills.

One reader for the ledger (TASKS.md), the Repo and Spec cells, the approval
digests recorded in DECISIONS.md, plan front matter, git change sets and the
single "pre-existing finding" predicate. Both skills ship a byte-identical copy
(tests/test_shared_scripts.py enforces parity). Python 3.10+, standard library
only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import fnmatch
import hashlib
import json
from pathlib import Path
import re
import subprocess

# Ledger ----------------------------------------------------------------------

# Raw `line.split("|")` index of every column in the default (header-less) layout.
# Index 0 is the text before the first pipe, so "task" is 1.
DEFAULT_COLUMNS = {
    "task": 1,
    "repo": 2,
    "description": 3,
    "depends_on": 4,
    "spec": 5,
    "gate": 6,
    "status": 7,
    "lead": 8,
    "assignee": 9,
    "support": 10,
    "branch": 11,
    "audit_status": 12,
    "test_evidence": 13,
    "updated": 14,
    "details": 15,
}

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
    "spec": "spec",
    "gate": "gate",
    "status": "status",
    "lead": "lead",
    "assignee": "assignee",
    "support": "support",
    "branch": "branch",
    "audit status": "audit_status",
    "test evidence": "test_evidence",
    "updated": "updated",
    "chi tiết & đầu ra (vi)": "details",
    "details": "details",
}

_TASK_ID_RE = re.compile(r"^TASK-[A-Z0-9]+-\d+$", re.IGNORECASE)
_SEPARATOR_CELL_RE = re.compile(r"^:?-+:?$")
_MIN_CELLS = 7


@dataclass
class TaskRow:
    """One ledger row. `columns` maps a field to its raw `line.split("|")` index."""

    task_id: str
    repo: str = ""
    description: str = ""
    depends_on: str = ""
    spec: str = ""
    gate: str = ""
    status: str = "BACKLOG"
    raw_status: str = ""
    lead: str = ""
    assignee: str = ""
    support: str = ""
    branch: str = ""
    audit_status: str = ""
    test_evidence: str = ""
    updated: str = ""
    details: str = ""
    line_index: int = -1
    columns: dict[str, int] = field(default_factory=dict)


def normalize_status(raw: str | None) -> str:
    """Return the canonical status name for a ledger cell such as '🧪 IMPLEMENTED_AWAITING_AUDIT'."""
    if raw is None:
        return "BACKLOG"
    cleaned = re.sub(r"^[^\w]+", "", raw.replace("`", "").strip()).strip().upper()
    cleaned = re.sub(r"\s+", "_", cleaned)
    return cleaned or "BACKLOG"


def _read(source: str | Path) -> str:
    if isinstance(source, Path):
        return source.read_text(encoding="utf-8")
    return source


def parse_task_rows(source: str | Path) -> list[TaskRow]:
    """Parse every task row, honouring the closest preceding header row of its section."""
    rows: list[TaskRow] = []
    columns = dict(DEFAULT_COLUMNS)
    for line_index, line in enumerate(_read(source).splitlines()):
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        parts = stripped.split("|")
        cells = [part.strip() for part in parts[1:-1]] if stripped.endswith("|") else [
            part.strip() for part in parts[1:]
        ]
        if not cells or all(_SEPARATOR_CELL_RE.match(cell) for cell in cells):
            continue
        if cells[0].lower() in {"task", "task id", "task_id", "# task", "mã task"}:
            columns = {}
            for raw_index, name in enumerate(cells, start=1):
                key = _HEADER_KEYS.get(name.lower())
                if key and key not in columns:
                    columns[key] = raw_index
            continue
        if not _TASK_ID_RE.match(cells[0]) or len(cells) < _MIN_CELLS:
            continue

        def cell(key: str, parts: list[str] = parts) -> str:
            index = columns.get(key)
            if index is None or index >= len(parts):
                return ""
            return parts[index].strip()

        raw_status = cell("status")
        rows.append(
            TaskRow(
                task_id=cells[0],
                repo=cell("repo"),
                description=cell("description"),
                depends_on=cell("depends_on"),
                spec=cell("spec"),
                gate=cell("gate"),
                status=normalize_status(raw_status),
                raw_status=raw_status,
                lead=cell("lead"),
                assignee=cell("assignee"),
                support=cell("support"),
                branch=cell("branch"),
                audit_status=cell("audit_status"),
                test_evidence=cell("test_evidence"),
                updated=cell("updated"),
                details=cell("details"),
                line_index=line_index,
                columns=dict(columns),
            )
        )
    return rows


def find_task_row(source: str | Path, task_id: str) -> TaskRow | None:
    """Return the row whose Task cell equals `task_id`; mentions in other cells never match."""
    wanted = task_id.strip().upper()
    for row in parse_task_rows(source):
        if row.task_id.upper() == wanted:
            return row
    return None


# Repo and Spec cells -----------------------------------------------------------

REPO_BACKEND = "smart5-backend"
REPO_FRONTEND = "smart5-frontend"
REPO_GATEWAY = "smart5-gateway"
REPO_DOCS = "smart5-docs"
REPO_KB = "smart5-kb"
REPO_SKILL = "Smart5-Skill"


def repos_for(repo_cell: str | None) -> list[str]:
    """Map a ledger Repo cell to repository directory names. Every keyword counts, not the first."""
    low = (repo_cell or "").lower()
    if re.search(r"\ball\b", low):
        return [REPO_BACKEND, REPO_FRONTEND, REPO_GATEWAY, REPO_DOCS]
    found: list[str] = []
    if "backend" in low:
        found.append(REPO_BACKEND)
    if "frontend" in low:
        found.append(REPO_FRONTEND)
    if "gateway" in low:
        found.append(REPO_GATEWAY)
    if "docs" in low or "primary repo" in low:
        found.append(REPO_DOCS)
    if re.search(r"\bkb\b", low) or "smart5-kb" in low:
        found.append(REPO_KB)
    if "tooling" in low or "skill" in low:
        found.append(REPO_SKILL)
    return found or [REPO_DOCS]


_NO_SPEC_VALUES = {"", "—", "–", "-", "none", "null", "n/a", "na"}
_SPEC_ID_RE = re.compile(r"SPEC-E\d{2}(?:-[A-Z0-9]+)*")


def spec_ids(spec_cell: str | None) -> list[str]:
    """Return the SPEC ids named by a ledger Spec cell. '—', 'None' and 'TBD…' name no SPEC."""
    value = (spec_cell or "").strip().strip("`").strip()
    if value.lower() in _NO_SPEC_VALUES or value.lower().startswith("tbd"):
        return []
    ids: list[str] = []
    for found in _SPEC_ID_RE.findall(value):
        if found not in ids:
            ids.append(found)
    return ids


def spec_paths(spec_cell: str | None, docs_root: Path) -> list[Path]:
    return [docs_root / "specs" / f"{spec_id}.md" for spec_id in spec_ids(spec_cell)]


# Hashes and approval digests -----------------------------------------------------


def sha256_file(path: Path) -> str:
    """SHA-256 of the file bytes, or '' when the file does not exist."""
    if not path.is_file():
        return ""
    return hashlib.sha256(path.read_bytes()).hexdigest()


_DEC_HEADING_RE = re.compile(r"^###\s+(DEC-AW-\d+)\b[^\n]*", re.MULTILINE)
_HEX64_RE = re.compile(r"[0-9a-f]{64}")


def dec_sections(decisions_text: str) -> list[tuple[str, str, str]]:
    """Split DECISIONS.md into (dec_id, heading line, body) sections, in file order."""
    headings = list(_DEC_HEADING_RE.finditer(decisions_text))
    sections = []
    for position, heading in enumerate(headings):
        end = headings[position + 1].start() if position + 1 < len(headings) else len(decisions_text)
        sections.append((heading.group(1), heading.group(0), decisions_text[heading.end() : end]))
    return sections


def _binding_pattern(kind: str) -> re.Pattern[str]:
    return re.compile(rf"{kind}_content_sha256\s*:\s*`?([0-9a-fA-F]{{64}})")


def find_digest_binding(decisions_text: str, kind: str, digest: str) -> str | None:
    """Return the DEC id whose entry binds `<kind>_content_sha256: <digest>`, or None.

    `kind` is 'plan' or 'spec'. The digest is compared case-insensitively. Every section is
    searched, so a heading id that appears twice (DEC-AW-030) cannot hide a binding.
    """
    if kind not in {"plan", "spec"}:
        raise ValueError(f"kind must be 'plan' or 'spec', got {kind!r}")
    wanted = (digest or "").strip().lower()
    if not _HEX64_RE.fullmatch(wanted):
        return None
    binding = _binding_pattern(kind)
    for dec_id, _heading, body in dec_sections(decisions_text):
        for match in binding.finditer(body):
            if match.group(1).lower() == wanted:
                return dec_id
    return None


# DEC-AW-008 introduced the external `spec_content_sha256` binding; earlier approvals have no digest to compare.
DIGEST_BINDING_SINCE = 8


def spec_approval_state(decisions_text: str, spec_id: str, current_digest: str) -> tuple[str, str]:
    """Classify the Gate A record of a SPEC as (state, dec_id).

    BOUND                  the current file digest is recorded in DECISIONS.md
    CHANGED_AFTER_APPROVAL an approval entry records a digest, but the file no longer matches it
    LEGACY_UNBOUND         approved before external digest binding existed (DEC-AW-001 to DEC-AW-007)
    UNBOUND_AFTER_BINDING  approved from DEC-AW-008 on, which requires a digest, but none is recorded
    NOT_APPROVED           no approval entry names this SPEC
    """
    bound = find_digest_binding(decisions_text, "spec", current_digest)
    if bound:
        return "BOUND", bound
    named = re.compile(rf"(?<![A-Z0-9-]){re.escape(spec_id)}(?![-A-Z0-9])")
    binding = _binding_pattern("spec")
    approvals = [
        (dec_id, bool(binding.search(body)))
        for dec_id, heading, body in dec_sections(decisions_text)
        if named.search(heading) and re.search(r"approv", heading, re.IGNORECASE)
    ]
    if not approvals:
        return "NOT_APPROVED", ""
    dec_id = approvals[-1][0]
    if any(has_digest for _id, has_digest in approvals):
        return "CHANGED_AFTER_APPROVAL", dec_id
    number = int(re.search(r"\d+", dec_id).group(0))
    if number >= DIGEST_BINDING_SINCE:
        return "UNBOUND_AFTER_BINDING", dec_id
    return "LEGACY_UNBOUND", dec_id


# Plan header ---------------------------------------------------------------------


@dataclass
class PlanHeader:
    has_header: bool = False
    task_id: str = ""
    classification: str = ""
    repos: list[str] = field(default_factory=list)
    declared_files: list[str] = field(default_factory=list)
    kb_impact: str = ""
    kb_files: list[str] = field(default_factory=list)
    new_dependencies: str = ""
    pg_container: str = ""
    raw: dict[str, str] = field(default_factory=dict)


# Legacy plans write the declaration as plain text, a bullet, bold, in code ticks or as a quote.
_KB_IMPACT_LINE_RE = re.compile(
    r"^[ \t>*`\-]*KB Impact[ \t*`]*:[ \t*`]*(NONE|VERIFY_ONLY|UPDATE_REQUIRED)\b", re.MULTILINE
)
_CLASS_RANK = ("LIGHT", "MEDIUM", "HEAVY", "CRITICAL")
_KB_IMPACT_RANK = ("", "NONE", "VERIFY_ONLY", "UPDATE_REQUIRED")
_INLINE_COMMENT_RE = re.compile(r"\s+#")


def _header_value(value: str) -> str:
    """A flat front-matter value without its trailing ` # comment`."""
    return _INLINE_COMMENT_RE.split(value.strip(), maxsplit=1)[0].strip()


def _split_list(value: str) -> list[str]:
    inner = value.strip()
    if inner.startswith("[") and inner.endswith("]"):
        inner = inner[1:-1]
    return [item.strip() for item in inner.split(",") if item.strip()]


def read_plan_header(plan_text: str) -> PlanHeader:
    """Parse flat `key: value` front matter. A plan without it still yields its `KB Impact:` line."""
    text = plan_text.lstrip("\ufeff")
    header = PlanHeader()
    lines = text.split("\n")
    if lines and lines[0].strip() == "---":
        for end, line in enumerate(lines[1:], start=1):
            if line.strip() == "---":
                raw: dict[str, str] = {}
                for item in lines[1:end]:
                    key, separator, value = item.partition(":")
                    if separator and key.strip():
                        raw[key.strip()] = _header_value(value)
                header = PlanHeader(
                    has_header=True,
                    task_id=raw.get("task_id", ""),
                    classification=raw.get("classification", "").upper(),
                    repos=_split_list(raw.get("repos", "")),
                    declared_files=_split_list(raw.get("declared_files", "")),
                    kb_impact=raw.get("kb_impact", "").upper(),
                    kb_files=_split_list(raw.get("kb_files", "")),
                    new_dependencies=raw.get("new_dependencies", ""),
                    pg_container=raw.get("pg_container", ""),
                    raw=raw,
                )
                break
    if not header.kb_impact:
        match = _KB_IMPACT_LINE_RE.search(text)
        if match:
            header.kb_impact = match.group(1)
    return header


def merge_plan_headers(headers: list[PlanHeader]) -> PlanHeader:
    """One header for a task with a main plan and remediation plans.

    Declared files and KB files are the union, because an approved remediation plan may extend the
    scope. The class and the KB impact keep the strongest value any plan declares.
    """
    if not headers:
        return PlanHeader()
    present = [header for header in headers if header.has_header]
    # The scope can only be compared when every plan declares its files. One legacy plan without front matter
    # makes the whole task legacy: declared files stay unknown and the scope check only warns.
    merged = PlanHeader(
        has_header=all(header.has_header for header in headers),
        task_id=present[0].task_id if present else "",
        raw=dict(present[0].raw) if present else {},
    )
    for header in headers:
        merged.repos = list(dict.fromkeys([*merged.repos, *header.repos]))
        merged.declared_files = list(dict.fromkeys([*merged.declared_files, *header.declared_files]))
        merged.kb_files = list(dict.fromkeys([*merged.kb_files, *header.kb_files]))
        if header.classification in _CLASS_RANK and (
            merged.classification not in _CLASS_RANK
            or _CLASS_RANK.index(header.classification) > _CLASS_RANK.index(merged.classification)
        ):
            merged.classification = header.classification
        if header.kb_impact in _KB_IMPACT_RANK and _KB_IMPACT_RANK.index(header.kb_impact) > _KB_IMPACT_RANK.index(merged.kb_impact):
            merged.kb_impact = header.kb_impact
        merged.new_dependencies = merged.new_dependencies or header.new_dependencies
        merged.pg_container = merged.pg_container or header.pg_container
    return merged


# Git -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Change:
    repo: str
    path: str
    change_type: str
    old_path: str = ""


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=False)


def _out(result: subprocess.CompletedProcess) -> str:
    return result.stdout.decode("utf-8", "replace").strip()


def head_sha(repo: Path) -> str:
    result = _git(repo, "rev-parse", "HEAD")
    return _out(result) if result.returncode == 0 else ""


def merge_base(repo: Path, *candidates: str) -> str:
    """Merge base of HEAD with the first candidate ref that resolves, or ''."""
    for candidate in candidates:
        result = _git(repo, "merge-base", candidate, "HEAD")
        if result.returncode == 0 and _out(result):
            return _out(result)
    return ""


def _parse_porcelain_z(raw: bytes) -> list[tuple[str, str, str]]:
    """Parse `status --porcelain=v1 -z` into (XY, path, old_path) tuples."""
    entries: list[tuple[str, str, str]] = []
    tokens = raw.decode("utf-8", "replace").split("\0")
    index = 0
    while index < len(tokens):
        token = tokens[index]
        index += 1
        if len(token) < 4:
            continue
        status, path = token[:2], token[3:]
        old_path = ""
        if "R" in status or "C" in status:
            old_path = tokens[index] if index < len(tokens) else ""
            index += 1
        entries.append((status, path, old_path))
    return entries


def worktree_changes(repo: Path) -> list[Change]:
    """Staged, unstaged and untracked changes, one entry per file (renames are one entry)."""
    result = _git(repo, "status", "--porcelain=v1", "-z", "-uall")
    if result.returncode != 0:
        return []
    changes: list[Change] = []
    for status, path, old_path in _parse_porcelain_z(result.stdout):
        if "R" in status or "C" in status:
            change_type = "R"
        elif status == "??":
            change_type = "A"
        elif "D" in status:
            change_type = "D"
        elif "A" in status:
            change_type = "A"
        else:
            change_type = "M"
        changes.append(Change(repo.name, path, change_type, old_path))
    return changes


def dirty_paths(repo: Path, ignore: tuple[str, ...] | list[str] = ()) -> list[str]:
    """Paths with staged, unstaged or untracked changes, minus those matching an `ignore` glob."""
    return [
        change.path
        for change in worktree_changes(repo)
        if not any(fnmatch.fnmatch(change.path, pattern) for pattern in ignore)
    ]


def is_clean(repo: Path, ignore: tuple[str, ...] | list[str] = ()) -> bool:
    """True when the work tree has no changes outside the `ignore` glob patterns."""
    return not dirty_paths(repo, ignore)


def committed_changes(repo: Path, base: str, head: str) -> list[Change]:
    """Files changed between two commits, with rename detection and NUL-safe paths."""
    if not base or not head or base == head:
        return []
    result = _git(repo, "diff", "--name-status", "-z", "-M", base, head)
    if result.returncode != 0:
        return []
    tokens = result.stdout.decode("utf-8", "replace").split("\0")
    changes: list[Change] = []
    index = 0
    while index < len(tokens):
        status = tokens[index]
        index += 1
        if not status:
            continue
        if status[0] in {"R", "C"}:
            old_path = tokens[index] if index < len(tokens) else ""
            path = tokens[index + 1] if index + 1 < len(tokens) else ""
            index += 2
            changes.append(Change(repo.name, path, "R" if status[0] == "R" else "A", old_path))
        else:
            path = tokens[index] if index < len(tokens) else ""
            index += 1
            changes.append(Change(repo.name, path, status[0]))
    return changes


def _blob_id(repo: Path, path: str, rev: str | None) -> str:
    if rev is None:
        if not (repo / path).is_file():
            return "DELETED"
        result = _git(repo, "hash-object", "--", path)
    else:
        result = _git(repo, "rev-parse", "--verify", "--quiet", f"{rev}:{path}")
    return _out(result) if result.returncode == 0 and _out(result) else "DELETED"


def content_fingerprint(repo: Path, paths: list[str] | tuple[str, ...], rev: str | None = "HEAD") -> str:
    """SHA-256 over (path, git blob id) pairs. `rev=None` reads the work tree.

    Work-tree and commit fingerprints are comparable: both use git blob ids, so a review
    taken before a commit still matches the committed content.
    """
    lines = [f"{path}\0{_blob_id(repo, path, rev)}" for path in sorted(set(paths))]
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


# Evidence files -------------------------------------------------------------------


def read_evidence_file(path: Path) -> tuple[list[dict], list[str]]:
    """The records of an evidence.jsonl and one error per line that is not a JSON object.

    A line is never dropped silently: a truncated line may be the failing command the verdict depends on.
    """
    records: list[dict] = []
    errors: list[str] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as error:
            errors.append(f"INVALID_EVIDENCE_LINE: {path.name} line {number} is not valid JSON ({error.msg})")
            continue
        if not isinstance(record, dict):
            errors.append(f"INVALID_EVIDENCE_LINE: {path.name} line {number} is not a JSON object")
            continue
        records.append(record)
    return records, errors


# Evidence files -------------------------------------------------------------------


def read_evidence_file(path: Path) -> tuple[list[dict], list[str]]:
    """The records of an evidence.jsonl and one error per line that is not a JSON object.

    A line is never dropped silently: a truncated line may be the failing command the verdict depends on.
    """
    records: list[dict] = []
    errors: list[str] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as error:
            errors.append(f"INVALID_EVIDENCE_LINE: {path.name} line {number} is not valid JSON ({error.msg})")
            continue
        if not isinstance(record, dict):
            errors.append(f"INVALID_EVIDENCE_LINE: {path.name} line {number} is not a JSON object")
            continue
        records.append(record)
    return records, errors


# Evidence files -------------------------------------------------------------------


def read_evidence_file(path: Path) -> tuple[list[dict], list[str]]:
    """The records of an evidence.jsonl and one error per line that is not a JSON object.

    A line is never dropped silently: a truncated line may be the failing command the verdict depends on.
    """
    records: list[dict] = []
    errors: list[str] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as error:
            errors.append(f"INVALID_EVIDENCE_LINE: {path.name} line {number} is not valid JSON ({error.msg})")
            continue
        if not isinstance(record, dict):
            errors.append(f"INVALID_EVIDENCE_LINE: {path.name} line {number} is not a JSON object")
            continue
        records.append(record)
    return records, errors


# Findings ------------------------------------------------------------------------

PRE_EXISTING_SCOPE = "PRE_EXISTING_OUT_OF_SCOPE"
REQUIRED_DEPENDENCY_SCOPE = "REQUIRED_DEPENDENCY"


TASK_CAUSED_SCOPES = frozenset({REQUIRED_DEPENDENCY_SCOPE, "INTRODUCED_BY_TASK", "EXPOSED_BY_TASK"})


def is_preexisting(finding: dict) -> bool:
    """The one predicate for "this finding does not block the task".

    REQUIRED_DEPENDENCY, INTRODUCED_BY_TASK and EXPOSED_BY_TASK always block, even when the `is_preexisting`
    flag contradicts them. PRE_EXISTING_OUT_OF_SCOPE does not block. Any other scope value (auditors have
    written IN_RANGE, PRE_EXISTING_GOVERNANCE and others) and a missing scope leave the decision to the
    flag, and only a real boolean true counts (the string "false" is truthy).
    """
    scope = str(finding.get("scope_classification") or "").strip().upper()
    if scope in TASK_CAUSED_SCOPES:
        return False
    if scope == PRE_EXISTING_SCOPE:
        return True
    return finding.get("is_preexisting") is True
