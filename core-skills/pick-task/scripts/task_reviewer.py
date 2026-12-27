#!/usr/bin/env python3
"""Task-scoped developer review for the pick-task pre-commit gate.

What it does:
1. Reads the whole task diff (commits since the merge base plus uncommitted work) across the affected
   repositories, never a full-repository scan.
2. Runs the scripted craftsmanship checks (layering, strict typing, bare except, attribution, relative API paths).
3. Fails closed on its inputs: unreadable or malformed findings, classification or semantic-review JSON
   exit 2 and write nothing. A HEAVY or CRITICAL task cannot be approved without an independent semantic review.
4. Writes an immutable attempt: review-attempt-NNN.md (human report) and review-attempt-NNN.json (sidecar with the
   plan digest, per-repository head, merge base and content fingerprints), at
   <docs_root>/agent-work/reviews/<TASK-ID>/.

Exit codes: 0 APPROVED_TO_COMMIT, 1 REMEDIATION_REQUIRED, 2 invalid input or nothing to review.
Python 3.10+, standard library only.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
import datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from classify_change import (  # noqa: E402
    _role_map_from_workspace,
    CLASS_ORDER,
    audit_depth_for,
    classify,
    collect_changes,
    dependency_cone,
    domain_applicability,
    effective_classification,
)
from workspace_state import (  # noqa: E402
    Change,
    config_repos_for,
    content_fingerprint,
    find_task_row,
    find_workspace_root as _ws_find_workspace_root,
    head_sha,
    is_generated_record,
    is_governance_ledger,
    is_preexisting,
    load_project_config,
    merge_base,
    merge_plan_headers,
    read_plan_header,
    repos_for,
    sha256_file,
)

MAX_UNTRACKED_DIFF_CHARS = 200_000
SEVERITIES = ("P0", "P1", "P2", "P3")
STATUSES = ("OPEN", "RESOLVED")
SEMANTIC_REQUIRED_FROM = ("HEAVY", "CRITICAL")

# Attribution phrases only. A document that merely mentions an "AI assistant" is not attribution.
AI_ATTRIBUTION_PATTERNS = [
    re.compile(r"generated (by|with|using) (an? )?(ai|claude|gemini|chatgpt|copilot|openai|anthropic)\b", re.IGNORECASE),
    re.compile(r"co-authored-by:\s*(claude|gemini|chatgpt|copilot|openai|anthropic|ai)\b", re.IGNORECASE),
]
# A policy document quotes the phrases it forbids. In a document, a phrase that sits between quotation marks
# on a line that states a prohibition is the rule itself, not attribution. Code and comments get no
# exemption, and neither does an unquoted claim such as a "generated file" banner.
DOCUMENT_EXTENSIONS = (".md", ".txt", ".rst")
PROHIBITION_RE = re.compile(
    r"\b(never|forbid\w*|prohibit\w*|must not|shall not|should not|may not|do not|don't|cannot|not allowed|"
    r"not include|no ai attribution|zero ai attribution)\b|không|cấm",
    re.IGNORECASE,
)
# A quoted span: straight or curly double quotes, backticks, or single quotes that are not apostrophes.
QUOTED_SPAN_RE = re.compile(r"\"[^\"]*\"|`[^`]*`|\u201c[^\u201d]*\u201d|\u2018[^\u2019]*\u2019|(?<!\w)'[^']*'(?!\w)")


def is_quoted_prohibition(line: str, match: re.Match) -> bool:
    """True when the whole matched phrase sits inside one quoted span on a line that states a prohibition."""
    if not PROHIBITION_RE.search(line):
        return False
    return any(span.start() <= match.start() and match.end() <= span.end() for span in QUOTED_SPAN_RE.finditer(line))


class ReviewInputError(Exception):
    """An input the review cannot trust. The command exits 2 and writes nothing."""


def repos_from_ledger(workspace_root: Path, task_id: str) -> list[str]:
    """The repositories a task touches, read from its ledger row (plus the docs repository and the KB when the plan updates it)."""
    cfg = load_project_config(workspace_root)
    if cfg.source == "missing":
        raise ReviewInputError(
            "No .agent/team.yaml or task ledger found. Scan workspace, ask user, and create .agent/team.yaml first."
        )
    docs = cfg.docs_path(workspace_root)
    tasks_file = docs / "agent-work" / "TASKS.md"
    row = find_task_row(tasks_file, task_id) if tasks_file.is_file() else None
    if row is None:
        raise ReviewInputError(f"{task_id} is not in {cfg.docs_root}/agent-work/TASKS.md, so its repositories are unknown; pass --repos explicitly")
    repos = config_repos_for(row.repo, cfg)
    header = plan_header(workspace_root, task_id)
    if (header.kb_impact == "UPDATE_REQUIRED" or header.kb_files) and cfg.kb_root and cfg.kb_root not in repos:
        repos.append(cfg.kb_root)
    if cfg.docs_repo and cfg.docs_repo not in repos:
        repos.append(cfg.docs_repo)
    return repos


def plan_header(workspace_root: Path, task_id: str):
    """One header for the main plan and every remediation plan of the task."""
    cfg = load_project_config(workspace_root)
    docs = cfg.docs_path(workspace_root) if cfg.source != "missing" else (workspace_root / "docs")
    plans = docs / "agent-work" / "plans"
    files = [plans / f"{task_id}.md", *sorted(plans.glob(f"{task_id}-remediation-*.md"))]
    return merge_plan_headers([read_plan_header(path.read_text(encoding="utf-8")) for path in files if path.is_file()])


def find_workspace_root(start_dir: Path | None = None) -> Path:
    return _ws_find_workspace_root(start_dir)


# Change collection --------------------------------------------------------------------


def collect_review_changes(workspace_root: Path, repos: list[str]) -> tuple[list[Change], dict, list[str]]:
    """Committed plus uncommitted changes of every named repository, with changed lines and warnings.

    Generated task records under <docs_root>/agent-work (plans, audits, reviews, epic audits, evidence) are
    written around the review, so they are not reviewed. The governance ledgers (DECISIONS, TASKS, TRACEABILITY,
    QUESTIONS) are reviewed, but no fingerprint covers them: see files_by_repo and ledger_files_by_repo.
    """
    cfg = load_project_config(workspace_root)
    docs_repo = cfg.docs_repo if cfg.source != "missing" else "docs"
    docs_subpath = cfg.docs_subpath if cfg.source != "missing" else ""
    changes, lines, warnings = collect_changes(workspace_root, repos, include_worktree=True)
    changes = [c for c in changes if not is_generated_record(c.repo, c.path, docs_repo=docs_repo, docs_subpath=docs_subpath)]
    lines = {key: value for key, value in lines.items() if not is_generated_record(*key, docs_repo=docs_repo, docs_subpath=docs_subpath)}
    return changes, lines, warnings


def _paths_by_repo(changes: list[Change], keep: Callable[[Change], bool]) -> dict[str, list[str]]:
    files: dict[str, list[str]] = {}
    for change in changes:
        if keep(change):
            files.setdefault(change.repo, []).append(change.path)
    return {repo: sorted(set(paths)) for repo, paths in files.items()}


def files_by_repo(changes: list[Change], docs_repo: str = "docs", docs_subpath: str = "") -> dict[str, list[str]]:
    """The changed files the review fingerprints bind. Governance ledgers are left out: TASKS.md changes again
    at the checkpoint, after the review. A repository whose only changes are ledgers is absent."""
    return _paths_by_repo(
        changes,
        lambda change: not is_governance_ledger(change.repo, change.path, docs_repo=docs_repo, docs_subpath=docs_subpath),
    )


def ledger_files_by_repo(changes: list[Change], docs_repo: str = "docs", docs_subpath: str = "") -> dict[str, list[str]]:
    """The changed governance ledgers: listed and reviewed, never fingerprinted."""
    return _paths_by_repo(
        changes,
        lambda change: is_governance_ledger(change.repo, change.path, docs_repo=docs_repo, docs_subpath=docs_subpath),
    )


def _git_text(repo: Path, *args: str) -> str:
    """Git output as text. Bytes that are not UTF-8 (legacy Vietnamese encodings) are replaced, never fatal."""
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=False)
    return done.stdout.decode("utf-8", errors="replace")


def _untracked_diff(repo: Path, wanted: set[str]) -> list[str]:
    """New-file diffs for untracked files, which `git diff` never shows."""
    listing = subprocess.run(
        ["git", "-C", str(repo), "ls-files", "--others", "--exclude-standard", "-z"], capture_output=True, check=False
    ).stdout
    chunks = []
    for raw in listing.split(b"\0"):
        path = raw.decode("utf-8", errors="replace")
        if path and path in wanted:
            text = _git_text(repo, "diff", "--no-index", "--", "/dev/null", path)
            if len(text) > MAX_UNTRACKED_DIFF_CHARS:
                text = text[:MAX_UNTRACKED_DIFF_CHARS] + f"\n[truncated: {path} is longer than {MAX_UNTRACKED_DIFF_CHARS} characters]\n"
            chunks.append(text)
    return chunks


def get_affected_files_and_diff(workspace_root: Path, repos: list[str]) -> tuple[dict[str, list[str]], str]:
    """(fingerprinted files per repository, unified diff text). Committed, staged, unstaged and untracked work are
    all included, and so is the diff of every changed governance ledger."""
    cfg = load_project_config(workspace_root)
    docs_repo = cfg.docs_repo if cfg.source != "missing" else "docs"
    docs_subpath = cfg.docs_subpath if cfg.source != "missing" else ""
    changes, _lines, _warnings = collect_review_changes(workspace_root, repos)
    files = files_by_repo(changes, docs_repo=docs_repo, docs_subpath=docs_subpath)
    ledgers = ledger_files_by_repo(changes, docs_repo=docs_repo, docs_subpath=docs_subpath)
    sections = []
    for repo_name in dict.fromkeys([*files, *ledgers]):
        repo = workspace_root / repo_name
        base = merge_base(repo, "origin/main", "main")
        chunks = []
        if base:
            chunks.append(_git_text(repo, "diff", base, "HEAD"))
        chunks.append(_git_text(repo, "diff", "HEAD"))
        chunks.extend(_untracked_diff(repo, {*files.get(repo_name, []), *ledgers.get(repo_name, [])}))
        sections.append(f"=== {repo_name} ===\n" + "\n".join(chunk for chunk in chunks if chunk.strip()))
    return files, "\n\n".join(sections)


def combined_fingerprint(workspace_root: Path, files: dict[str, list[str]]) -> str:
    """One digest over every repository's content fingerprint (work-tree content, comparable with HEAD)."""
    parts = [f"{repo}\0{content_fingerprint(workspace_root / repo, paths, rev=None)}" for repo, paths in sorted(files.items())]
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


# Scripted craftsmanship checks -----------------------------------------------------------


def _attribution_finding(finding_id: str, repo_name: str, rel_file: str, number: int, line: str) -> dict | None:
    """A NO_AI_ATTRIBUTION finding for one line, or None. A document line that quotes the rule is not attribution."""
    hits = [m for pattern in AI_ATTRIBUTION_PATTERNS for m in pattern.finditer(line)]
    is_document = rel_file.lower().endswith(DOCUMENT_EXTENSIONS)
    if not hits or (is_document and all(is_quoted_prohibition(line, m) for m in hits)):
        return None
    return {
        "id": finding_id,
        "domain": "Maintainability & Hygiene",
        "severity": "P1",
        "repo": repo_name,
        "file": rel_file,
        "line": number,
        "rule": "NO_AI_ATTRIBUTION",
        "description": "Forbidden AI attribution or signature found in source code or comment.",
        "status": "OPEN",
    }


_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def ledger_added_lines(repo: Path, path: str) -> list[tuple[int, str]]:
    """(line number, text) of every line added to a ledger since the merge base, uncommitted work included."""
    current = repo / path
    if not current.is_file():
        return []
    base = merge_base(repo, "origin/main", "main")
    at_base = bool(base) and subprocess.run(
        ["git", "-C", str(repo), "cat-file", "-e", f"{base}:{path}"], capture_output=True, check=False
    ).returncode == 0
    if not at_base:
        return list(enumerate(current.read_text(encoding="utf-8", errors="replace").splitlines(), 1))
    added: list[tuple[int, str]] = []
    number, in_hunk = 0, False
    for line in _git_text(repo, "diff", "-U0", "--no-color", "--no-renames", base, "--", path).split("\n"):
        hunk = _HUNK_RE.match(line)
        if hunk:
            number, in_hunk = int(hunk.group(1)), True
        elif in_hunk and line.startswith("+"):
            added.append((number, line[1:]))
            number += 1
    return added


def scan_ledger_additions(workspace_root: Path, ledger_files: dict[str, list[str]], start: int = 0) -> list[dict]:
    """The attribution check on the lines a task added to a governance ledger; older lines belong to other tasks."""
    findings: list[dict] = []
    for repo_name, paths in ledger_files.items():
        for rel_file in paths:
            for number, line in ledger_added_lines(workspace_root / repo_name, rel_file):
                finding = _attribution_finding(f"CRAFT-AI-{start + len(findings) + 1:03d}", repo_name, rel_file, number, line)
                if finding:
                    findings.append(finding)
    return findings


def scan_craftsmanship_violations(workspace_root: Path, affected_files: dict[str, list[str]]) -> list[dict]:
    findings: list[dict] = []
    cfg = load_project_config(workspace_root)
    backend_repos = {r.name for r in cfg.repos_for_role("backend") + cfg.repos_for_role("ai") + cfg.repos_for_role("fullstack")}
    frontend_repos = {r.name for r in cfg.repos_for_role("frontend") + cfg.repos_for_role("fullstack")}
    for repo_name, files in affected_files.items():
        repo_dir = workspace_root if repo_name in ("", ".") else (workspace_root / repo_name)
        is_python_repo = repo_name in backend_repos or (cfg.topology == "monorepo" and repo_name == ".")
        is_frontend_repo = repo_name in frontend_repos or (cfg.topology == "monorepo" and repo_name == ".")
        for rel_file in files:
            file_path = repo_dir / rel_file
            if not file_path.is_file():
                continue
            try:
                content = file_path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            lines = content.splitlines()

            for idx, line in enumerate(lines, 1):
                finding = _attribution_finding(f"CRAFT-AI-{len(findings) + 1:03d}", repo_name, rel_file, idx, line)
                if finding:
                    findings.append(finding)

            if is_python_repo and rel_file.endswith(".py"):
                for idx, line in enumerate(lines, 1):
                    if re.search(r":\s*Any\b", line) or re.search(r"->\s*Any\b", line):
                        if "# type: ignore" not in line and "typing.Any" not in line:
                            findings.append({
                                "id": f"CRAFT-TYPE-{len(findings) + 1:03d}",
                                "domain": "Maintainability & Hygiene",
                                "severity": "P1",
                                "repo": repo_name,
                                "file": rel_file,
                                "line": idx,
                                "rule": "STRICT_TYPING_NO_ANY",
                                "description": "Forbidden `Any` type annotation found. Use strict types or explicit unions.",
                                "status": "OPEN",
                            })
                    if re.match(r"^\s*except\s*:\s*$", line) or re.match(r"^\s*except\s+Exception\s*:\s*pass\s*$", line):
                        findings.append({
                            "id": f"CRAFT-EXC-{len(findings) + 1:03d}",
                            "domain": "Business Correctness",
                            "severity": "P1",
                            "repo": repo_name,
                            "file": rel_file,
                            "line": idx,
                            "rule": "NO_BARE_EXCEPT",
                            "description": "Bare except or silently swallowed Exception found.",
                            "status": "OPEN",
                        })
                    if rel_file.startswith("app/api/") and "session.execute(" in line:
                        findings.append({
                            "id": f"CRAFT-LAYER-{len(findings) + 1:03d}",
                            "domain": "Maintainability & Hygiene",
                            "severity": "P2",
                            "repo": repo_name,
                            "file": rel_file,
                            "line": idx,
                            "rule": "BACKEND_LAYERING",
                            "description": "Direct database query executed inside app/api/. Delegate to app/modules/ service.",
                            "status": "OPEN",
                        })

            if is_frontend_repo and rel_file.endswith((".ts", ".tsx")):
                for idx, line in enumerate(lines, 1):
                    if re.search(r":\s*any\b", line) or re.search(r"<any>", line):
                        if "/* eslint-disable" not in line:
                            findings.append({
                                "id": f"CRAFT-TYPE-{len(findings) + 1:03d}",
                                "domain": "Maintainability & Hygiene",
                                "severity": "P1",
                                "repo": repo_name,
                                "file": rel_file,
                                "line": idx,
                                "rule": "FRONTEND_STRICT_TYPING",
                                "description": "Forbidden `any` type found in TypeScript. Define an explicit interface.",
                                "status": "OPEN",
                            })
                    if re.search(r"http://localhost:8000", line) or re.search(r"http://backend:8000", line):
                        findings.append({
                            "id": f"CRAFT-NET-{len(findings) + 1:03d}",
                            "domain": "API & Contract Compatibility",
                            "severity": "P1",
                            "repo": repo_name,
                            "file": rel_file,
                            "line": idx,
                            "rule": "RELATIVE_API_PATHS",
                            "description": "Hardcoded backend host/port found. Frontend must call relative path `/api/v1/...`.",
                            "status": "OPEN",
                        })
    return findings


# Input validation ---------------------------------------------------------------------------


def load_json_argument(value: str, label: str):
    """A file path or an inline JSON string. Anything unreadable raises ReviewInputError."""
    candidate = Path(value)
    try:
        if candidate.is_file():
            return json.loads(candidate.read_text(encoding="utf-8"))
        return json.loads(value)
    except (OSError, ValueError) as error:
        raise ReviewInputError(f"{label} is not readable JSON ({error})") from error


def validate_findings(findings, label: str) -> list[dict]:
    if not isinstance(findings, list):
        raise ReviewInputError(f"{label} must be a JSON list of finding objects")
    for index, finding in enumerate(findings):
        if not isinstance(finding, dict):
            raise ReviewInputError(f"{label}[{index}] must be an object")
        name = finding.get("id", f"#{index}")
        if finding.get("severity") not in SEVERITIES:
            raise ReviewInputError(f"{label} finding {name}: severity must be one of {', '.join(SEVERITIES)}")
        if finding.get("status") not in STATUSES:
            raise ReviewInputError(f"{label} finding {name}: status must be one of {', '.join(STATUSES)}")
        for key in ("id", "rule", "domain", "location", "description", "summary", "repo", "file"):
            if key in finding and not isinstance(finding[key], str):
                raise ReviewInputError(f"{label} finding {name}: '{key}' must be text")
    return findings


def validate_classification(payload) -> str:
    if not isinstance(payload, dict) or str(payload.get("classification", "")).upper() not in CLASS_ORDER:
        raise ReviewInputError(f"--classification-json must be an object with classification in {', '.join(CLASS_ORDER)}")
    return str(payload["classification"]).upper()


def validate_semantic_review(payload, expected_fingerprint: str) -> dict:
    """Check the shape of a semantic review and bind it to the content it reviewed.

    The review must echo `content_fingerprint` (printed by `--action diff`). A review without it, or with a
    fingerprint of older code, is refused: otherwise code changed after the review would still be approved.
    """
    label = "--semantic-review-json"
    if not isinstance(payload, dict):
        raise ReviewInputError(f"{label} must be a JSON object")
    for key in ("reviewer", "model", "summary"):
        if not isinstance(payload.get(key), str) or not payload[key].strip():
            raise ReviewInputError(f"{label}: '{key}' is required")
    if not isinstance(payload.get("degraded"), bool):
        raise ReviewInputError(f"{label}: 'degraded' must be true or false")
    if not isinstance(payload.get("degraded_reason", ""), str):
        raise ReviewInputError(f"{label}: 'degraded_reason' must be text")
    domains = payload.get("domains_reviewed")
    if not isinstance(domains, list) or not domains or not all(isinstance(d, str) for d in domains):
        raise ReviewInputError(f"{label}: 'domains_reviewed' must list at least one domain")
    payload["findings"] = validate_findings(payload.get("findings", []), f"{label} findings")
    for finding in payload["findings"]:
        finding.setdefault("source", "SEMANTIC_REVIEW")
    recorded = payload.get("content_fingerprint")
    if not isinstance(recorded, str) or not recorded.strip():
        raise ReviewInputError(
            f"{label}: 'content_fingerprint' is required; the reviewer must echo the 'Content fingerprint' that "
            f"'--action diff' printed (current: {expected_fingerprint})"
        )
    if recorded != expected_fingerprint:
        raise ReviewInputError(
            f"{label}: content fingerprint {recorded} is not the diff under review ({expected_fingerprint}); "
            "the code changed after the review, so run the semantic review again on the current code"
        )
    return payload


def validate_micro_reviews(payload) -> list[dict]:
    if not isinstance(payload, list) or not all(isinstance(item, dict) for item in payload):
        raise ReviewInputError("--micro-reviews-json must be a JSON list of objects")
    return payload


# Verdict ---------------------------------------------------------------------------------


def is_blocking(finding: dict) -> bool:
    return finding.get("status") == "OPEN" and finding.get("severity") in ("P0", "P1", "P2") and not is_preexisting(finding)


def determine_verdict(findings: list[dict]) -> tuple[str, bool]:
    if any(is_blocking(f) for f in findings):
        return "REMEDIATION_REQUIRED", False
    return "APPROVED_TO_COMMIT", True


def domain_treatments(
    changes: list[Change],
    lines: dict,
    semantic: dict | None,
    related: list[Change] | None = None,
    role_map: dict[str, str] | None = None,
) -> list[dict]:
    reviewed = set(semantic["domains_reviewed"]) if semantic else set()
    result = []
    for entry in domain_applicability(changes, lines, related=related, role_map=role_map):
        if not entry["applies"]:
            treatment = "NOT_APPLICABLE"
        elif entry["domain"] in reviewed:
            treatment = "SEMANTIC_REVIEW"
        else:
            treatment = "MECHANICAL_ONLY"
        result.append({"domain": entry["domain"], "applies": entry["applies"], "treatment": treatment, "reason": entry["reason"]})
    return result


# Attempt files ------------------------------------------------------------------------------


def next_attempt_number(task_dir: Path) -> int:
    numbers = []
    if task_dir.is_dir():
        for path in task_dir.iterdir():
            match = re.match(r"^review-attempt-(\d+)\.(md|json)$", path.name)
            if match:
                numbers.append(int(match.group(1)))
    return max(numbers, default=0) + 1


def write_attempt(task_dir: Path, build_markdown, build_json) -> tuple[int, Path, Path]:
    """Exclusive-create the .md and .json of the next attempt number; never overwrite an earlier attempt."""
    task_dir.mkdir(parents=True, exist_ok=True)
    while True:
        number = next_attempt_number(task_dir)
        md_path = task_dir / f"review-attempt-{number:03d}.md"
        json_path = task_dir / f"review-attempt-{number:03d}.json"
        # Render first: a failure here must not leave an empty attempt file that later reads as the newest review.
        markdown, sidecar = build_markdown(number), build_json(number)
        created: list[Path] = []
        try:
            for path, content in ((json_path, sidecar), (md_path, markdown)):
                with open(path, "x", encoding="utf-8") as handle:
                    created.append(path)
                    handle.write(content)
            return number, md_path, json_path
        except FileExistsError:
            # Another writer took this number: remove only what this call created and try the next number.
            for path in created:
                path.unlink(missing_ok=True)
            continue
        except BaseException:
            # A write failed (disk full, size limit, text that cannot be encoded) or the run was interrupted.
            # A sidecar without its report would read as an approved review, so remove what this call created.
            for path in created:
                path.unlink(missing_ok=True)
            raise


# Report -------------------------------------------------------------------------------------


def render_report(ctx: dict, number: int) -> str:
    verdict, clean = ctx["verdict"], ctx["verdict"] == "APPROVED_TO_COMMIT"
    findings = ctx["findings"]
    p = {sev: sum(1 for f in findings if f["status"] == "OPEN" and f["severity"] == sev and not is_preexisting(f)) for sev in SEVERITIES}
    pre = [f for f in findings if f["status"] == "OPEN" and is_preexisting(f)]
    resolved = sum(1 for f in findings if f["status"] == "RESOLVED")
    semantic = ctx["semantic"]
    lines = [
        f"# Developer Code Review & Risk Audit Report: {ctx['task_id']} — Attempt {number:03d}",
        "",
        "| Review Metadata | Details |",
        "|---|---|",
        f"| **Task ID** | `{ctx['task_id']}` |",
        f"| **Attempt Number** | `{number:03d}` |",
        "| **Review Mode** | `TASK_SCOPED_DEV_REVIEW` (committed and uncommitted task diff) |",
        f"| **Reviewer Identity** | `{ctx['reviewer']}` |",
        f"| **Timestamp (UTC)** | `{ctx['timestamp']}` |",
        f"| **Classification** | `{ctx['classification']}` (declared `{ctx['declared']}`, computed `{ctx['computed']}`), audit depth `{ctx['audit_depth']}` |",
        f"| **Plan SHA-256** | `{(ctx['plan_sha256'] or 'not recorded')[:12]}` |",
        f"| **Content fingerprint** | `{ctx['fingerprint'][:12]}` |",
        f"| **Affected Repositories** | `{', '.join(ctx['repositories']) or 'docs'}` |",
        f"| **Pre-Commit Verdict** | **`{verdict}`** |",
        f"| **Commit Permission** | **{'PERMITTED' if clean else 'BLOCKED (Must resolve P0-P2 findings)'}** |",
        "",
        "---",
        "",
        "## 1. Executive Summary",
        "",
        f"Task-scoped review of `{ctx['task_id']}` before the local commit, covering committed and uncommitted work.",
        "",
        "### Findings Severity Breakdown (task-related, open)",
        f"- **P0 (Critical Blocker)**: {p['P0']}",
        f"- **P1 (High Severity)**: {p['P1']}",
        f"- **P2 (Medium Severity)**: {p['P2']}",
        f"- **P3 (Minor / Suggestion)**: {p['P3']}",
        f"- **Pre-existing (not blocking)**: {len(pre)}",
        f"- **Resolved Remediation Items**: {resolved}",
        "",
        "---",
        "",
        "## 2. Scoped Files Inspected",
        "",
        "Strictly the files changed by this task (commits since the merge base plus uncommitted work):",
        "",
    ]
    for repo, info in ctx["repositories"].items():
        lines.append(f"### `{repo}` (head `{info['head'][:8]}`, merge base `{(info['merge_base'] or 'none')[:8]}`)")
        lines.extend(f"- `{path}`" for path in info["files"])
        lines.extend(f"- `{path}` (governance ledger: reviewed, added lines scanned, not fingerprinted)" for path in info.get("ledger_files", []))
        lines.append("")
    lines.extend([
        "---",
        "",
        "## 3. TDD Micro-Review Log",
        "",
        "| Batch # | Phase | Target Module | Contract Asserted | Micro-Review Result |",
        "|:---:|:---:|:---|:---|:---:|",
    ])
    if ctx["micro_reviews"]:
        for idx, item in enumerate(ctx["micro_reviews"], 1):
            lines.append(f"| {idx} | `{item.get('phase', 'TDD Batch')}` | `{item.get('target', 'N/A')}` | {item.get('contract', 'N/A')} | **{item.get('result', 'NOT_RECORDED')}** |")
    else:
        lines.append("| – | – | – | No micro-review log was supplied | **NOT_RECORDED** |")
    findings_rules = {f.get("rule", "") for f in findings}

    def status(rule_test) -> str:
        return "FAIL" if any(rule_test(rule) for rule in findings_rules) else "PASS"

    lines.extend([
        "",
        "---",
        "",
        "## 4. Scripted Craftsmanship Checks",
        "",
        "| Check | Standard | Status |",
        "|---|---|:---:|",
        f"| **Layering** | `app/api/` holds no raw queries | {status(lambda r: r == 'BACKEND_LAYERING')} |",
        f"| **Strict typing** | No `Any` in Python, no `any` in TypeScript | {status(lambda r: 'TYPING' in r)} |",
        f"| **Error handling** | No bare `except:` | {status(lambda r: r == 'NO_BARE_EXCEPT')} |",
        f"| **Attribution** | No AI attribution in code or comments | {status(lambda r: r == 'NO_AI_ATTRIBUTION')} |",
        f"| **Relative API paths** | Frontend calls `/api/v1/...` | {status(lambda r: r == 'RELATIVE_API_PATHS')} |",
        "",
        "---",
        "",
        "## 5. Independent Semantic Review",
        "",
    ])
    if semantic:
        lines.extend([
            f"- **Reviewer**: `{semantic['reviewer']}` (model `{semantic['model']}`)",
            f"- **Mode**: {'DEGRADED_VERIFICATION' + (' (' + semantic['degraded_reason'] + ')' if semantic.get('degraded_reason') else '') if semantic['degraded'] else 'independent'}",
            f"- **Domains reviewed**: {', '.join(semantic['domains_reviewed'])}",
            f"- **Summary**: {semantic['summary']}",
            "",
        ])
    elif ctx["classification"] in SEMANTIC_REQUIRED_FROM:
        lines.extend(["Required for this classification but not supplied.", ""])
    else:
        lines.extend([f"Not required for classification `{ctx['classification']}`; the domain table below shows scripted coverage only.", ""])
    lines.extend([
        "## 6. Domain Treatment",
        "",
        "| # | Domain | Treatment | Basis |",
        "|---|---|:---:|---|",
    ])
    for idx, item in enumerate(ctx["domains"], 1):
        lines.append(f"| {idx} | {item['domain']} | **{item['treatment']}** | {item['reason']} |")
    lines.extend([
        "",
        "`MECHANICAL_ONLY` means only the scripted checks above looked at the domain; `audit-task` performs the full domain audit.",
        "",
        "---",
        "",
        "## 7. Findings Ledger & Remediation",
        "",
        "| Finding ID | Severity | Domain | Location | Description | Status |",
        "|---|:---:|---|---|---|:---:|",
    ])
    if findings:
        for f in findings:
            location = f.get("location") or f"{f.get('repo', '')}:{f.get('file', '')}:{f.get('line', '')}"
            note = " (pre-existing)" if is_preexisting(f) else ""
            lines.append(f"| `{f.get('id', 'F-000')}` | **{f['severity']}** | {f.get('domain', 'General')} | `{location}` | {f.get('description', '')}{note} | **{f['status']}** |")
    else:
        lines.append("| — | — | — | — | No findings recorded. | — |")
    lines.extend([
        "",
        "---",
        "",
        "## 8. Pre-Commit Gate Decision",
        "",
        f"- **Verdict**: `{verdict}`",
        f"- **Action**: {'Proceed to the local commit under pick-task Step 11.' if clean else 'STOP: remediate open task-related P0-P2 findings before committing.'}",
        f"- **Binding**: this review covers content fingerprint `{ctx['fingerprint'][:12]}`; `audit_preflight.py` compares it with HEAD.",
        f"- **Next**: `audit-task {ctx['task_id']}` remains mandatory after the commit.",
        "",
    ])
    return "\n".join(lines)


def _schema_finding(finding: dict) -> dict:
    """A finding with the fields review-report.schema.json requires (id, domain, location, description)."""
    location = finding.get("location") or f"{finding.get('repo', '')}:{finding.get('file', '')}:{finding.get('line', '')}"
    return {
        **finding,
        "id": finding.get("id") or "F-000",
        "domain": finding.get("domain") or "General",
        "location": location,
        "description": finding.get("description") or finding.get("summary") or "",
    }


def render_sidecar(ctx: dict, number: int) -> str:
    findings = ctx["findings"]
    blocking_count = sum(1 for f in findings if is_blocking(f))
    payload = {
        "schema_version": 1,
        "task_id": ctx["task_id"],
        "attempt": number,
        "timestamp_utc": ctx["timestamp"],
        "reviewer": ctx["reviewer"],
        "verdict": ctx["verdict"],
        "target_repositories": sorted(ctx["repositories"]),
        "summary": (
            f"{ctx['verdict']}: {blocking_count} blocking finding(s) in {sum(len(i['files']) for i in ctx['repositories'].values())} "
            f"file(s) of {len(ctx['repositories'])} repository(ies); classification {ctx['classification']}"
        ),
        "classification": ctx["classification"],
        "classification_declared": ctx["declared"],
        "classification_computed": ctx["computed"],
        "audit_depth": ctx["audit_depth"],
        "requires_pg_evidence": ctx["requires_pg"],
        "risk_signals": ctx["risk_signals"],
        "plan_sha256": ctx["plan_sha256"],
        "repositories": ctx["repositories"],
        "combined_fingerprint": ctx["fingerprint"],
        "semantic_review": ctx["semantic"],
        "domains": ctx["domains"],
        "findings": [_schema_finding(f) for f in findings],
        "blocking_findings": blocking_count,
        "pre_existing_findings": sum(1 for f in findings if f["status"] == "OPEN" and is_preexisting(f)),
    }
    identity = json.dumps([ctx["task_id"], number, ctx["fingerprint"], ctx["verdict"], findings], sort_keys=True, ensure_ascii=False)
    payload["review_id"] = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


# Command line ----------------------------------------------------------------------------------


def fail(message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    return 2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--task-id", required=True, help="Task ID (e.g. TASK-E00-006)")
    parser.add_argument("--workspace", default=None, help="Workspace root directory")
    parser.add_argument("--reviews-dir", default=None, help="Reviews directory under <docs_root>/agent-work/reviews")
    parser.add_argument("--reviewer", default="Tech Lead developer review", help="Reviewer identifier")
    parser.add_argument("--repos", nargs="*", default=None, help="Affected repositories (default: read from the task's ledger row)")
    parser.add_argument("--findings-json", default=None, help="Extra findings: JSON file path or inline JSON list")
    parser.add_argument("--micro-reviews-json", default=None, help="TDD micro-review log: JSON file path or inline JSON list")
    parser.add_argument("--classification-json", default=None, help="classify_change.py output (required for evaluate)")
    parser.add_argument("--semantic-review-json", default=None, help="Independent semantic review (required for HEAVY and CRITICAL)")
    parser.add_argument("--plan-sha256", default=None, help="SHA-256 of the approved plan (default: read from <docs_root>)")
    parser.add_argument("--action", choices=["diff", "preflight", "evaluate"], default="evaluate", help="Action to perform")
    args = parser.parse_args()

    workspace_root = find_workspace_root(Path(args.workspace) if args.workspace else None)
    try:
        repos = args.repos or repos_from_ledger(workspace_root, args.task_id)
    except ReviewInputError as error:
        return fail(str(error))

    cfg = load_project_config(workspace_root)
    docs_repo = cfg.docs_repo if cfg.source != "missing" else "docs"
    docs_subpath = cfg.docs_subpath if cfg.source != "missing" else ""
    changes, lines, warnings = collect_review_changes(workspace_root, repos)
    files = files_by_repo(changes, docs_repo=docs_repo, docs_subpath=docs_subpath)
    ledgers = ledger_files_by_repo(changes, docs_repo=docs_repo, docs_subpath=docs_subpath)

    if args.action == "diff":
        _files, combined_diff = get_affected_files_and_diff(workspace_root, repos)
        print(f"=== Task-Scoped Diff for {args.task_id} ===")
        for repo, paths in files.items():
            print(f"Repo {repo}: {len(paths)} files changed: {paths}")
        for repo, paths in ledgers.items():
            print(f"Repo {repo}: {len(paths)} governance ledger file(s) changed (reviewed, not fingerprinted): {paths}")
        print(f"Content fingerprint: {combined_fingerprint(workspace_root, files)}")
        for warning in warnings:
            print(f"WARNING: {warning}")
        print("\n" + combined_diff)
        return 0

    auto_findings = scan_craftsmanship_violations(workspace_root, files)
    auto_findings += scan_ledger_additions(workspace_root, ledgers, start=len(auto_findings))

    if args.action == "preflight":
        print(f"Craftsmanship scan found {len(auto_findings)} issue(s):")
        for f in auto_findings:
            print(f"  [{f['severity']}] ({f.get('rule', '')}) {f['repo']}:{f['file']}:{f['line']} - {f['description']}")
        return 0 if not any(f["severity"] in ("P0", "P1", "P2") for f in auto_findings) else 1

    # evaluate: validate every input before anything is written.
    try:
        if not args.classification_json:
            raise ReviewInputError("evaluate requires --classification-json (output of classify_change.py)")
        declared = validate_classification(load_json_argument(args.classification_json, "--classification-json"))
        extra = validate_findings(load_json_argument(args.findings_json, "--findings-json"), "--findings-json") if args.findings_json else []
        micro = validate_micro_reviews(load_json_argument(args.micro_reviews_json, "--micro-reviews-json")) if args.micro_reviews_json else []
        if not changes:
            raise ReviewInputError("no changed files were found in " + ", ".join(repos) + "; nothing to review")
        if warnings:
            raise ReviewInputError("the task diff could not be read completely: " + "; ".join(warnings))
        declared = effective_classification(plan_header(workspace_root, args.task_id).classification, declared)
        role_map = _role_map_from_workspace(workspace_root)
        computed_result = classify(changes, lines, role_map=role_map)
        effective = effective_classification(declared, computed_result.classification)
        fingerprint = combined_fingerprint(workspace_root, files)
        semantic = None
        if args.semantic_review_json:
            semantic = validate_semantic_review(load_json_argument(args.semantic_review_json, "--semantic-review-json"), fingerprint)
        elif effective in SEMANTIC_REQUIRED_FROM:
            raise ReviewInputError(
                f"classification {effective} (declared {declared}, computed {computed_result.classification}) "
                "requires an independent semantic review: pass --semantic-review-json"
            )
    except (ReviewInputError, KeyError, TypeError, ValueError) as error:
        return fail(str(error) if isinstance(error, ReviewInputError) else f"input could not be processed ({type(error).__name__}: {error})")

    cone = dependency_cone(workspace_root, changes)
    related = [Change(*label.split(":", 1), "M") for label in cone["consumers"]]
    all_findings = auto_findings + extra + (semantic["findings"] if semantic else [])
    verdict, _clean = determine_verdict(all_findings)
    repositories = {}
    for repo in dict.fromkeys([*files, *ledgers]):
        repo_path = workspace_root / repo
        paths = files.get(repo, [])
        repositories[repo] = {
            "head": head_sha(repo_path),
            "merge_base": merge_base(repo_path, "origin/main", "main"),
            "files": paths,
            "ledger_files": ledgers.get(repo, []),
            "content_fingerprint": content_fingerprint(repo_path, paths, rev=None),
        }
    cfg = load_project_config(workspace_root)
    docs = cfg.docs_path(workspace_root) if cfg.source != "missing" else (workspace_root / "docs")
    plan_sha = args.plan_sha256 or sha256_file(docs / "agent-work" / "plans" / f"{args.task_id}.md")
    ctx = {
        "task_id": args.task_id,
        "reviewer": args.reviewer,
        "timestamp": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "classification": effective,
        "declared": declared,
        "computed": computed_result.classification,
        "audit_depth": audit_depth_for(effective),
        "requires_pg": computed_result.requires_pg_evidence,
        "risk_signals": computed_result.risk_signals,
        "plan_sha256": plan_sha,
        "fingerprint": fingerprint,
        "files": files,
        "repositories": repositories,
        "semantic": semantic,
        "micro_reviews": micro,
        "domains": domain_treatments(changes, lines, semantic, related, role_map=role_map),
        "findings": all_findings,
        "verdict": verdict,
    }
    reviews_dir = Path(args.reviews_dir) if args.reviews_dir else docs / "agent-work" / "reviews"
    try:
        number, md_path, json_path = write_attempt(
            reviews_dir / args.task_id, lambda n: render_report(ctx, n), lambda n: render_sidecar(ctx, n)
        )
    except (KeyError, TypeError, ValueError, AttributeError, OSError) as error:
        return fail(f"the review could not be rendered or written, so no usable attempt was left behind ({type(error).__name__}: {error})")
    blocking = [f for f in all_findings if is_blocking(f)]
    print(f"Generated review report: {md_path}")
    print(f"Generated review sidecar: {json_path}")
    print(f"Review Verdict: {verdict} (Attempt {number:03d})")
    print(
        f"Findings: P0={sum(1 for f in blocking if f['severity'] == 'P0')}, P1={sum(1 for f in blocking if f['severity'] == 'P1')}, "
        f"P2={sum(1 for f in blocking if f['severity'] == 'P2')}, "
        f"P3={sum(1 for f in all_findings if f['status'] == 'OPEN' and f['severity'] == 'P3' and not is_preexisting(f))}"
    )
    for f in blocking:
        where = f.get("location") or f"{f.get('repo', '')}:{f.get('file', '')}:{f.get('line', '')}"
        print(f"  BLOCKING [{f['severity']}] {f.get('rule', f.get('id', ''))} {where} - {f.get('description', '')}")
    return 0 if verdict == "APPROVED_TO_COMMIT" else 1


if __name__ == "__main__":
    sys.exit(main())
