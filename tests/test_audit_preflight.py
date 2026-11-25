"""Tests for audit_preflight.py (TASK-E00-013, Task 2).

Each failing fixture reproduces a real Gate C attempt that was wasted on a precondition
a script can check: missing or unbound plan (E00-009/1, E02-007/1), SPEC changed after
approval (E02-001/1, E02-010/1), missing runtime tools (E02-003/1, E02-004/1), a ledger SHA
that is not HEAD (E00-008/4), a dirty tree and a wrong task status.
"""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "core-skills" / "audit-task" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import audit_preflight as pf  # noqa: E402

TASK = "TASK-E00-001"
AWAITING = "🧪 IMPLEMENTED_AWAITING_AUDIT"
HEADER = (
    "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | "
    "Branch | Audit Status | Test evidence | Updated |\n"
)
OK_RUNNER = lambda cmd, cwd, timeout: (0, "", "")  # noqa: E731
ALL_TOOLS = lambda name: f"/usr/bin/{name}"  # noqa: E731


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {result.stderr}")
    return result.stdout.strip()


def make_repo(path: Path, files: dict[str, str] | None = None) -> str:
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-b", "main")
    git(path, "config", "user.name", "Tester")
    git(path, "config", "user.email", "tester@test.local")
    for name, content in (files or {"README.md": "init\n"}).items():
        target = path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    git(path, "add", "-A")
    git(path, "commit", "-m", "init")
    return git(path, "rev-parse", "HEAD")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class PreflightFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ws = Path(self.tmp.name)

    def build(
        self,
        *,
        repo_cell="Tooling (Smart5-Skill)",
        spec_cell="—",
        status=AWAITING,
        plan_text="# plan\n",
        bind_plan=True,
        plan_digest_override=None,
        spec_text=None,
        spec_dec="",
        evidence_overrides=None,
        decisions_extra="",
        extra_plans=None,
        branch_work=None,
    ) -> dict:
        """Create a workspace with a docs repo and one code repo per name in the Repo cell."""
        code_repos = [r for r in pf.repos_for(repo_cell) if r != pf.REPO_DOCS]
        shas = {name: make_repo(self.ws / name) for name in code_repos}
        for name, files_to_add in (branch_work or {}).items():
            repo = self.ws / name
            git(repo, "switch", "-c", "task")
            for rel, content in files_to_add.items():
                target = repo / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
            git(repo, "add", "-A")
            git(repo, "commit", "-m", "task work")
            shas[name] = git(repo, "rev-parse", "HEAD")

        docs = self.ws / "smart5-docs"
        files: dict[str, str] = {}
        decisions = ""
        if plan_text is not None:
            files[f"agent-work/plans/{TASK}.md"] = plan_text
            digest = plan_digest_override or sha256_text(plan_text)
            if bind_plan:
                decisions += f"### DEC-AW-001 — Approval of Implementation Plan {TASK} (Gate B)\n- `plan_content_sha256: {digest}`\n\n"
        for name, text in (extra_plans or {}).items():
            files[f"agent-work/plans/{name}.md"] = text
        if spec_text is not None:
            files["specs/SPEC-E02.md"] = spec_text
            if spec_dec:
                decisions += spec_dec.replace("{digest}", sha256_text(spec_text))
        decisions += decisions_extra
        files["agent-work/DECISIONS.md"] = decisions or "# DECISIONS\n"

        short = {"smart5-backend": "backend", "smart5-frontend": "frontend", "smart5-gateway": "gateway", "smart5-kb": "kb", "Smart5-Skill": "skill"}
        evidence = ", ".join(f"{short[name]}={sha[:7]}" for name, sha in shas.items())
        for name, value in (evidence_overrides or {}).items():
            evidence = evidence.replace(f"{short[name]}={shas[name][:7]}", f"{short[name]}={value}")
        files["agent-work/TASKS.md"] = (
            HEADER
            + "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
            + f"| {TASK} | {repo_cell} | Desc | None | {spec_cell} | B | {status} | Billy | billy | — | br | — | {evidence or '—'} | 2026-11-25 |\n"
        )
        make_repo(docs, files)
        return {"shas": shas, "docs": docs}

    def run_preflight(self, **kwargs):
        kwargs.setdefault("runner", OK_RUNNER)
        kwargs.setdefault("which", ALL_TOOLS)
        return pf.run_preflight(self.ws, TASK, **kwargs)

    def status_of(self, report, check_id: str) -> str:
        return next(c.status for c in report.checks if c.check_id == check_id)

    def message_of(self, report, check_id: str) -> str:
        return next(c.message for c in report.checks if c.check_id == check_id)


class TestValidFixture(PreflightFixture):
    def test_valid_task_passes_every_check_and_exits_zero(self):
        self.build()
        report = self.run_preflight()
        self.assertTrue(report.ok, [(c.check_id, c.status, c.message) for c in report.checks])
        self.assertEqual(report.exit_code, 0)
        self.assertEqual(
            [c.check_id for c in report.checks],
            ["TASK_ROW", "PLAN_BOUND", "SPEC_BOUND", "CLEAN_TREES", "TARGET_SHAS", "ENVIRONMENT", "CLASSIFICATION"],
        )
        self.assertEqual(self.status_of(report, "PLAN_BOUND"), "PASS")
        self.assertIn("DEC-AW-001", self.message_of(report, "PLAN_BOUND"))
        self.assertEqual(self.status_of(report, "SPEC_BOUND"), "SKIP")


class TestTaskRow(PreflightFixture):
    def test_wrong_status_fails(self):
        self.build(status="📥 BACKLOG")
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "TASK_ROW"), "FAIL")
        self.assertIn("IMPLEMENTED_AWAITING_AUDIT", self.message_of(report, "TASK_ROW"))
        self.assertEqual(report.exit_code, 1)

    def test_unknown_task_fails_and_dependent_checks_are_skipped(self):
        self.build()
        report = pf.run_preflight(self.ws, "TASK-E99-999", runner=OK_RUNNER, which=ALL_TOOLS)
        self.assertEqual(self.status_of(report, "TASK_ROW"), "FAIL")
        self.assertEqual(self.status_of(report, "PLAN_BOUND"), "SKIP")
        self.assertEqual(self.status_of(report, "TARGET_SHAS"), "SKIP")


class TestPlanBinding(PreflightFixture):
    def test_missing_plan_fails_like_e00_009_attempt_1(self):
        self.build(plan_text=None)
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "PLAN_BOUND"), "FAIL")
        self.assertIn("missing", self.message_of(report, "PLAN_BOUND").lower())

    def test_unbound_plan_digest_fails_like_e02_007_attempt_1(self):
        self.build(plan_digest_override="a" * 64)
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "PLAN_BOUND"), "FAIL")
        self.assertIn("not bound", self.message_of(report, "PLAN_BOUND"))

    def test_no_binding_entry_at_all_fails(self):
        self.build(bind_plan=False)
        self.assertEqual(self.status_of(self.run_preflight(), "PLAN_BOUND"), "FAIL")

    def test_plan_edited_after_approval_fails(self):
        info = self.build()
        plan = info["docs"] / f"agent-work/plans/{TASK}.md"
        plan.write_text("# plan\nedited after approval\n", encoding="utf-8")
        git(info["docs"], "add", "-A")
        git(info["docs"], "commit", "-m", "edit plan")
        self.assertEqual(self.status_of(self.run_preflight(), "PLAN_BOUND"), "FAIL")

    def test_every_remediation_plan_must_be_bound_too(self):
        self.build(extra_plans={f"{TASK}-remediation-001": "# remediation\n"})
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "PLAN_BOUND"), "FAIL")
        self.assertIn(f"{TASK}-remediation-001", self.message_of(report, "PLAN_BOUND"))

    def test_bound_remediation_plan_passes(self):
        text = "# remediation\n"
        extra = f"### DEC-AW-002 — Approval of Remediation Plan {TASK}-remediation-001 (Gate B)\n- `plan_content_sha256: {sha256_text(text)}`\n"
        self.build(extra_plans={f"{TASK}-remediation-001": text}, decisions_extra=extra)
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "PLAN_BOUND"), "PASS", self.message_of(report, "PLAN_BOUND"))


class TestSpecBinding(PreflightFixture):
    APPROVAL = "### DEC-AW-008 — Approval of SPEC-E02 (Gate A)\n- `spec_content_sha256: {digest}`\n\n"

    def test_bound_spec_passes(self):
        self.build(repo_cell="Backend", spec_cell="SPEC-E02", spec_text="# spec v1\n", spec_dec=self.APPROVAL)
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "SPEC_BOUND"), "PASS", self.message_of(report, "SPEC_BOUND"))

    def test_spec_changed_after_approval_fails_like_e02_010_attempt_1(self):
        info = self.build(repo_cell="Backend", spec_cell="SPEC-E02", spec_text="# spec v1\n", spec_dec=self.APPROVAL)
        spec = info["docs"] / "specs" / "SPEC-E02.md"
        spec.write_text("# spec v2 amended without Gate A\n", encoding="utf-8")
        git(info["docs"], "add", "-A")
        git(info["docs"], "commit", "-m", "amend spec")
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "SPEC_BOUND"), "FAIL")
        self.assertIn("changed after approval", self.message_of(report, "SPEC_BOUND"))

    def test_spec_approved_before_digest_binding_is_a_warning_not_a_failure(self):
        legacy = "### DEC-AW-003 — SPEC-E02 approved (Gate A)\n- **Decision**: APPROVED as written.\n\n"
        self.build(repo_cell="Backend", spec_cell="SPEC-E02", spec_text="# spec\n", spec_dec=legacy)
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "SPEC_BOUND"), "WARN")
        self.assertEqual(report.exit_code, 0)

    def test_spec_without_an_approval_entry_fails(self):
        self.build(repo_cell="Backend", spec_cell="SPEC-E02", spec_text="# spec\n", spec_dec="")
        self.assertEqual(self.status_of(self.run_preflight(), "SPEC_BOUND"), "FAIL")

    def test_named_spec_file_missing_fails(self):
        self.build(repo_cell="Backend", spec_cell="SPEC-E02", spec_text=None)
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "SPEC_BOUND"), "FAIL")
        self.assertIn("missing", self.message_of(report, "SPEC_BOUND").lower())


class TestCleanTrees(PreflightFixture):
    def test_untracked_file_in_a_target_repository_fails(self):
        self.build()
        (self.ws / "Smart5-Skill" / "scratch.txt").write_text("x", encoding="utf-8")
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "CLEAN_TREES"), "FAIL")
        self.assertIn("scratch.txt", self.message_of(report, "CLEAN_TREES"))

    def test_atomic_claim_files_are_ignored(self):
        info = self.build()
        claims = info["docs"] / "agent-work" / "claims"
        claims.mkdir(parents=True)
        (claims / f"{TASK}.json").write_text("{}", encoding="utf-8")
        self.assertEqual(self.status_of(self.run_preflight(), "CLEAN_TREES"), "PASS")

    def test_missing_repository_directory_fails(self):
        self.build(repo_cell="Backend")
        import shutil

        shutil.rmtree(self.ws / "smart5-backend")
        self.assertEqual(self.status_of(self.run_preflight(), "CLEAN_TREES"), "FAIL")


class TestTargetShas(PreflightFixture):
    def test_ledger_sha_that_is_not_head_fails_like_e00_008_attempt_4(self):
        self.build(evidence_overrides={"Smart5-Skill": "deadbee"})
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "TARGET_SHAS"), "FAIL")
        self.assertIn("deadbee", self.message_of(report, "TARGET_SHAS"))

    def test_new_commit_after_the_checkpoint_fails(self):
        self.build()
        repo = self.ws / "Smart5-Skill"
        (repo / "late.txt").write_text("late\n", encoding="utf-8")
        git(repo, "add", "-A")
        git(repo, "commit", "-m", "late commit")
        self.assertEqual(self.status_of(self.run_preflight(), "TARGET_SHAS"), "FAIL")

    def test_missing_sha_for_a_code_repository_fails(self):
        info = self.build()
        tasks = info["docs"] / "agent-work/TASKS.md"
        tasks.write_text(tasks.read_text(encoding="utf-8").replace(f"skill={info['shas']['Smart5-Skill'][:7]}", "—"), encoding="utf-8")
        git(info["docs"], "add", "-A")
        git(info["docs"], "commit", "-m", "drop sha")
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "TARGET_SHAS"), "FAIL")
        self.assertIn("Smart5-Skill", self.message_of(report, "TARGET_SHAS"))

    def test_docs_only_task_needs_no_sha(self):
        self.build(repo_cell="Primary repo")
        self.assertEqual(self.status_of(self.run_preflight(), "TARGET_SHAS"), "PASS")


class TestEnvironment(PreflightFixture):
    def test_missing_uv_for_a_backend_task_fails(self):
        self.build(repo_cell="Backend")
        which = lambda name: None if name == "uv" else f"/usr/bin/{name}"  # noqa: E731
        report = self.run_preflight(which=which)
        self.assertEqual(self.status_of(report, "ENVIRONMENT"), "FAIL")
        self.assertIn("uv", self.message_of(report, "ENVIRONMENT"))

    def test_backend_import_failure_fails_like_e02_003_attempt_1(self):
        self.build(repo_cell="Backend")

        def runner(cmd, cwd, timeout):
            return (1, "", "ModuleNotFoundError: No module named 'fastapi'")

        report = self.run_preflight(runner=runner)
        self.assertEqual(self.status_of(report, "ENVIRONMENT"), "FAIL")
        self.assertIn("fastapi", self.message_of(report, "ENVIRONMENT"))

    def test_frontend_task_needs_node_npm_and_node_modules(self):
        self.build(repo_cell="Frontend")
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "ENVIRONMENT"), "FAIL")
        self.assertIn("node_modules", self.message_of(report, "ENVIRONMENT"))
        (self.ws / "smart5-frontend" / "node_modules").mkdir()
        self.assertEqual(self.status_of(self.run_preflight(), "ENVIRONMENT"), "PASS")

    def test_gateway_task_needs_docker_compose(self):
        self.build(repo_cell="Gateway")
        which = lambda name: None if name == "docker" else f"/usr/bin/{name}"  # noqa: E731
        self.assertEqual(self.status_of(self.run_preflight(which=which), "ENVIRONMENT"), "FAIL")

    def test_tooling_task_needs_only_python_and_git(self):
        self.build()
        which = lambda name: {"git": "/usr/bin/git"}.get(name)  # noqa: E731
        self.assertEqual(self.status_of(self.run_preflight(which=which), "ENVIRONMENT"), "PASS")

    def test_missing_git_always_fails(self):
        self.build()
        which = lambda name: None  # noqa: E731
        self.assertEqual(self.status_of(self.run_preflight(which=which), "ENVIRONMENT"), "FAIL")


class TestClassification(PreflightFixture):
    """Task 3: the computed class may not be above the plan header's class without a warning."""

    @staticmethod
    def header(classification: str) -> str:
        return f"---\ntask_id: {TASK}\nclassification: {classification}\n---\n# plan\n"

    MIGRATION = {"smart5-backend": {"alembic/versions/0010_x.py": "x = 1\n"}}
    SCHEMA = {"smart5-backend": {"app/modules/cycles/schemas.py": "x = 1\n"}}

    def test_computed_class_above_the_declared_class_warns_with_the_signals(self):
        self.build(repo_cell="Backend", plan_text=self.header("LIGHT"), branch_work=self.MIGRATION)
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "CLASSIFICATION"), "WARN")
        message = self.message_of(report, "CLASSIFICATION")
        self.assertIn("CRITICAL", message)
        self.assertIn("LIGHT", message)
        self.assertIn("CRIT-MIGRATION", message)
        self.assertIn("PostgreSQL", message)
        self.assertEqual(report.exit_code, 0, [(c.check_id, c.status, c.message) for c in report.checks])

    def test_declared_class_equal_to_computed_passes(self):
        self.build(repo_cell="Backend", plan_text=self.header("CRITICAL"), branch_work=self.MIGRATION)
        self.assertEqual(self.status_of(self.run_preflight(), "CLASSIFICATION"), "PASS")

    def test_declared_class_above_computed_passes(self):
        self.build(repo_cell="Backend", plan_text=self.header("CRITICAL"), branch_work=self.SCHEMA)
        self.assertEqual(self.status_of(self.run_preflight(), "CLASSIFICATION"), "PASS")

    def test_plan_without_a_header_warns_and_reports_the_computed_class(self):
        self.build(repo_cell="Backend", plan_text="# legacy plan\n", branch_work=self.SCHEMA)
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "CLASSIFICATION"), "WARN")
        self.assertIn("no classification", self.message_of(report, "CLASSIFICATION"))
        self.assertIn("MEDIUM", self.message_of(report, "CLASSIFICATION"))

    def test_task_bookkeeping_in_docs_does_not_raise_the_class(self):
        info = self.build(repo_cell="Primary repo", plan_text=self.header("LIGHT"))
        docs = info["docs"]
        git(docs, "switch", "-c", "task")
        for name, content in {"agent-work/audits/TASK-E00-001/attempt-001/report.md": "r\n", "agent-work/DECISIONS.md": "d\n", "README.md": "readme\n"}.items():
            target = docs / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        git(docs, "add", "-A")
        git(docs, "commit", "-m", "docs work")
        self.assertEqual(self.status_of(self.run_preflight(), "CLASSIFICATION"), "PASS")

    def test_unreadable_base_is_reported_as_a_warning(self):
        self.build(repo_cell="Backend", plan_text=self.header("LIGHT"))
        git(self.ws / "smart5-backend", "branch", "-m", "main", "trunk")
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "CLASSIFICATION"), "WARN")
        self.assertIn("merge base", self.message_of(report, "CLASSIFICATION"))


class TestCommandLine(PreflightFixture):
    def run_cli(self, *extra):
        return subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "audit_preflight.py"), "--workspace", str(self.ws), "--task-id", TASK, *extra],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_cli_exit_codes_and_json_output(self):
        self.build(repo_cell="Primary repo", status="📥 BACKLOG")
        out = self.ws / "report.json"
        result = self.run_cli("--json-out", str(out))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("[FAIL]", result.stdout)
        self.assertIn("PREFLIGHT: FAIL", result.stdout)
        data = json.loads(out.read_text(encoding="utf-8"))
        self.assertFalse(data["ok"])
        self.assertEqual(data["task_id"], TASK)
        self.assertIn("TASK_ROW", [c["check_id"] for c in data["checks"]])

    def test_cli_exits_two_without_a_docs_repository(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "audit_preflight.py"), "--workspace", self.tmp.name, "--task-id", TASK],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("smart5-docs", result.stderr)

    def test_cli_passes_for_a_docs_only_valid_task(self):
        self.build(repo_cell="Primary repo")
        result = self.run_cli()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("PREFLIGHT: PASS", result.stdout)


class TestRunnerGuard(PreflightFixture):
    """audit_runner must not create an attempt directory when preflight fails (AC-02)."""

    def run_runner(self, *extra):
        audits = self.ws / "smart5-docs" / "agent-work" / "audits"
        return audits, subprocess.run(
            [
                sys.executable,
                str(SCRIPTS_DIR / "audit_runner.py"),
                "--task-id",
                TASK,
                "--audits-dir",
                str(audits),
                "--workspace",
                str(self.ws),
                *extra,
            ],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_failed_preflight_writes_no_attempt_directory(self):
        self.build(plan_text=None, repo_cell="Primary repo")
        audits, result = self.run_runner()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("PREFLIGHT_FAILED", result.stderr)
        self.assertFalse((audits / TASK).exists(), "no attempt directory may exist after a failed preflight")

    def test_passing_preflight_is_recorded_in_the_result(self):
        self.build(repo_cell="Primary repo")
        _audits, result = self.run_runner("--blocked", "n/a")
        self.assertIn('"preflight": "SKIPPED_BLOCKER_RECORD"', result.stdout)

    def test_runner_without_a_workspace_says_preflight_was_skipped(self):
        """Offline mode (pre-generated manifest, no --workspace) cannot see the ledger; it must say so."""
        audits = self.ws / "audits"
        manifest = self.ws / "m.json"
        manifest.write_text(json.dumps({"schema_version": 2, "task_id": TASK, "is_eligible": False, "repositories": {}}), encoding="utf-8")
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS_DIR / "audit_runner.py"),
                "--task-id",
                TASK,
                "--audits-dir",
                str(audits),
                "--manifest-file",
                str(manifest),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertIn("PREFLIGHT_SKIPPED", result.stderr)
        self.assertIn('"preflight": "SKIPPED_NO_WORKSPACE"', result.stdout)

    def test_explicit_blocked_reason_still_records_an_attempt(self):
        self.build(plan_text=None, repo_cell="Primary repo")
        audits, result = self.run_runner("--blocked", "sandbox has no PostgreSQL")
        self.assertNotIn("PREFLIGHT_FAILED", result.stderr)
        self.assertTrue((audits / TASK / "attempt-001").is_dir())


if __name__ == "__main__":
    unittest.main()
