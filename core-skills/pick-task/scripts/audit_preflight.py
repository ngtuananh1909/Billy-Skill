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
import shutil
import subprocess
import sys
from typing import Callable, Mapping

sys.path.insert(0, str(Path(__file__).resolve().parent))

from classify_change import CLASS_ORDER, ClassificationResult, classify, collect_changes  # noqa: E402
from pg_test_run import PgRunResult, PostgresUnavailable, redact_url, run_pg_tests, throwaway_postgres  # noqa: E402
from workspace_state import (  # noqa: E402
    Change,
    PlanHeader,
    REPO_BACKEND,
    REPO_DOCS,
    REPO_FRONTEND,
    REPO_GATEWAY,
    REPO_KB,
    REPO_SKILL,
    dirty_paths,
    find_digest_binding,
    find_task_row,
    head_sha,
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

# Test modules that cover each skill. The shared core modules always run. The full suite runs
# afterwards, but it contains tests that read live data outside the repository, so its failures warn.
SKILL_CORE_MODULES = ["test_skills_frontmatter", "test_shared_scripts"]
SKILL_MODULES = {
    "audit-task": [
        "test_audit_task_v2", "test_audit_preflight", "test_classify_change",
        "test_pg_test_run", "test_workspace_state", "test_v4",
    ],
    "pick-task": [
        "test_pick_task_review", "test_status_and_branch_flow", "test_audit_preflight",
        "test_classify_change", "test_workspace_state",
    ],
    "audit-epic": ["test_audit_epic"],
    "safe-git-pr": ["test_status_and_branch_flow"],
}
_SKILL_PATH_RE = re.compile(r"^(?:core-skills|skills)/([^/]+)/")
_TEST_FILE_RE = re.compile(r"^tests/(test_[A-Za-z0-9_]+)\.py$")

Runner = Callable[[list[str], Path, int], tuple[int, str, str]]
Which = Callable[[str], "str | None"]

_EVIDENCE_LABELS = {
    "backend": REPO_BACKEND,
    "frontend": REPO_FRONTEND,
    "gateway": REPO_GATEWAY,
    "docs": REPO_DOCS,
    "kb": REPO_KB,
    "skill": REPO_SKILL,
    "skills": REPO_SKILL,
}
_EVIDENCE_RE = re.compile(r"\b(backend|frontend|gateway|docs|kb|skills?)=([0-9a-f]{7,40})\b", re.IGNORECASE)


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
        done = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)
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


def check_task_row(row, task_id: str, docs: Path) -> CheckResult:
    if not (docs / "agent-work" / "TASKS.md").is_file():
        return CheckResult("TASK_ROW", "FAIL", "agent-work/TASKS.md not found in smart5-docs")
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
        elif state == "LEGACY_UNBOUND":
            warnings.append(f"{spec_id} was approved before digest binding ({dec_id}); no digest to compare")
        else:
            failures.append(f"{spec_id} has no Gate A approval entry in DECISIONS.md")
    if failures:
        return CheckResult("SPEC_BOUND", "FAIL", "; ".join(failures), details=passes + warnings)
    if warnings:
        return CheckResult("SPEC_BOUND", "WARN", "; ".join(warnings), details=passes)
    return CheckResult("SPEC_BOUND", "PASS", "SPEC digest bound: " + ", ".join(passes), details=passes)


def check_clean_trees(workspace: Path, repo_names: list[str]) -> CheckResult:
    problems = []
    for name in repo_names:
        repo = workspace / name
        if not (repo / ".git").exists():
            problems.append(f"{name}: repository not found at {repo}")
            continue
        dirty = dirty_paths(repo, ignore=CLAIM_FILES if name == REPO_DOCS else ())
        if dirty:
            shown = ", ".join(dirty[:5]) + (f" (+{len(dirty) - 5} more)" if len(dirty) > 5 else "")
            problems.append(f"{name}: uncommitted changes in {shown}")
    if problems:
        return CheckResult("CLEAN_TREES", "FAIL", "; ".join(problems))
    return CheckResult("CLEAN_TREES", "PASS", "clean: " + ", ".join(repo_names))


def check_target_shas(workspace: Path, row, repo_names: list[str]) -> CheckResult:
    recorded = {}
    for label, sha in _EVIDENCE_RE.findall(row.test_evidence):
        recorded.setdefault(_EVIDENCE_LABELS[label.lower()], sha.lower())
    problems, matched = [], []
    for name in repo_names:
        repo = workspace / name
        head = head_sha(repo)
        sha = recorded.get(name)
        if name == REPO_DOCS:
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


def check_environment(workspace: Path, repo_names: list[str], runner: Runner, which: Which) -> CheckResult:
    missing: list[str] = []
    notes: list[str] = []
    if sys.version_info < MIN_PYTHON:
        missing.append(f"python>={MIN_PYTHON[0]}.{MIN_PYTHON[1]} (running {sys.version_info.major}.{sys.version_info.minor})")
    if not which("git"):
        missing.append("git")

    if REPO_BACKEND in repo_names:
        if not which("uv"):
            missing.append("uv")
        else:
            code, _out, err = runner(
                ["uv", "run", "--no-sync", "python", "-c", "import fastapi, sqlalchemy"],
                workspace / REPO_BACKEND,
                180,
            )
            if code != 0:
                missing.append(f"backend environment cannot import fastapi and sqlalchemy ({_last_line(err) or 'exit ' + str(code)})")
    if REPO_FRONTEND in repo_names:
        for tool in ("node", "npm"):
            if not which(tool):
                missing.append(tool)
        if not (workspace / REPO_FRONTEND / "node_modules").is_dir():
            missing.append("smart5-frontend/node_modules (run npm ci)")
    if REPO_GATEWAY in repo_names:
        if not which("docker"):
            missing.append("docker")
        else:
            code, _out, err = runner(["docker", "compose", "version"], workspace / REPO_GATEWAY, 60)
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


def read_task_diff(workspace: Path, task_id: str, docs: Path, repo_names: list[str]) -> TaskDiff:
    header = read_plan_header(_read(docs / "agent-work" / "plans" / f"{task_id}.md"))
    changes, lines, warnings = collect_changes(workspace, repo_names)
    # Task bookkeeping (plans, audits, reviews, ledgers) is not part of the change being classified.
    changes = [c for c in changes if not (c.repo == REPO_DOCS and c.path.startswith("agent-work/"))]
    lines = {key: value for key, value in lines.items() if not (key[0] == REPO_DOCS and key[1].startswith("agent-work/"))}
    result = classify(changes, lines) if changes and not warnings else None
    return TaskDiff(header=header, changes=changes, result=result, warnings=warnings)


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


def _skill_test_modules(changes: list[Change]) -> list[str]:
    modules = list(SKILL_CORE_MODULES)
    for change in changes:
        if change.repo != REPO_SKILL:
            continue
        skill = _SKILL_PATH_RE.match(change.path)
        if skill:
            modules.extend(SKILL_MODULES.get(skill.group(1), []))
        test_file = _TEST_FILE_RE.match(change.path)
        if test_file:
            modules.append(test_file.group(1))
    return sorted({f"tests.{name}" for name in modules})


def _gates_for(repo: str, changes: list[Change]) -> tuple[list[tuple[str, list[str]]], list[tuple[str, list[str]]]]:
    """(blocking gates, warn-only gates) for one repository."""
    if repo == REPO_BACKEND:
        return BACKEND_GATES, []
    if repo == REPO_FRONTEND:
        return FRONTEND_GATES, []
    if repo == REPO_GATEWAY:
        return GATEWAY_GATES, []
    if repo == REPO_SKILL:
        targeted = ("targeted tests", ["python3", "-m", "unittest", *_skill_test_modules(changes)])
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
) -> CheckResult:
    """Run each repository's quality gates, one command at a time, at the committed state."""
    if not run_gates:
        return CheckResult("GATES_AT_COMMIT", "SKIP", "gates not run; pass --run-gates to run them at HEAD")
    if not clean_ok:
        return CheckResult("GATES_AT_COMMIT", "SKIP", "working tree is not clean; gates only count at a committed state")
    failures, warnings, passed = [], [], []
    for repo in repo_names:
        blocking, advisory = _gates_for(repo, changes)
        for label, cmd in blocking:
            code, out, err = runner(cmd, workspace / repo, GATE_TIMEOUT_S)
            if code != 0:
                failures.append(f"{repo}: {label} failed (exit {code}): {_last_line(err) or _last_line(out)}")
            else:
                passed.append(f"{repo}: {label}")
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
    if REPO_BACKEND not in repo_names or diff.result is None or not diff.result.requires_pg_evidence:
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
        result = pg_runner(workspace / REPO_BACKEND)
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
) -> PreflightReport:
    runner = runner or default_runner
    which = which or shutil.which
    environ = os.environ if environ is None else environ
    pg_runner = pg_runner or _default_pg_runner(environ)
    docs = workspace / REPO_DOCS
    tasks_file = docs / "agent-work" / "TASKS.md"
    row = find_task_row(tasks_file, task_id) if tasks_file.is_file() else None
    decisions = _read(docs / "agent-work" / "DECISIONS.md")

    report = PreflightReport(task_id)
    report.checks.append(check_task_row(row, task_id, docs))
    if row is None:
        reason = "task is not in the ledger"
        for check_id in (
            "PLAN_BOUND", "SPEC_BOUND", "CLEAN_TREES", "TARGET_SHAS", "ENVIRONMENT",
            "CLASSIFICATION", "GATES_AT_COMMIT", "PG_EVIDENCE",
        ):
            report.checks.append(CheckResult(check_id, "SKIP", reason))
        return report

    repo_names = repos_for(row.repo)
    if REPO_DOCS not in repo_names:
        repo_names.append(REPO_DOCS)
    code_repos = [name for name in repo_names if name != REPO_DOCS]

    report.checks.append(check_plan_bound(task_id, docs, decisions))
    report.checks.append(check_spec_bound(row, docs, decisions))
    clean = check_clean_trees(workspace, repo_names)
    report.checks.append(clean)
    report.checks.append(check_target_shas(workspace, row, repo_names))
    report.checks.append(check_environment(workspace, code_repos, runner, which))
    diff = read_task_diff(workspace, task_id, docs, repo_names)
    report.checks.append(check_classification(diff))
    clean_ok = clean.status == "PASS"
    report.checks.append(check_gates(workspace, code_repos, diff.changes, run_gates, clean_ok, runner))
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
    parser.add_argument("--workspace", type=Path, default=Path("."), help="Workspace root (contains smart5-docs)")
    parser.add_argument("--task-id", required=True, help="Task ID, e.g. TASK-E00-013")
    parser.add_argument(
        "--run-gates", action="store_true",
        help="Run each repository's quality gates one at a time at HEAD, and the full suite on PostgreSQL when the diff needs it",
    )
    parser.add_argument("--json-out", type=Path, default=None, help="Write the report as JSON to this path")
    args = parser.parse_args()

    workspace = args.workspace.resolve()
    if not (workspace / REPO_DOCS).is_dir():
        print(f"error: {REPO_DOCS} not found under {workspace}", file=sys.stderr)
        return 2

    report = run_preflight(workspace, args.task_id, run_gates=args.run_gates)
    print(format_report(report))
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())
