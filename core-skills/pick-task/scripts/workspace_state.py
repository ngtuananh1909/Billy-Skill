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
import sys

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
    "tên task": "task_name",
    "task name": "task_name",
    "sprint": "sprint",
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
    "manual test (vi)": "manual_test",
    "manual test": "manual_test",
}

_TASK_ID_RE = re.compile(
    r"^TASK-(?:(?:AD|BUG|HF|CH)-\d{8}-[0-9a-f]{4}|[A-Z0-9]+-\d+)$",
    re.IGNORECASE,
)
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
    task_name: str = ""
    sprint: str = ""
    manual_test: str = ""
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
                task_name=cell("task_name"),
                sprint=cell("sprint"),
                manual_test=cell("manual_test"),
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
# Internal AI service repository (DEC-AW-068); ledger Repo value `AI`.
REPO_AI = "smart5-AI"


def repos_for(repo_cell: str | None) -> list[str]:
    """Map a ledger Repo cell to repository directory names. Every keyword counts, not the first."""
    low = (repo_cell or "").lower()
    if re.search(r"\ball\b", low):
        return [REPO_BACKEND, REPO_FRONTEND, REPO_GATEWAY, REPO_AI, REPO_DOCS]
    found: list[str] = []
    if "backend" in low:
        found.append(REPO_BACKEND)
    if "frontend" in low:
        found.append(REPO_FRONTEND)
    if "gateway" in low:
        found.append(REPO_GATEWAY)
    # Word match only: "ai" also occurs inside words such as "email" or "detail".
    if re.search(r"\bai\b", low):
        found.append(REPO_AI)
    if "docs" in low or "primary repo" in low:
        found.append(REPO_DOCS)
    if re.search(r"\bkb\b", low) or "smart5-kb" in low:
        found.append(REPO_KB)
    if "tooling" in low or "skill" in low:
        found.append(REPO_SKILL)
    return found or [REPO_DOCS]


_NO_SPEC_VALUES = {"", "—", "–", "-", "none", "null", "n/a", "na"}
_SPEC_ID_RE = re.compile(r"SPEC-E\d{2}(?:-[A-Z0-9]+)*")


# Task records under smart5-docs/agent-work. Generated records (plans, audits, reviews, evidence) are written
# around a task and are never its reviewed content. The governance ledgers are content: a task that changes
# them is reviewed and its KB pins are checked (TASK-E00-015). Every other agent-work file is an ordinary file.
GENERATED_RECORD_DIRS = ("audits", "reviews", "plans", "epic-audits", "evidence")
GOVERNANCE_LEDGERS = ("DECISIONS.md", "TASKS.md", "TRACEABILITY.md", "QUESTIONS.md")


def is_generated_record(
    repo: str,
    path: str,
    docs_repo: str = REPO_DOCS,
    docs_subpath: str = "",
) -> bool:
    """True for <docs_root>/agent-work/{audits,reviews,plans,epic-audits,evidence}/ files."""
    if repo != docs_repo:
        return False
    prefix = f"{docs_subpath.strip('/')}/" if docs_subpath.strip("/") else ""
    return any(path.startswith(f"{prefix}agent-work/{folder}/") for folder in GENERATED_RECORD_DIRS)


def is_governance_ledger(
    repo: str,
    path: str,
    docs_repo: str = REPO_DOCS,
    docs_subpath: str = "",
) -> bool:
    """True for <docs_root>/agent-work/{DECISIONS,TASKS,TRACEABILITY,QUESTIONS}.md."""
    if repo != docs_repo:
        return False
    prefix = f"{docs_subpath.strip('/')}/" if docs_subpath.strip("/") else ""
    return path in {f"{prefix}agent-work/{name}" for name in GOVERNANCE_LEDGERS}


# Dynamic Project Configuration (.agent/team.yaml + Workspace Scanner) -----------


class MissingProjectConfigError(Exception):
    """Raised when neither .agent/team.yaml nor an on-disk ledger exists."""


@dataclass
class RepoConfig:
    name: str
    path: str
    role: str = "app"
    gates: list[str] = field(default_factory=list)


@dataclass
class ProjectConfig:
    project_name: str
    project_slug: str
    docs_root: str
    docs_repo: str
    docs_subpath: str = ""
    kb_root: str = ""
    topology: str = "multi-repo"
    repositories: list[RepoConfig] = field(default_factory=list)
    members: list[dict[str, str]] = field(default_factory=list)
    source: str = "missing"
    notice: str = ""

    def docs_path(self, workspace_root: Path) -> Path:
        return (workspace_root / self.docs_root).resolve()

    def repo_dir(self, workspace_root: Path, repo_name: str) -> Path:
        for entry in self.repositories:
            if entry.name == repo_name or entry.path == repo_name:
                return workspace_root if entry.path in ("", ".") else (workspace_root / entry.path)
        return workspace_root if repo_name == "." else (workspace_root / repo_name)

    def repo_by_name(self, repo_name: str) -> RepoConfig | None:
        for entry in self.repositories:
            if entry.name == repo_name or entry.path == repo_name:
                return entry
        return None

    def repos_for_role(self, role: str) -> list[RepoConfig]:
        target = role.strip().lower()
        return [entry for entry in self.repositories if entry.role.strip().lower() == target]


def _unquote(value: str) -> str:
    raw = value.strip()
    if "#" in raw and not (raw.startswith('"') or raw.startswith("'")):
        raw = raw.split("#", 1)[0].strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in ('"', "'"):
        return raw[1:-1]
    return raw


def _parse_inline_list(value: str) -> list[str]:
    raw = value.strip()
    if raw.startswith("[") and raw.endswith("]"):
        raw = raw[1:-1]
    return [_unquote(item) for item in raw.split(",") if _unquote(item)]


def _parse_team_yaml_text(text: str) -> dict:
    """Minimal stdlib-only parser for .agent/team.yaml."""
    data: dict = {
        "project_name": "",
        "project_slug": "",
        "docs_root": "",
        "kb_root": "",
        "topology": "",
        "repositories": [],
        "members": [],
    }
    section: str | None = None
    current_item: dict | None = None
    in_gates = False

    for raw_line in text.splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        stripped = raw_line.strip()

        if indent == 0:
            in_gates = False
            current_item = None
            key, sep, val = stripped.partition(":")
            if not sep:
                continue
            key_clean = key.strip()
            val_clean = val.strip()
            if key_clean in ("repositories", "members") and not val_clean:
                section = key_clean
            else:
                section = None
                if key_clean in data:
                    data[key_clean] = _unquote(val_clean)
            continue

        if section in ("repositories", "members"):
            if stripped.startswith("- "):
                in_gates = False
                current_item = {}
                data[section].append(current_item)
                rest = stripped[2:].strip()
                if ":" in rest:
                    k, _sep, v = rest.partition(":")
                    k_clean = k.strip()
                    v_clean = v.strip()
                    if k_clean in ("gates", "ai_agents", "owned_repos") and v_clean.startswith("["):
                        current_item[k_clean] = _parse_inline_list(v_clean)
                    elif k_clean == "gates" and not v_clean:
                        current_item["gates"] = []
                        in_gates = True
                    else:
                        current_item[k_clean] = _unquote(v_clean)
                continue

            if current_item is not None:
                if in_gates and stripped.startswith("- ") is False and ":" not in stripped:
                    continue
                if stripped.startswith("- ") and in_gates:
                    current_item.setdefault("gates", []).append(_unquote(stripped[2:]))
                    continue
                if ":" in stripped:
                    in_gates = False
                    k, _sep, v = stripped.partition(":")
                    k_clean = k.strip()
                    v_clean = v.strip()
                    if k_clean in ("gates", "ai_agents", "owned_repos") and v_clean.startswith("["):
                        current_item[k_clean] = _parse_inline_list(v_clean)
                    elif k_clean == "gates" and not v_clean:
                        current_item["gates"] = []
                        in_gates = True
                    else:
                        current_item[k_clean] = _unquote(v_clean)
    return data


def _split_docs_repo(workspace_root: Path, docs_root: str, topology: str) -> tuple[str, str]:
    clean = docs_root.strip("/").replace("\\", "/")
    if not clean or clean == ".":
        return ".", ""
    first = clean.split("/", 1)[0]
    rest = clean.split("/", 1)[1] if "/" in clean else ""
    if (workspace_root / first / ".git").exists() and first != "." and topology != "monorepo":
        return first, rest
    if (workspace_root / ".git").exists():
        return ".", clean
    return first, rest


def probe_workspace_project(workspace_root: Path) -> dict:
    """Inspect a workspace directory to discover git repos, docs folders, and tech stacks."""
    root = workspace_root.resolve()
    git_repos: list[dict] = []

    def detect_stack(repo_dir: Path) -> tuple[str, list[str]]:
        gates: list[str] = []
        role = "app"
        if (repo_dir / "pyproject.toml").is_file() or (repo_dir / "requirements.txt").is_file():
            role = "backend"
            if (repo_dir / "uv.lock").is_file():
                gates.extend(["uv run ruff check .", "uv run pytest"])
            else:
                gates.append("pytest")
        if (repo_dir / "package.json").is_file():
            role = "frontend" if role == "app" else "fullstack"
            gates.extend(["npm run lint", "npm test"])
        if (repo_dir / "docker-compose.yml").is_file() or (repo_dir / "compose.yml").is_file():
            if role == "app":
                role = "gateway"
            gates.append("docker compose config --quiet")
        return role, gates

    if (root / ".git").exists():
        role, gates = detect_stack(root)
        git_repos.append({"name": root.name, "path": ".", "role": role, "gates": gates})
    for child in sorted(root.iterdir()) if root.is_dir() else []:
        if not child.is_dir() or child.name.startswith("."):
            continue
        if (child / ".git").exists():
            name_low = child.name.lower()
            role, gates = detect_stack(child)
            if "doc" in name_low:
                role, gates = "docs", []
            elif "kb" in name_low:
                role, gates = "kb", []
            elif "ai" in name_low:
                role = "ai"
            elif "front" in name_low or "web" in name_low:
                role = "frontend"
            elif "back" in name_low or "api" in name_low:
                role = "backend"
            elif "gateway" in name_low:
                role = "gateway"
            elif "skill" in name_low:
                role = "tooling"
            git_repos.append({"name": child.name, "path": child.name, "role": role, "gates": gates})

    docs_candidates = [
        rel
        for rel in ("docs/ba", "docs", "smart5-docs")
        if (root / rel).is_dir()
    ]
    team_file = root / ".agent" / "team.yaml"
    member_file = root / ".agent" / "member.local.yaml"
    return {
        "workspace": str(root),
        "has_team_yaml": team_file.is_file(),
        "has_member_local": member_file.is_file(),
        "topology_hint": "monorepo" if len(git_repos) == 1 and git_repos[0]["path"] == "." else "multi-repo",
        "git_repos": git_repos,
        "docs_candidates": docs_candidates,
        "missing_config": not team_file.is_file(),
    }


def load_project_config(workspace_root: Path) -> ProjectConfig:
    """Load project configuration from .agent/team.yaml, or on-disk project layout if present."""
    root = workspace_root.resolve()
    team_file = root / ".agent" / "team.yaml"
    if team_file.is_file():
        parsed = _parse_team_yaml_text(team_file.read_text(encoding="utf-8"))
        project_name = parsed.get("project_name") or root.name
        project_slug = parsed.get("project_slug") or re.sub(r"[^a-z0-9-]+", "-", project_name.lower()).strip("-") or "project"
        topology = parsed.get("topology") or ("monorepo" if (root / ".git").exists() else "multi-repo")
        docs_root = parsed.get("docs_root") or ("docs/ba" if (root / "docs" / "ba").is_dir() else "docs")
        docs_repo, docs_subpath = _split_docs_repo(root, docs_root, topology)
        kb_root = parsed.get("kb_root") or ""
        repos: list[RepoConfig] = []
        for item in parsed.get("repositories", []):
            name = str(item.get("name") or "").strip()
            path = str(item.get("path") or name).strip()
            if not name and not path:
                continue
            repos.append(
                RepoConfig(
                    name=name or path,
                    path=path or name,
                    role=str(item.get("role") or "app").strip().lower(),
                    gates=[str(g) for g in (item.get("gates") or [])],
                )
            )
        if not repos and docs_repo:
            repos.append(RepoConfig(name=docs_repo, path=docs_repo, role="docs"))
        return ProjectConfig(
            project_name=project_name,
            project_slug=project_slug,
            docs_root=docs_root,
            docs_repo=docs_repo,
            docs_subpath=docs_subpath,
            kb_root=kb_root,
            topology=topology,
            repositories=repos,
            members=parsed.get("members", []),
            source="team_yaml",
        )

    # On-disk BA ledger created without .agent/team.yaml
    for rel in ("docs/ba", "docs"):
        if (root / rel / "agent-work" / "TASKS.md").is_file():
            probe = probe_workspace_project(root)
            topology = probe["topology_hint"]
            docs_repo, docs_subpath = _split_docs_repo(root, rel, topology)
            repos = [RepoConfig(**r) for r in probe["git_repos"]]
            return ProjectConfig(
                project_name=root.name,
                project_slug=re.sub(r"[^a-z0-9-]+", "-", root.name.lower()).strip("-") or "project",
                docs_root=rel,
                docs_repo=docs_repo,
                docs_subpath=docs_subpath,
                kb_root="",
                topology=topology,
                repositories=repos,
                source="on_disk_ba",
                notice="Missing .agent/team.yaml — scan workspace, ask user, and write .agent/team.yaml.",
            )

    # On-disk Smart5 workspace (only when smart5-docs directory physically exists on disk)
    if (root / "smart5-docs").is_dir():
        repos = [
            RepoConfig(name=REPO_BACKEND, path=REPO_BACKEND, role="backend", gates=["uv run ruff check .", "uv run pytest"]),
            RepoConfig(name=REPO_FRONTEND, path=REPO_FRONTEND, role="frontend", gates=["npm run lint", "npm run typecheck", "npm test"]),
            RepoConfig(name=REPO_GATEWAY, path=REPO_GATEWAY, role="gateway", gates=["docker compose config --quiet"]),
            RepoConfig(name=REPO_AI, path=REPO_AI, role="ai", gates=["uv run ruff check .", "uv run pytest"]),
            RepoConfig(name=REPO_DOCS, path=REPO_DOCS, role="docs"),
            RepoConfig(name=REPO_KB, path=REPO_KB, role="kb"),
            RepoConfig(name=REPO_SKILL, path=REPO_SKILL, role="tooling", gates=["python3 -m unittest discover -s tests -q"]),
        ]
        return ProjectConfig(
            project_name="Smart5",
            project_slug="smart5",
            docs_root=REPO_DOCS,
            docs_repo=REPO_DOCS,
            docs_subpath="",
            kb_root=REPO_KB if (root / REPO_KB).is_dir() else "",
            topology="multi-repo",
            repositories=repos,
            source="on_disk_smart5",
            notice="Missing .agent/team.yaml — scan workspace, ask user, and write .agent/team.yaml.",
        )

    return ProjectConfig(
        project_name="",
        project_slug="",
        docs_root="",
        docs_repo="",
        topology="unknown",
        source="missing",
        notice="No .agent/team.yaml or task ledger found. Scan workspace, ask user, and write .agent/team.yaml.",
    )


def find_workspace_root(start_dir: Path | None = None) -> Path:
    """Locate workspace root by .agent/team.yaml, docs/ba ledger, or on-disk smart5-docs."""
    current = (start_dir or Path.cwd()).resolve()
    for candidate in [current, *current.parents]:
        if (candidate / ".agent" / "team.yaml").is_file():
            return candidate
    for candidate in [current, *current.parents]:
        if (candidate / "docs" / "ba" / "agent-work" / "TASKS.md").is_file():
            return candidate
    for candidate in [current, *current.parents]:
        if (candidate / "smart5-docs").is_dir():
            return candidate
    return current


def config_repos_for(repo_cell: str | None, config: ProjectConfig | None = None) -> list[str]:
    """Map a ledger Repo cell using ProjectConfig when present, else legacy Smart5 mapping."""
    if config is None or config.source in ("missing", "on_disk_smart5"):
        return repos_for(repo_cell)

    low = (repo_cell or "").strip().lower()
    if not low or low in {"—", "–", "-", "none", "n/a"}:
        return [config.docs_repo] if config.docs_repo else []

    if re.search(r"\ball\b", low):
        non_kb = [r.name for r in config.repositories if r.role != "kb"]
        return list(dict.fromkeys(non_kb or [config.docs_repo]))

    matched: list[str] = []
    tokens = [t.strip() for t in re.split(r"[,;/+&]+", low) if t.strip()]
    for repo in config.repositories:
        r_name = repo.name.lower()
        r_path = repo.path.lower()
        r_role = repo.role.lower()
        if r_name in low or (r_path not in ("", ".") and r_path in low):
            matched.append(repo.name)
            continue
        if r_role == "ai" and re.search(r"\bai\b", low):
            matched.append(repo.name)
        elif r_role == "kb" and re.search(r"\bkb\b", low):
            matched.append(repo.name)
        elif r_role in ("backend", "frontend", "gateway", "docs", "mobile", "app") and (
            r_role in tokens or re.search(rf"\b{re.escape(r_role)}\b", low)
        ):
            matched.append(repo.name)
        elif r_role == "tooling" and ("tooling" in low or "skill" in low):
            matched.append(repo.name)

    if not matched and config.topology == "monorepo" and config.repositories:
        matched = [config.repositories[0].name]
    return list(dict.fromkeys(matched or ([config.docs_repo] if config.docs_repo else [])))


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


_DEC_HEADING_RE = re.compile(
    r"^###\s+(DEC-AW-(?:\d{8}-[0-9a-f]{4}|(?!\d{8}-[0-9a-f]{4})\d+))(?!\w)[^\n]*",
    re.MULTILINE,
)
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
    suffix = dec_id.removeprefix("DEC-AW-")
    if not suffix.isdigit() or int(suffix) >= DIGEST_BINDING_SINCE:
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
    # The main plan (first in the list) decides: a legacy main plan without front matter makes the task legacy,
    # because its declared files are unknown. A remediation plan without a header adds nothing to the scope,
    # but it cannot switch off the scope check of a main plan that declares its files.
    merged = PlanHeader(
        has_header=headers[0].has_header,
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


def _main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Inspect workspace project config (.agent/team.yaml) or probe repos.")
    parser.add_argument("--workspace", type=Path, default=None, help="Workspace root directory")
    parser.add_argument("--scan", action="store_true", help="Probe workspace git repos, docs, and missing config")
    parser.add_argument("--config", action="store_true", help="Print resolved ProjectConfig as JSON")
    args = parser.parse_args()

    ws_root = (args.workspace or find_workspace_root()).resolve()
    if args.scan:
        print(json.dumps(probe_workspace_project(ws_root), indent=2))
        return 0
    if args.config:
        cfg = load_project_config(ws_root)
        print(
            json.dumps(
                {
                    "project_name": cfg.project_name,
                    "project_slug": cfg.project_slug,
                    "docs_root": cfg.docs_root,
                    "docs_repo": cfg.docs_repo,
                    "docs_subpath": cfg.docs_subpath,
                    "kb_root": cfg.kb_root,
                    "topology": cfg.topology,
                    "source": cfg.source,
                    "notice": cfg.notice,
                    "repositories": [
                        {"name": r.name, "path": r.path, "role": r.role, "gates": r.gates}
                        for r in cfg.repositories
                    ],
                    "members": cfg.members,
                },
                indent=2,
            )
        )
        return 0 if cfg.source != "missing" else 2
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(_main())
