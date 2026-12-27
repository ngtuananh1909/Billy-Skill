#!/usr/bin/env python3
"""Audit preflight: decide, before any audit work starts, whether a task can be audited.

Every check here corresponds to a Gate C attempt that was wasted on a precondition a script
can verify: a plan or SPEC without an approval digest in DECISIONS.md, a task in the wrong
state, a dirty tree, a ledger SHA that is not HEAD, or a sandbox without the runtime tools.

Exit codes: 0 all checks pass or only warn, 1 at least one check failed, 2 usage or setup error.
Python 3.10+, standard library only. Byte-identical copies live in audit-task and pick-task.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
from typing import Callable, Mapping

sys.path.insert(0, str(Path(__file__).resolve().parent))

from classify_change import CLASS_ORDER, ClassificationResult, _role_map_from_workspace, classify, collect_changes, glob_match, load_rules, plan_template_for  # noqa: E402
from ledger_merge_guard import DEFAULT_FILE as DECISIONS_FILE, LedgerGuardError, read_ledger, removed_records  # noqa: E402
from pg_test_run import PgRunResult, PostgresUnavailable, redact_url, run_pg_tests, throwaway_postgres  # noqa: E402
from workspace_state import (  # noqa: E402
    Change,
    PlanHeader,
    ProjectConfig,
    config_repos_for,
    content_fingerprint,
    dirty_paths,
    find_digest_binding,
    find_task_row,
    head_sha,
    is_generated_record,
    is_governance_ledger,
    load_project_config,
    merge_base,
    merge_plan_headers,
    read_plan_header,
    repos_for,
    sha256_file,
    spec_approval_state,
    spec_ids,
)

AWAITING_AUDIT = "IMPLEMENTED_AWAITING_AUDIT"
CLAIM_FILES = ["agent-work/claims/*.json"]
MIN_PYTHON = (3, 10)
GATE_TIMEOUT_S = 1800

BACKEND_GATES = [
    ("ruff check", ["uv", "run", "--frozen", "ruff", "check", "."]),
    ("ruff format --check", ["uv", "run", "--frozen", "ruff", "format", "--check", "."]),
    ("pytest", ["uv", "run", "--frozen", "pytest", "-q"]),
]
FRONTEND_GATES = [
    ("npm run lint", ["npm", "run", "lint"]),
    ("npm run typecheck", ["npm", "run", "typecheck"]),
    ("npm test", ["npm", "test"]),
    ("npm run build", ["npm", "run", "build"]),
]
GATEWAY_GATES = [("docker compose config", ["docker", "compose", "config", "--quiet"])]
# AI service repositories use the same uv/ruff/pytest gates as the backend by default.
AI_GATES = BACKEND_GATES

# Test modules that cover each skill. The shared core modules always run. The full suite runs
# afterwards, but it contains tests that read live data outside the repository, so its failures warn.
SKILL_CORE_MODULES = ["test_skills_frontmatter", "test_shared_scripts"]
SKILL_MODULES = {
    "audit-task": [
        "test_audit_task_v2", "test_audit_preflight", "test_classify_change", "test_pg_test_run",
        "test_workspace_state", "test_v4", "test_audit_engine_changes", "test_report_compaction",
        "test_ledger_merge_guard", "test_ai_repo_registration",
    ],
    "pick-task": [
        "test_pick_task_review", "test_status_and_branch_flow", "test_audit_preflight", "test_classify_change",
        "test_workspace_state", "test_task_reviewer", "test_context_pack", "test_ledger_merge_guard",
        "test_ai_repo_registration",
    ],
    "audit-epic": ["test_audit_epic", "test_audit_engine_changes", "test_ai_repo_registration"],
    "safe-git-pr": ["test_status_and_branch_flow", "test_ledger_merge_guard", "test_git_convention_title"],
    "jira-sync": ["test_jira_sync"],
    "auto-task": ["test_auto_task"],
    "ba-forge": ["test_ba_forge"],
    "create-task": ["test_skill_version_and_create_task"],
    "review-pr": ["test_review_pr"],
}
# Files outside core-skills/<skill>/ that have their own test module.
SKILL_PATH_MODULES = [
    (r"^(install|update|uninstall|verify)\.(sh|ps1)$", ["test_installer"]),
    (r"^(MANIFEST|plugin)\.json$", ["test_installer", "test_skills_frontmatter"]),
    (r"^config/", ["test_jira_sync"]),
    (r"^resources/scripts/", ["test_skill_version_and_create_task"]),
]
# This module reads the installed ~/.gemini rules, so most of it fails on a machine without them (TASK-E00-014).
# It runs in the advisory full suite only.
SKILL_FULL_SUITE_ONLY = ["test_swarm_model_routing"]
# Tests that read ~/.gemini or a live docs ledger, so they fail on a clean clone.
# A targeted module whose only failures are in this list warns instead of failing.
KNOWN_LIVE_DATA_TESTS = frozenset({
    "test_03_agents_md_integration_section",
    "test_04_gemini_md_preservation_and_standalone_summary",
    "test_live_workspace_e01_dry_run",
    "test_production_dry_run_isolates_sync_test_issues",
})
_FAILED_TEST_RE = re.compile(r"^(?:FAIL|ERROR): (\w+) \(", re.MULTILINE)
_SKILL_PATH_RE = re.compile(r"^(?:core-skills|skills)/([^/]+)/")
_TEST_FILE_RE = re.compile(r"^tests/(test_[A-Za-z0-9_]+)\.py$")

Runner = Callable[[list[str], Path, int], tuple[int, str, str]]
Which = Callable[[str], "str | None"]

_EVIDENCE_LABELS = {
    "backend": "backend",
    "frontend": "frontend",
    "gateway": "gateway",
    "ai": "ai",
    "docs": "docs",
    "kb": "kb",
    "skill": "tooling",
    "skills": "tooling",
}
_EVIDENCE_RE = re.compile(r"\b([A-Za-z0-9._-]+)=([0-9a-f]{7,40})\b")


@dataclass
class CheckResult:
    check_id: str
    status: str  # PASS | FAIL | WARN | SKIP
    message: str
    details: list[str] = field(default_factory=list)


@dataclass
class PreflightReport:
    task_id: str
    checks: list[CheckResult] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(check.status != "FAIL" for check in self.checks)

    @property
    def exit_code(self) -> int:
        return 0 if self.ok else 1

    def to_dict(self) -> dict:
        return {
            "task_id": self.task_id,
            "ok": self.ok,
            "exit_code": self.exit_code,
            "checks": [
                {"check_id": c.check_id, "status": c.status, "message": c.message, "details": c.details}
                for c in self.checks
            ],
        }


def default_runner(cmd: list[str], cwd: Path, timeout: int) -> tuple[int, str, str]:
    try:
        done = subprocess.run(
            cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False
        )
    except FileNotFoundError:
        return 127, "", f"command not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, "", f"timed out after {timeout}s: {' '.join(cmd)}"
    return done.returncode, done.stdout, done.stderr


def _last_line(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else ""


def _plan_files(docs: Path, task_id: str) -> list[Path]:
    plans = docs / "agent-work" / "plans"
    return [plans / f"{task_id}.md", *sorted(plans.glob(f"{task_id}-remediation-*.md"))]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def check_task_row(row, task_id: str, docs: Path, docs_label: str = "docs") -> CheckResult:
    if not (docs / "agent-work" / "TASKS.md").is_file():
        return CheckResult("TASK_ROW", "FAIL", f"agent-work/TASKS.md not found in {docs_label}")
    if row is None:
        return CheckResult("TASK_ROW", "FAIL", f"{task_id} not found in the ledger (matched on the Task cell)")
    if row.status != AWAITING_AUDIT:
        return CheckResult(
            "TASK_ROW", "FAIL", f"status is '{row.status}', expected '{AWAITING_AUDIT}'"
        )
    return CheckResult("TASK_ROW", "PASS", f"{task_id} is {AWAITING_AUDIT}")


def check_plan_bound(task_id: str, docs: Path, decisions: str) -> CheckResult:
    plans = _plan_files(docs, task_id)
    if not plans[0].is_file():
        return CheckResult("PLAN_BOUND", "FAIL", f"Implementation plan missing: agent-work/plans/{task_id}.md")
    bound, problems = [], []
    for plan in plans:
        if not plan.is_file():
            continue
        digest = sha256_file(plan)
        dec_id = find_digest_binding(decisions, "plan", digest)
        if dec_id:
            bound.append(f"{plan.stem}→{dec_id}")
        else:
            problems.append(
                f"plan {plan.stem} is not bound: sha256 {digest[:12]}… matches no plan_content_sha256 in DECISIONS.md"
            )
    if problems:
        return CheckResult("PLAN_BOUND", "FAIL", "; ".join(problems), details=bound)
    return CheckResult("PLAN_BOUND", "PASS", f"{len(bound)} plan(s) bound: " + ", ".join(bound), details=bound)


def check_spec_bound(row, docs: Path, decisions: str) -> CheckResult:
    ids = spec_ids(row.spec)
    if not ids:
        return CheckResult("SPEC_BOUND", "SKIP", "task names no SPEC")
    failures, warnings, passes = [], [], []
    for spec_id in ids:
        path = docs / "specs" / f"{spec_id}.md"
        if not path.is_file():
            failures.append(f"SPEC file missing: specs/{spec_id}.md")
            continue
        state, dec_id = spec_approval_state(decisions, spec_id, sha256_file(path))
        if state == "BOUND":
            passes.append(f"{spec_id}→{dec_id}")
        elif state == "CHANGED_AFTER_APPROVAL":
            failures.append(f"{spec_id} changed after approval ({dec_id}): its current digest is not recorded")
        elif state == "UNBOUND_AFTER_BINDING":
            failures.append(
                f"{spec_id} was approved at {dec_id} without a spec_content_sha256, which every approval from DEC-AW-008 on must record; "
                "its content cannot be compared"
            )
        elif state == "LEGACY_UNBOUND":
            warnings.append(f"{spec_id} was approved before digest binding ({dec_id}); no digest to compare")
        else:
            failures.append(f"{spec_id} has no Gate A approval entry in DECISIONS.md")
    if failures:
        return CheckResult("SPEC_BOUND", "FAIL", "; ".join(failures), details=passes + warnings)
    if warnings:
        return CheckResult("SPEC_BOUND", "WARN", "; ".join(warnings), details=passes)
    return CheckResult("SPEC_BOUND", "PASS", "SPEC digest bound: " + ", ".join(passes), details=passes)


def check_clean_trees(
    workspace: Path,
    repo_names: list[str],
    docs_repo: str = "docs",
    docs_subpath: str = "",
) -> CheckResult:
    problems = []
    prefix = f"{docs_subpath.strip('/')}/" if docs_subpath.strip("/") else ""
    claim_globs = [f"{prefix}{pat}" for pat in CLAIM_FILES] if prefix else CLAIM_FILES
    for name in repo_names:
        repo = workspace if name in ("", ".") else (workspace / name)
        if not (repo / ".git").exists():
            problems.append(f"{name}: repository not found at {repo}")
            continue
        dirty = dirty_paths(repo, ignore=claim_globs if name == docs_repo else ())
        if dirty:
            shown = ", ".join(dirty[:5]) + (f" (+{len(dirty) - 5} more)" if len(dirty) > 5 else "")
            problems.append(f"{name}: uncommitted changes in {shown}")
    if problems:
        return CheckResult("CLEAN_TREES", "FAIL", "; ".join(problems))
    return CheckResult("CLEAN_TREES", "PASS", "clean: " + ", ".join(repo_names))


def check_target_shas(
    workspace: Path,
    row,
    repo_names: list[str],
    docs_repo: str = "docs",
    config: ProjectConfig | None = None,
) -> CheckResult:
    recorded = {}
    role_map: dict[str, str] = {}
    if config is not None and config.source in ("team_yaml", "on_disk_ba"):
        for rcfg in config.repositories:
            role_map[rcfg.role.lower()] = rcfg.name
            role_map[rcfg.name.lower()] = rcfg.name
    for label, sha in _EVIDENCE_RE.findall(row.test_evidence):
        low = label.lower()
        target_name = role_map.get(low) or _EVIDENCE_LABELS.get(low) or label
        recorded.setdefault(target_name, sha.lower())
        recorded.setdefault(low, sha.lower())
    problems, matched = [], []
    for name in repo_names:
        repo = workspace if name in ("", ".") else (workspace / name)
        head = head_sha(repo)
        sha = recorded.get(name) or recorded.get(name.lower())
        if name == docs_repo:
            # Audit records are committed to docs after the checkpoint, so HEAD moves on legitimately.
            if sha and head:
                ancestor = subprocess.run(
                    ["git", "-C", str(repo), "merge-base", "--is-ancestor", sha, "HEAD"],
                    capture_output=True,
                    check=False,
                )
                if ancestor.returncode != 0:
                    problems.append(f"{name}: ledger SHA {sha} is not an ancestor of HEAD {head[:7]}")
                else:
                    matched.append(f"{name}={sha}")
            continue
        if not sha:
            problems.append(f"{name}: no SHA recorded in the ledger Test evidence cell")
        elif not head:
            problems.append(f"{name}: cannot read HEAD")
        elif not head.startswith(sha):
            problems.append(f"{name}: ledger says {sha} but HEAD is {head[:7]}")
        else:
            matched.append(f"{name}={sha}")
    if problems:
        return CheckResult("TARGET_SHAS", "FAIL", "; ".join(problems), details=matched)
    return CheckResult("TARGET_SHAS", "PASS", "ledger SHAs equal HEAD: " + (", ".join(matched) or "docs-only task"), details=matched)


def check_environment(
    workspace: Path,
    repo_names: list[str],
    runner: Runner,
    which: Which,
    config: ProjectConfig | None = None,
) -> CheckResult:
    missing: list[str] = []
    notes: list[str] = []
    if sys.version_info < MIN_PYTHON:
        missing.append(f"python>={MIN_PYTHON[0]}.{MIN_PYTHON[1]} (running {sys.version_info.major}.{sys.version_info.minor})")
    if not which("git"):
        missing.append("git")

    if config is not None and config.source in ("team_yaml", "on_disk_ba"):
        for name in repo_names:
            rdir = config.repo_dir(workspace, name)
            if not rdir.is_dir():
                missing.append(f"{name} repository directory not found at {rdir}")
                continue
            rcfg = config.repo_by_name(name)
            gates = rcfg.gates if rcfg else []
            for cmd_str in gates:
                parts = shlex.split(cmd_str)
                if parts and not which(parts[0]):
                    missing.append(f"{parts[0]} (for {name} gate '{cmd_str}')")
            if rcfg and rcfg.role == "frontend" and (rdir / "package.json").is_file() and not (rdir / "node_modules").is_dir():
                missing.append(f"{name}/node_modules (run npm ci)")
        if missing:
            return CheckResult("ENVIRONMENT", "FAIL", "missing or broken: " + "; ".join(missing))
        notes.append("git, python " + f"{sys.version_info.major}.{sys.version_info.minor}")
        return CheckResult("ENVIRONMENT", "PASS", "tools available for " + (", ".join(repo_names) or "docs") + f" ({'; '.join(notes)})")

    uv_repos = [repo for repo in ("backend", "ai") if repo in repo_names]
    if uv_repos and not which("uv"):
        missing.append("uv")
    elif uv_repos:
        for repo in uv_repos:
            if not (workspace / repo).is_dir():
                missing.append(f"{repo} repository directory (configure in .agent/team.yaml)")
                continue
            code, _out, err = runner(
                ["uv", "run", "--no-sync", "python", "-c", "import fastapi, sqlalchemy"],
                workspace / repo,
                180,
            )
            if code != 0:
                label = "backend" if repo == "backend" else repo
                missing.append(f"{label} environment cannot import fastapi and sqlalchemy ({_last_line(err) or 'exit ' + str(code)})")
    if "frontend" in repo_names:
        for tool in ("node", "npm"):
            if not which(tool):
                missing.append(tool)
        if not (workspace / "frontend" / "node_modules").is_dir():
            missing.append("frontend/node_modules (run npm ci)")
    if "gateway" in repo_names:
        if not which("docker"):
            missing.append("docker")
        else:
            code, _out, err = runner(["docker", "compose", "version"], workspace / "gateway", 60)
            if code != 0:
                missing.append(f"docker compose ({_last_line(err) or 'exit ' + str(code)})")
    if missing:
        return CheckResult("ENVIRONMENT", "FAIL", "missing or broken: " + "; ".join(missing))
    notes.append("git, python " + f"{sys.version_info.major}.{sys.version_info.minor}")
    return CheckResult("ENVIRONMENT", "PASS", "tools available for " + ", ".join(repo_names) + f" ({'; '.join(notes)})")


@dataclass
class TaskDiff:
    """The task's real change set, read once and shared by the classification, gate and PostgreSQL checks."""

    header: PlanHeader
    changes: list[Change] = field(default_factory=list)
    result: ClassificationResult | None = None
    warnings: list[str] = field(default_factory=list)


def read_task_diff(
    workspace: Path,
    header: PlanHeader,
    repo_names: list[str],
    docs_repo: str = "docs",
    docs_subpath: str = "",
) -> TaskDiff:
    changes, lines, warnings = collect_changes(workspace, repo_names)
    # Generated task records (plans, audits, reviews, epic audits, evidence) are not part of the change.
    # The governance ledgers are: their KB pins count and a ledger-only change needs a review.
    changes = [
        c for c in changes if not is_generated_record(c.repo, c.path, docs_repo=docs_repo, docs_subpath=docs_subpath)
    ]
    lines = {
        key: value
        for key, value in lines.items()
        if not is_generated_record(*key, docs_repo=docs_repo, docs_subpath=docs_subpath)
    }
    role_map = _role_map_from_workspace(workspace)
    result = classify(changes, lines, role_map=role_map) if changes and not warnings else None
    return TaskDiff(header=header, changes=changes, result=result, warnings=warnings)


def check_diff_readable(diff: TaskDiff) -> CheckResult:
    """The classification, scope, KB, review and PostgreSQL checks all read this diff; an unreadable one proves nothing."""
    if diff.warnings:
        return CheckResult(
            "DIFF_READABLE", "FAIL",
            "the task diff cannot be read, so scope, classification, review and PostgreSQL checks are unverified: " + "; ".join(diff.warnings),
        )
    return CheckResult("DIFF_READABLE", "PASS", f"{len(diff.changes)} changed file(s) read since the merge base")


def check_classification(diff: TaskDiff) -> CheckResult:
    """Compare the class computed from the real diff with the class the plan header declares."""
    if diff.warnings:
        return CheckResult("CLASSIFICATION", "WARN", "classification not verified: " + "; ".join(diff.warnings))
    result = diff.result
    if result is None:
        return CheckResult("CLASSIFICATION", "WARN", "no changed files since the merge base; classification not verified")
    signal_ids = ", ".join(list(dict.fromkeys(s["id"] for s in result.risk_signals))[:4])
    postgres = "; PostgreSQL evidence required" if result.requires_pg_evidence else ""
    declared = diff.header.classification
    details = [s["id"] for s in result.risk_signals]
    if declared not in CLASS_ORDER:
        return CheckResult(
            "CLASSIFICATION",
            "WARN",
            f"plan declares no classification; computed {result.classification} ({result.audit_depth} audit depth){postgres}",
            details=details,
        )
    if CLASS_ORDER.index(result.classification) > CLASS_ORDER.index(declared):
        return CheckResult(
            "CLASSIFICATION",
            "WARN",
            f"computed {result.classification} is above the declared {declared} ({signal_ids}){postgres}; audit at {result.audit_depth} depth",
            details=details,
        )
    return CheckResult(
        "CLASSIFICATION",
        "PASS",
        f"declared {declared}, computed {result.classification} ({result.audit_depth} audit depth){postgres}",
        details=details,
    )


_REPO_PREFIX_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_TEST_PATH_RE = re.compile(r"(^|/)(tests?|__tests__)/|(^|/)test_[^/]*$|\.(test|spec)\.[A-Za-z0-9]+$")
_LISTED = 5


def _split_repo_pattern(value: str) -> tuple[str | None, str]:
    """'repo:glob' names one repository; a bare glob applies to every repository."""
    repo, separator, pattern = value.partition(":")
    if separator and _REPO_PREFIX_RE.match(repo):
        return repo, pattern
    return None, value


def _declared(change: Change, patterns: list[tuple[str | None, str]]) -> bool:
    return any(repo in (None, change.repo) and glob_match(pattern, change.path) for repo, pattern in patterns)


def _shown(paths: list[str]) -> str:
    return ", ".join(paths[:_LISTED]) + (f" (+{len(paths) - _LISTED} more)" if len(paths) > _LISTED else "")


def check_plan_scope(
    diff: TaskDiff,
    accept_undeclared: list[str],
    docs_repo: str = "docs",
    docs_subpath: str = "",
) -> CheckResult:
    """Every changed file must be one the approved plan declared; production code outside it fails."""
    if diff.warnings:
        return CheckResult("PLAN_SCOPE", "WARN", "scope not verified: " + "; ".join(diff.warnings))
    if not diff.changes:
        return CheckResult("PLAN_SCOPE", "SKIP", "no changed files since the merge base")
    header = diff.header
    if not header.has_header:
        return CheckResult("PLAN_SCOPE", "WARN", "plan has no front-matter header, so its declared files cannot be compared")
    if not header.declared_files:
        return CheckResult("PLAN_SCOPE", "WARN", "plan header declares no files (declared_files is empty)")
    patterns = [_split_repo_pattern(v) for v in [*header.declared_files, *header.kb_files, *accept_undeclared]]
    non_code = load_rules()["non_code_extensions"]
    production, other = [], []
    for change in diff.changes:
        # Every task updates the governance ledgers (its row, its approval records), so no plan declares them.
        if is_governance_ledger(change.repo, change.path, docs_repo=docs_repo, docs_subpath=docs_subpath) or _declared(change, patterns):
            continue
        label = f"{change.repo}:{change.path}"
        is_code = not any(change.path.lower().endswith(ext) for ext in non_code)
        (production if is_code and not _TEST_PATH_RE.search(change.path) else other).append(label)
    declared = header.classification if header.classification in CLASS_ORDER else ""
    computed = diff.result.classification if diff.result else ""
    effective = max([c for c in (declared, computed) if c], key=CLASS_ORDER.index, default="")
    if production and effective != "LIGHT":
        listing = _shown(production)
        return CheckResult(
            "PLAN_SCOPE",
            "FAIL",
            f"{len(production)} production file(s) changed outside the plan's declared files: {listing}; "
            "approve a remediation plan that declares them (it extends the scope), "
            "or agree to the paths with audit_preflight.py --accept-undeclared repo:path",
            details=production + other,
        )
    leftovers = production + other
    if leftovers:
        return CheckResult(
            "PLAN_SCOPE", "WARN", f"{len(leftovers)} changed file(s) are not in the plan's declared files: {_shown(leftovers)}", details=leftovers
        )
    return CheckResult("PLAN_SCOPE", "PASS", f"all {len(diff.changes)} changed file(s) are declared by the plan")


def check_kb_valid(workspace: Path, repo_names: list[str], runner: Runner, kb_repo: str = "") -> CheckResult:
    if not kb_repo or kb_repo not in repo_names:
        return CheckResult("KB_VALID", "SKIP", "knowledge-base is not part of the task")
    kb = workspace / kb_repo
    if not (kb / "scripts" / "validate_kb.py").is_file():
        return CheckResult("KB_VALID", "SKIP", f"{kb_repo}/scripts/validate_kb.py not found")
    code, out, err = runner(["python3", "scripts/validate_kb.py"], kb, 120)
    if code != 0:
        return CheckResult("KB_VALID", "FAIL", f"validate_kb.py failed (exit {code}): {_last_line(err) or _last_line(out)}")
    return CheckResult("KB_VALID", "PASS", "validate_kb.py reported no errors")


def _pin_hits(knowledge_map: dict, changes: list[Change]) -> list[dict]:
    changed = {(c.repo, c.path) for c in changes} | {(c.repo, c.old_path) for c in changes if c.old_path}
    hits = []
    for entry in knowledge_map.get("entries", []):
        for ref in entry.get("source_refs", []):
            if (ref.get("repo"), ref.get("path")) in changed:
                hits.append({"kb_id": entry.get("kb_id", "?"), "repo": ref["repo"], "path": ref["path"], "pinned": ref.get("content_sha256", "")})
    return hits


def _decisions_only_appended(workspace: Path, docs_repo: str = "docs") -> bool:
    """True when the task's DECISIONS.md change, merge base to HEAD, removes or edits no DEC-AW record."""
    docs = workspace / docs_repo
    base = merge_base(docs, "origin/main", "main")
    if not base:
        return False
    try:
        return not removed_records(read_ledger(docs, base, DECISIONS_FILE), read_ledger(docs, "HEAD", DECISIONS_FILE))
    except LedgerGuardError:
        return False


def check_kb_pins(
    workspace: Path,
    repo_names: list[str],
    diff: TaskDiff,
    kb_repo: str = "",
    docs_repo: str = "docs",
) -> CheckResult:
    """KB entries pin the files they summarise; changing a pinned file needs a declared, completed KB update.

    One exception: every approval appends a record to DECISIONS.md, which several KB entries pin. When the task
    only appended records there, those pins warn under every KB Impact and need no re-pin.
    """
    if not kb_repo:
        return CheckResult("KB_PINS", "SKIP", "no knowledge-base configured")
    map_path = workspace / kb_repo / "KNOWLEDGE_MAP.json"
    if not map_path.is_file():
        return CheckResult("KB_PINS", "SKIP", f"{kb_repo}/KNOWLEDGE_MAP.json not found")
    try:
        knowledge_map = json.loads(map_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        return CheckResult("KB_PINS", "FAIL", f"KNOWLEDGE_MAP.json is unreadable: {error}")
    if diff.warnings:
        return CheckResult("KB_PINS", "WARN", "KB pins not verified: " + "; ".join(diff.warnings))
    hits = _pin_hits(knowledge_map, diff.changes)
    if not hits:
        return CheckResult("KB_PINS", "PASS", "no KB source pin points at a file this task changed")
    on_decisions = [h for h in hits if (h["repo"], h["path"]) == (docs_repo, DECISIONS_FILE)]
    appended = on_decisions if on_decisions and _decisions_only_appended(workspace, docs_repo=docs_repo) else []
    if not appended:
        return _check_pinned_changes(workspace, diff, hits, kb_repo=kb_repo)
    note = (
        f"{len(appended)} KB pin(s) point at {docs_repo}:{DECISIONS_FILE}, to which this task only appended records; "
        f"verify each statement still holds, no re-pin needed: {_shown([h['kb_id'] for h in appended])}"
    )
    details = [f"{h['kb_id']} {h['repo']}:{h['path']} (append only)" for h in appended]
    others = [h for h in hits if h not in appended]
    if not others:
        return CheckResult("KB_PINS", "WARN", note, details=details)
    result = _check_pinned_changes(workspace, diff, others, kb_repo=kb_repo)
    status = "FAIL" if result.status == "FAIL" else "WARN"
    return CheckResult("KB_PINS", status, f"{result.message}; {note}", details=result.details + details)


def _check_pinned_changes(workspace: Path, diff: TaskDiff, hits: list[dict], kb_repo: str = "") -> CheckResult:
    """The KB Impact rules for changed files that KB entries pin."""
    listing = _shown([f"{h['kb_id']} -> {h['repo']}:{h['path']}" for h in hits])
    impact = diff.header.kb_impact
    details = [f"{h['kb_id']} {h['repo']}:{h['path']}" for h in hits]
    if impact == "NONE":
        return CheckResult("KB_PINS", "FAIL", f"plan says KB Impact: NONE but {len(hits)} KB pin(s) point at changed files: {listing}", details=details)
    if impact == "VERIFY_ONLY":
        return CheckResult("KB_PINS", "WARN", f"KB Impact: VERIFY_ONLY, {len(hits)} KB pin(s) point at changed files; verify each statement still holds: {listing}", details=details)
    if impact != "UPDATE_REQUIRED":
        return CheckResult("KB_PINS", "WARN", f"plan has no KB Impact declaration but {len(hits)} KB pin(s) point at changed files: {listing}", details=details)
    problems = []
    for hit in hits:
        current = sha256_file(workspace / hit["repo"] / hit["path"])
        if not current:
            problems.append(f"{hit['kb_id']} {hit['repo']}:{hit['path']} (missing)")
        elif current != hit["pinned"]:
            problems.append(f"{hit['kb_id']} {hit['repo']}:{hit['path']} (stale)")
    if problems:
        return CheckResult("KB_PINS", "FAIL", f"KB Impact: UPDATE_REQUIRED but {len(problems)} pin(s) are stale: {_shown(problems)}; re-pin them in KNOWLEDGE_MAP.json", details=problems)
    if not any(c.repo == kb_repo for c in diff.changes):
        return CheckResult("KB_PINS", "FAIL", f"KB Impact: UPDATE_REQUIRED but {kb_repo or 'KB repo'} has no commit on this branch")
    return CheckResult("KB_PINS", "PASS", f"{len(hits)} KB pin(s) re-pinned and {kb_repo or 'KB repo'} has commits", details=details)


@dataclass
class ReviewState:
    number: int = 0
    markdown: bool = False
    data: dict | None = None
    error: str = ""


def load_latest_review(docs: Path, task_id: str) -> ReviewState:
    """The newest review attempt of a task: its number, and its JSON sidecar when it has one."""
    directory = docs / "agent-work" / "reviews" / task_id
    numbers = set()
    if directory.is_dir():
        for path in directory.iterdir():
            match = re.match(r"^review-attempt-(\d+)\.(md|json)$", path.name)
            if match:
                numbers.add(int(match.group(1)))
    if not numbers:
        return ReviewState()
    number = max(numbers)
    state = ReviewState(number=number, markdown=(directory / f"review-attempt-{number:03d}.md").is_file())
    sidecar = directory / f"review-attempt-{number:03d}.json"
    if sidecar.is_file():
        try:
            data = json.loads(sidecar.read_text(encoding="utf-8"))
            state.data = data if isinstance(data, dict) else None
            if state.data is None:
                state.error = "the sidecar is not a JSON object"
        except (OSError, ValueError) as error:
            state.error = f"the sidecar is unreadable ({error})"
    return state


def check_review_present(
    workspace: Path,
    review: ReviewState,
    diff: TaskDiff,
    task_id: str,
    docs_repo: str = "docs",
    docs_subpath: str = "",
) -> CheckResult:
    """A pre-commit review must exist, approve the work, and cover exactly the content now at HEAD."""
    if diff.warnings or not diff.changes:
        return CheckResult("REVIEW_PRESENT", "SKIP", "no changed files to review")
    if review.number == 0:
        return CheckResult("REVIEW_PRESENT", "FAIL", f"no pre-commit review found under agent-work/reviews/{task_id}/")
    label = f"review attempt {review.number:03d}"
    if review.error:
        return CheckResult("REVIEW_PRESENT", "FAIL", f"{label}: {review.error}")
    if review.data is None:
        return CheckResult("REVIEW_PRESENT", "WARN", f"{label} has no JSON sidecar (legacy review); its content cannot be compared with HEAD")
    data = review.data
    if data.get("verdict") != "APPROVED_TO_COMMIT":
        return CheckResult("REVIEW_PRESENT", "FAIL", f"{label} verdict is {data.get('verdict')}, not APPROVED_TO_COMMIT")
    reviewed = data.get("repositories", {})
    problems = []
    by_repo: dict[str, list[str]] = {}
    for change in diff.changes:
        # Governance ledgers change again after the review (the checkpoint), and older sidecars never listed them.
        if not is_governance_ledger(change.repo, change.path, docs_repo=docs_repo, docs_subpath=docs_subpath):
            by_repo.setdefault(change.repo, []).append(change.path)
    for repo, paths in sorted(by_repo.items()):
        info = reviewed.get(repo)
        if info is None:
            problems.append(f"{repo} has {len(paths)} changed file(s) but the review did not cover it")
            continue
        missing = sorted(set(paths) - set(info.get("files", [])))
        if missing:
            problems.append(f"{repo}: changed file(s) the review never listed: {_shown(missing)}")
    for repo, info in sorted(reviewed.items()):
        files = info.get("files", [])
        current = content_fingerprint(workspace / repo, files, rev="HEAD")
        if current != info.get("content_fingerprint"):
            problems.append(f"{repo}: the content of {len(files)} reviewed file(s) changed since the review")
    if problems:
        return CheckResult("REVIEW_PRESENT", "FAIL", f"{label} does not match HEAD: " + "; ".join(problems), details=problems)
    covered = sum(len(info.get("files", [])) for info in reviewed.values())
    return CheckResult("REVIEW_PRESENT", "PASS", f"{label} approved and covers {covered} file(s) in {len(reviewed)} repo(s); fingerprints match HEAD")


def check_semantic_review(review: ReviewState, diff: TaskDiff) -> CheckResult:
    """HEAVY and CRITICAL changes need an independent semantic review. The class comes from the real diff."""
    declared = diff.header.classification if diff.header.classification in CLASS_ORDER else ""
    computed = diff.result.classification if diff.result else ""
    effective = max([c for c in (declared, computed) if c], key=CLASS_ORDER.index, default="")
    if effective not in ("HEAVY", "CRITICAL"):
        return CheckResult("SEMANTIC_REVIEW", "SKIP", f"classification {effective or 'unknown'} does not require a semantic review")
    semantic = (review.data or {}).get("semantic_review")
    if not semantic:
        return CheckResult(
            "SEMANTIC_REVIEW", "FAIL",
            f"classification {effective} requires an independent semantic review, but review attempt {review.number:03d} has none"
            if review.number else f"classification {effective} requires an independent semantic review, and no review exists",
        )
    who = f"{semantic.get('reviewer', '?')} ({semantic.get('model', '?')})"
    recorded = semantic.get("content_fingerprint")
    if not isinstance(recorded, str) or not recorded:
        return CheckResult("SEMANTIC_REVIEW", "FAIL", f"the semantic review by {who} has no content_fingerprint, so it is not bound to the code it reviewed")
    if recorded != (review.data or {}).get("combined_fingerprint"):
        return CheckResult("SEMANTIC_REVIEW", "FAIL", f"the semantic review by {who} was written for different content than the review that records it")
    if semantic.get("degraded"):
        reason = semantic.get("degraded_reason")
        return CheckResult("SEMANTIC_REVIEW", "WARN", f"DEGRADED_VERIFICATION by {who}" + (f": {reason}" if reason else ""))
    return CheckResult("SEMANTIC_REVIEW", "PASS", f"independent semantic review by {who} covered {len(semantic.get('domains_reviewed', []))} domain(s)")


def check_plan_size(docs: Path, task_id: str, diff: TaskDiff) -> CheckResult:
    """A plan has a size budget by class (LIGHT 3 KB, MEDIUM 8 KB, HEAVY and CRITICAL 15 KB). Over budget only warns."""
    plan = docs / "agent-work" / "plans" / f"{task_id}.md"
    if not plan.is_file():
        return CheckResult("PLAN_SIZE", "SKIP", "no plan file to measure")
    declared = diff.header.classification if diff.header.classification in CLASS_ORDER else ""
    computed = diff.result.classification if diff.result else ""
    effective = max([c for c in (declared, computed) if c], key=CLASS_ORDER.index, default="MEDIUM")
    _template, budget = plan_template_for(effective)
    size = plan.stat().st_size
    if size > budget:
        return CheckResult(
            "PLAN_SIZE", "WARN",
            f"plan is {size} bytes, above the {effective} budget of {budget} bytes; shorter plans are faster to review and approve",
        )
    return CheckResult("PLAN_SIZE", "PASS", f"plan is {size} bytes, within the {effective} budget of {budget} bytes")


def _skill_test_modules(changes: list[Change], tooling_repo: str = "tooling") -> list[str]:
    modules = list(SKILL_CORE_MODULES)
    for change in changes:
        if tooling_repo and change.repo != tooling_repo:
            continue
        skill = _SKILL_PATH_RE.match(change.path)
        if skill:
            modules.extend(SKILL_MODULES.get(skill.group(1), []))
        for pattern, mapped in SKILL_PATH_MODULES:
            if re.match(pattern, change.path):
                modules.extend(mapped)
        test_file = _TEST_FILE_RE.match(change.path)
        if test_file and change.change_type != "D":
            modules.append(test_file.group(1))
    return sorted({f"tests.{name}" for name in modules})


def _only_known_live_data_failures(repo: str, output: str, tooling_repo: str = "tooling") -> list[str]:
    """The failing test names when every failure is a known live-data test, else an empty list."""
    if tooling_repo and repo != tooling_repo:
        return []
    failed = sorted(set(_FAILED_TEST_RE.findall(output)))
    return failed if failed and all(name in KNOWN_LIVE_DATA_TESTS for name in failed) else []


def _gates_for(
    repo: str,
    changes: list[Change],
    config: ProjectConfig | None = None,
) -> tuple[list[tuple[str, list[str]]], list[tuple[str, list[str]]]]:
    """(blocking gates, warn-only gates) for one repository."""
    if config is not None and config.source in ("team_yaml", "on_disk_ba"):
        rcfg = config.repo_by_name(repo)
        if rcfg and rcfg.gates:
            return [(cmd, shlex.split(cmd)) for cmd in rcfg.gates if shlex.split(cmd)], []
        if rcfg and rcfg.role == "tooling":
            targeted = ("targeted tests", ["python3", "-m", "unittest", *_skill_test_modules(changes, tooling_repo=repo)])
            full = ("full suite", ["python3", "-m", "unittest", "discover", "-s", "tests", "-t", "tests"])
            return [targeted], [full]
        return [], []
    if repo == "backend":
        return BACKEND_GATES, []
    if repo == "frontend":
        return FRONTEND_GATES, []
    if repo == "gateway":
        return GATEWAY_GATES, []
    if repo == "ai":
        return AI_GATES, []
    if repo == "tooling":
        targeted = ("targeted tests", ["python3", "-m", "unittest", *_skill_test_modules(changes, tooling_repo=repo)])
        full = ("full suite", ["python3", "-m", "unittest", "discover", "-s", "tests", "-t", "tests"])
        return [targeted], [full]
    return [], []


def check_gates(
    workspace: Path,
    repo_names: list[str],
    changes: list[Change],
    run_gates: bool,
    clean_ok: bool,
    runner: Runner,
    config: ProjectConfig | None = None,
) -> CheckResult:
    """Run each repository's quality gates, one command at a time, at the committed state."""
    if not run_gates:
        return CheckResult("GATES_AT_COMMIT", "SKIP", "gates not run; pass --run-gates to run them at HEAD")
    if not clean_ok:
        return CheckResult("GATES_AT_COMMIT", "SKIP", "working tree is not clean; gates only count at a committed state")
    failures, warnings, passed = [], [], []
    for repo in repo_names:
        repo_cwd = config.repo_dir(workspace, repo) if config else (workspace / repo)
        blocking, advisory = _gates_for(repo, changes, config=config)
        for label, cmd in blocking:
            code, out, err = runner(cmd, repo_cwd, GATE_TIMEOUT_S)
            if code == 0:
                passed.append(f"{repo}: {label}")
                continue
            rcfg = config.repo_by_name(repo) if config is not None else None
            tooling_repo = repo if (rcfg is not None and rcfg.role == "tooling") else "tooling"
            known = _only_known_live_data_failures(repo, out + "\n" + err, tooling_repo=tooling_repo)
            if known:
                warnings.append(f"{repo}: {label} failed only in tests that read live data ({', '.join(known)}); see TASK-E00-014")
            else:
                failures.append(f"{repo}: {label} failed (exit {code}): {_last_line(err) or _last_line(out)}")
        for label, cmd in advisory:
            code, out, err = runner(cmd, workspace / repo, GATE_TIMEOUT_S)
            if code != 0:
                warnings.append(f"{repo}: {label} failed (exit {code}): {_last_line(err) or _last_line(out)}; it includes tests that read live data")
            else:
                passed.append(f"{repo}: {label}")
    if failures:
        return CheckResult("GATES_AT_COMMIT", "FAIL", "; ".join(failures + warnings), details=passed)
    if warnings:
        return CheckResult("GATES_AT_COMMIT", "WARN", "; ".join(warnings), details=passed)
    if not passed:
        return CheckResult("GATES_AT_COMMIT", "SKIP", "no repository with automated gates")
    return CheckResult("GATES_AT_COMMIT", "PASS", f"{len(passed)} gate(s) passed one at a time at HEAD", details=passed)


def _default_pg_runner(environ: Mapping[str, str]) -> Callable[[Path], PgRunResult]:
    def run(backend: Path) -> PgRunResult:
        supplied = environ.get("MIGRATION_DATABASE_URL", "").strip()
        if supplied:
            from urllib.parse import urlsplit

            return run_pg_tests(backend, supplied, secrets=[urlsplit(supplied).password or ""])
        with throwaway_postgres() as database:
            return run_pg_tests(backend, database.url, secrets=database.secrets)

    return run


def check_pg_evidence(
    workspace: Path,
    repo_names: list[str],
    diff: TaskDiff,
    run_gates: bool,
    clean_ok: bool,
    runner: Runner,
    which: Which,
    environ: Mapping[str, str],
    pg_runner: Callable[[Path], PgRunResult],
) -> CheckResult:
    """The diff touches PostgreSQL-only code, so a run on a real PostgreSQL with zero skips is required."""
    cfg = load_project_config(workspace)
    backend_names = [r.name for r in cfg.repos_for_role("backend")] or (["backend"] if "backend" in repo_names else [])
    backend_repo = next((r for r in backend_names if r in repo_names), "")
    if not backend_repo or diff.result is None or not diff.result.requires_pg_evidence:
        return CheckResult("PG_EVIDENCE", "SKIP", "the diff has no PostgreSQL-only code")
    supplied = environ.get("MIGRATION_DATABASE_URL", "").strip()
    if not run_gates:
        if supplied:
            return CheckResult("PG_EVIDENCE", "PASS", f"PostgreSQL evidence required; MIGRATION_DATABASE_URL is set ({redact_url(supplied)})")
        if not which("docker"):
            reason = "docker is not installed"
        else:
            code, _out, err = runner(["docker", "info", "--format", "{{.ServerVersion}}"], workspace, 30)
            if code == 0:
                return CheckResult("PG_EVIDENCE", "PASS", "PostgreSQL evidence required; a throwaway postgres:16-alpine container can be started")
            reason = f"the Docker daemon is not running ({_last_line(err) or 'exit ' + str(code)})"
        return CheckResult(
            "PG_EVIDENCE",
            "FAIL",
            f"PostgreSQL evidence is required (the diff touches PostgreSQL-only code) but none is available: set MIGRATION_DATABASE_URL or start Docker; {reason}",
        )
    if not clean_ok:
        return CheckResult("PG_EVIDENCE", "SKIP", "working tree is not clean; PostgreSQL tests only count at a committed state")
    try:
        result = pg_runner(cfg.repo_dir(workspace, backend_repo) if cfg.source != "missing" else (workspace / backend_repo))
    except PostgresUnavailable as error:
        return CheckResult("PG_EVIDENCE", "FAIL", f"PostgreSQL unavailable: {error}")
    if result.ok:
        return CheckResult(
            "PG_EVIDENCE",
            "PASS",
            f"{result.summary.passed} passed, 0 skipped, 0 failed on PostgreSQL in {result.duration_s:.0f}s",
            details=[result.command_redacted],
        )
    return CheckResult("PG_EVIDENCE", "FAIL", f"the PostgreSQL run is not evidence: {result.reason}", details=result.skip_reasons[:5])


def run_preflight(
    workspace: Path,
    task_id: str,
    *,
    runner: Runner | None = None,
    which: Which | None = None,
    run_gates: bool = False,
    environ: Mapping[str, str] | None = None,
    pg_runner: Callable[[Path], PgRunResult] | None = None,
    accept_undeclared: list[str] | None = None,
) -> PreflightReport:
    runner = runner or default_runner
    which = which or shutil.which
    environ = os.environ if environ is None else environ
    pg_runner = pg_runner or _default_pg_runner(environ)
    config = load_project_config(workspace)
    report = PreflightReport(task_id)
    if config.source == "missing":
        report.checks.append(
            CheckResult(
                "TASK_ROW",
                "FAIL",
                "No .agent/team.yaml or task ledger found — scan workspace, ask user, and create .agent/team.yaml first",
            )
        )
        for check_id in (
            "PLAN_BOUND", "SPEC_BOUND", "CLEAN_TREES", "TARGET_SHAS", "ENVIRONMENT",
            "DIFF_READABLE", "CLASSIFICATION", "PLAN_SCOPE", "PLAN_SIZE", "KB_VALID", "KB_PINS", "REVIEW_PRESENT", "SEMANTIC_REVIEW", "GATES_AT_COMMIT", "PG_EVIDENCE",
        ):
            report.checks.append(CheckResult(check_id, "SKIP", "missing project config"))
        return report

    docs = config.docs_path(workspace)
    docs_repo = config.docs_repo
    docs_subpath = config.docs_subpath
    kb_repo = config.kb_root
    tasks_file = docs / "agent-work" / "TASKS.md"
    row = find_task_row(tasks_file, task_id) if tasks_file.is_file() else None
    decisions = _read(docs / "agent-work" / "DECISIONS.md")

    report.checks.append(check_task_row(row, task_id, docs, docs_label=config.docs_root))
    if row is None:
        reason = "task is not in the ledger"
        for check_id in (
            "PLAN_BOUND", "SPEC_BOUND", "CLEAN_TREES", "TARGET_SHAS", "ENVIRONMENT",
            "DIFF_READABLE", "CLASSIFICATION", "PLAN_SCOPE", "PLAN_SIZE", "KB_VALID", "KB_PINS", "REVIEW_PRESENT", "SEMANTIC_REVIEW", "GATES_AT_COMMIT", "PG_EVIDENCE",
        ):
            report.checks.append(CheckResult(check_id, "SKIP", reason))
        return report

    # The main plan and every remediation plan form one scope: an approved remediation may add files.
    header = merge_plan_headers([read_plan_header(_read(plan)) for plan in _plan_files(docs, task_id)])
    repo_names = config_repos_for(row.repo, config)
    if docs_repo and docs_repo not in repo_names:
        repo_names.append(docs_repo)
    if (header.kb_impact == "UPDATE_REQUIRED" or header.kb_files) and kb_repo and kb_repo not in repo_names:
        repo_names.append(kb_repo)
    code_repos = [name for name in repo_names if name != docs_repo] if config.topology != "monorepo" else list(repo_names)

    report.checks.append(check_plan_bound(task_id, docs, decisions))
    report.checks.append(check_spec_bound(row, docs, decisions))
    clean = check_clean_trees(workspace, repo_names, docs_repo=docs_repo, docs_subpath=docs_subpath)
    report.checks.append(clean)
    report.checks.append(check_target_shas(workspace, row, repo_names, docs_repo=docs_repo, config=config))
    report.checks.append(check_environment(workspace, code_repos, runner, which, config=config))
    diff = read_task_diff(workspace, header, repo_names, docs_repo=docs_repo, docs_subpath=docs_subpath)
    report.checks.append(check_diff_readable(diff))
    report.checks.append(check_classification(diff))
    report.checks.append(check_plan_scope(diff, accept_undeclared or [], docs_repo=docs_repo, docs_subpath=docs_subpath))
    report.checks.append(check_plan_size(docs, task_id, diff))
    report.checks.append(check_kb_valid(workspace, repo_names, runner, kb_repo=kb_repo))
    report.checks.append(check_kb_pins(workspace, repo_names, diff, kb_repo=kb_repo, docs_repo=docs_repo))
    review = load_latest_review(docs, task_id)
    report.checks.append(check_review_present(workspace, review, diff, task_id, docs_repo=docs_repo, docs_subpath=docs_subpath))
    report.checks.append(check_semantic_review(review, diff))
    clean_ok = clean.status == "PASS"
    report.checks.append(check_gates(workspace, code_repos, diff.changes, run_gates, clean_ok, runner, config=config))
    report.checks.append(check_pg_evidence(workspace, repo_names, diff, run_gates, clean_ok, runner, which, environ, pg_runner))
    return report


def format_report(report: PreflightReport) -> str:
    lines = [f"Preflight for {report.task_id}"]
    for check in report.checks:
        lines.append(f"  [{check.status}] {check.check_id}: {check.message}")
    failed = sum(1 for c in report.checks if c.status == "FAIL")
    warned = sum(1 for c in report.checks if c.status == "WARN")
    verdict = "PASS" if report.ok else "FAIL"
    lines.append(f"PREFLIGHT: {verdict} ({failed} failed, {warned} warning(s))")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--workspace", type=Path, default=Path("."), help="Workspace root (contains .agent/team.yaml)")
    parser.add_argument("--task-id", required=True, help="Task ID, e.g. TASK-E00-013")
    parser.add_argument(
        "--run-gates", action="store_true",
        help="Run each repository's quality gates one at a time at HEAD, and the full suite on PostgreSQL when the diff needs it",
    )
    parser.add_argument(
        "--accept-undeclared", action="append", default=[], metavar="REPO:PATH",
        help="Agree that a changed file outside the plan's declared files is acceptable (repeatable)",
    )
    parser.add_argument("--json-out", type=Path, default=None, help="Write the report as JSON to this path")
    args = parser.parse_args()

    workspace = args.workspace.resolve()
    cfg = load_project_config(workspace)
    if cfg.source == "missing" or not cfg.docs_path(workspace).is_dir():
        print(
            f"error: no .agent/team.yaml or docs ledger found under {workspace}. "
            "Scan the workspace, ask the user for project/team config, and write .agent/team.yaml.",
            file=sys.stderr,
        )
        return 2

    report = run_preflight(workspace, args.task_id, run_gates=args.run_gates, accept_undeclared=args.accept_undeclared)
    print(format_report(report))
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())
