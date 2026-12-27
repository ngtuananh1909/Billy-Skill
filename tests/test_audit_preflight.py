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
import pg_test_run  # noqa: E402
import workspace_state as workspace_state_module  # noqa: E402

TASK = "TASK-E00-001"
AWAITING = "🧪 IMPLEMENTED_AWAITING_AUDIT"
COMBINED = "c" * 64  # the combined content fingerprint a review sidecar records
COMBINED_VALUE = COMBINED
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


TEST_TEAM_YAML = (
    "project_name: Acme\n"
    "project_slug: acme\n"
    "topology: multi-repo\n"
    "docs_root: acme-docs\n"
    "kb_root: acme-kb\n"
    "repositories:\n"
    "  - name: acme-docs\n    path: acme-docs\n    role: docs\n"
    "  - name: acme-kb\n    path: acme-kb\n    role: kb\n"
    '  - name: acme-backend\n    path: acme-backend\n    role: backend\n    gates: ["uv run --frozen ruff check .", "uv run --frozen ruff format --check .", "uv run --frozen pytest -q"]\n'
    '  - name: acme-frontend\n    path: acme-frontend\n    role: frontend\n    gates: ["npm run lint", "npm run typecheck", "npm test", "npm run build"]\n'
    '  - name: acme-gateway\n    path: acme-gateway\n    role: gateway\n    gates: ["docker compose config --quiet"]\n'
    '  - name: acme-ai\n    path: acme-ai\n    role: ai\n    gates: ["uv run --frozen ruff check .", "uv run --frozen ruff format --check .", "uv run --frozen pytest -q"]\n'
    "  - name: Billy-Skill\n    path: Billy-Skill\n    role: tooling\n"
)


class PreflightFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ws = Path(self.tmp.name)

    def build(
        self,
        *,
        repo_cell="Tooling (Billy-Skill)",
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
        repo_files=None,
    ) -> dict:
        """Create a workspace with a docs repo and one code repo per name in the Repo cell."""
        (self.ws / ".agent").mkdir(parents=True, exist_ok=True)
        (self.ws / ".agent" / "team.yaml").write_text(TEST_TEAM_YAML, encoding="utf-8")
        cfg = workspace_state_module.load_project_config(self.ws)
        code_repos = [r for r in pf.repos_for(repo_cell, config=cfg) if r != "acme-docs"]
        shas = {name: make_repo(self.ws / name, (repo_files or {}).get(name)) for name in code_repos}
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

        docs = self.ws / "acme-docs"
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

        short = {"acme-backend": "backend", "acme-frontend": "frontend", "acme-gateway": "gateway", "acme-ai": "ai", "acme-kb": "kb", "Billy-Skill": "tooling"}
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

    def failed_ids(self, report) -> list[str]:
        """Check ids that failed, ignoring the review checks (these fixtures have no pre-commit review)."""
        return [c.check_id for c in report.checks if c.status == "FAIL" and c.check_id not in {"REVIEW_PRESENT", "SEMANTIC_REVIEW"}]


class TestValidFixture(PreflightFixture):
    def test_valid_task_passes_every_check_and_exits_zero(self):
        self.build()
        report = self.run_preflight()
        self.assertTrue(report.ok, [(c.check_id, c.status, c.message) for c in report.checks])
        self.assertEqual(report.exit_code, 0)
        self.assertEqual(
            [c.check_id for c in report.checks],
            [
                "TASK_ROW", "PLAN_BOUND", "SPEC_BOUND", "CLEAN_TREES", "TARGET_SHAS", "ENVIRONMENT",
                "DIFF_READABLE", "CLASSIFICATION", "PLAN_SCOPE", "PLAN_SIZE", "KB_VALID", "KB_PINS", "REVIEW_PRESENT", "SEMANTIC_REVIEW", "GATES_AT_COMMIT", "PG_EVIDENCE",
            ],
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
        (self.ws / "Billy-Skill" / "scratch.txt").write_text("x", encoding="utf-8")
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

        shutil.rmtree(self.ws / "acme-backend")
        self.assertEqual(self.status_of(self.run_preflight(), "CLEAN_TREES"), "FAIL")


class TestTargetShas(PreflightFixture):
    def test_ledger_sha_that_is_not_head_fails_like_e00_008_attempt_4(self):
        self.build(evidence_overrides={"Billy-Skill": "deadbee"})
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "TARGET_SHAS"), "FAIL")
        self.assertIn("deadbee", self.message_of(report, "TARGET_SHAS"))

    def test_new_commit_after_the_checkpoint_fails(self):
        self.build()
        repo = self.ws / "Billy-Skill"
        (repo / "late.txt").write_text("late\n", encoding="utf-8")
        git(repo, "add", "-A")
        git(repo, "commit", "-m", "late commit")
        self.assertEqual(self.status_of(self.run_preflight(), "TARGET_SHAS"), "FAIL")

    def test_missing_sha_for_a_code_repository_fails(self):
        info = self.build()
        tasks = info["docs"] / "agent-work/TASKS.md"
        tasks.write_text(tasks.read_text(encoding="utf-8").replace(f"tooling={info['shas']['Billy-Skill'][:7]}", "—"), encoding="utf-8")
        git(info["docs"], "add", "-A")
        git(info["docs"], "commit", "-m", "drop sha")
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "TARGET_SHAS"), "FAIL")
        self.assertIn("Billy-Skill", self.message_of(report, "TARGET_SHAS"))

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
        """Under generic team_yaml config, ENVIRONMENT checks configured gate tools (no hardcoded fastapi probe)."""
        self.build(repo_cell="Backend")
        which = lambda name: None if name == "uv" else f"/usr/bin/{name}"  # noqa: E731
        report = self.run_preflight(which=which)
        self.assertEqual(self.status_of(report, "ENVIRONMENT"), "FAIL")
        self.assertIn("uv", self.message_of(report, "ENVIRONMENT"))

    def test_frontend_task_needs_node_npm_and_node_modules(self):
        self.build(repo_cell="Frontend", repo_files={"acme-frontend": {"package.json": "{}\n"}})
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "ENVIRONMENT"), "FAIL")
        self.assertIn("node_modules", self.message_of(report, "ENVIRONMENT"))
        (self.ws / "acme-frontend" / "node_modules").mkdir()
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

    MIGRATION = {"acme-backend": {"alembic/versions/0010_x.py": "x = 1\n"}}
    SCHEMA = {"acme-backend": {"app/modules/cycles/schemas.py": "x = 1\n"}}

    def test_computed_class_above_the_declared_class_warns_with_the_signals(self):
        self.build(repo_cell="Backend", plan_text=self.header("LIGHT"), branch_work=self.MIGRATION)
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "CLASSIFICATION"), "WARN")
        message = self.message_of(report, "CLASSIFICATION")
        self.assertIn("CRITICAL", message)
        self.assertIn("LIGHT", message)
        self.assertIn("CRIT-MIGRATION", message)
        self.assertIn("PostgreSQL", message)
        self.assertNotIn("CLASSIFICATION", self.failed_ids(report))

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
        git(self.ws / "acme-backend", "branch", "-m", "main", "trunk")
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "CLASSIFICATION"), "WARN")
        self.assertIn("merge base", self.message_of(report, "CLASSIFICATION"))


class RecordingRunner:
    """Records every command; `fail` maps a command prefix tuple to (rc, stderr)."""

    def __init__(self, fail=None):
        self.calls = []
        self.fail = fail or {}

    def __call__(self, cmd, cwd, timeout):
        self.calls.append((list(cmd), Path(cwd).name, timeout))
        for needed, answer in self.fail.items():
            if all(part in cmd for part in needed):
                return answer[0], "", answer[1]
        return 0, "", ""

    def commands(self, repo=None):
        return [c for c, cwd, _t in self.calls if repo is None or cwd == repo]


class TestGatesAtCommit(PreflightFixture):
    SCHEMA = {"acme-backend": {"app/modules/cycles/schemas.py": "x = 1\n"}}

    def gates(self, **kwargs):
        runner = kwargs.pop("runner", None) or RecordingRunner()
        report = self.run_preflight(runner=runner, run_gates=True, **kwargs)
        return report, runner

    def test_gates_are_skipped_without_the_flag(self):
        self.build(repo_cell="Backend", branch_work=self.SCHEMA)
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "GATES_AT_COMMIT"), "SKIP")
        self.assertIn("--run-gates", self.message_of(report, "GATES_AT_COMMIT"))

    def test_backend_gates_run_one_at_a_time_in_order(self):
        self.build(repo_cell="Backend", branch_work=self.SCHEMA)
        report, runner = self.gates()
        self.assertEqual(self.status_of(report, "GATES_AT_COMMIT"), "PASS", self.message_of(report, "GATES_AT_COMMIT"))
        self.assertEqual(
            [c for c in runner.commands("acme-backend") if c[:2] != ["uv", "run"] or c[3] != "python"],
            [
                ["uv", "run", "--frozen", "ruff", "check", "."],
                ["uv", "run", "--frozen", "ruff", "format", "--check", "."],
                ["uv", "run", "--frozen", "pytest", "-q"],
            ],
        )

    def test_failing_gate_fails_the_check_and_names_gate_exit_code_and_last_line(self):
        self.build(repo_cell="Backend", branch_work=self.SCHEMA)
        runner = RecordingRunner(fail={("uv", "run", "--frozen", "ruff", "check"): (1, "line one\nE501 line too long")})
        report, _ = self.gates(runner=runner)
        self.assertEqual(self.status_of(report, "GATES_AT_COMMIT"), "FAIL")
        message = self.message_of(report, "GATES_AT_COMMIT")
        self.assertIn("ruff check", message)
        self.assertIn("exit 1", message)
        self.assertIn("E501 line too long", message)

    def test_every_failing_gate_is_reported_not_only_the_first(self):
        self.build(repo_cell="Backend", branch_work=self.SCHEMA)
        runner = RecordingRunner(
            fail={("uv", "run", "--frozen", "ruff", "check"): (1, "lint"), ("uv", "run", "--frozen", "pytest"): (1, "tests")}
        )
        message = self.message_of(self.gates(runner=runner)[0], "GATES_AT_COMMIT")
        self.assertIn("ruff check", message)
        self.assertIn("pytest", message)

    def test_frontend_and_gateway_gates(self):
        self.build(
            repo_cell="All",
            branch_work={"acme-frontend": {"src/x.ts": "x\n", ".gitignore": "node_modules/\n"}, "acme-gateway": {"README.md": "x\n"}},
        )
        (self.ws / "acme-frontend" / "node_modules").mkdir(exist_ok=True)
        report, runner = self.gates()
        self.assertEqual(
            runner.commands("acme-frontend"),
            [["npm", "run", "lint"], ["npm", "run", "typecheck"], ["npm", "test"], ["npm", "run", "build"]],
        )
        self.assertIn(["docker", "compose", "config", "--quiet"], runner.commands("acme-gateway"))

    def test_gates_are_skipped_when_the_tree_is_not_clean(self):
        self.build(repo_cell="Backend", branch_work=self.SCHEMA)
        (self.ws / "acme-backend" / "scratch.txt").write_text("x", encoding="utf-8")
        report, runner = self.gates()
        self.assertEqual(self.status_of(report, "GATES_AT_COMMIT"), "SKIP")
        self.assertIn("not clean", self.message_of(report, "GATES_AT_COMMIT"))
        self.assertEqual([c for c in runner.commands("acme-backend") if c[:3] == ["uv", "run", "--frozen"]], [])

    def test_docs_only_task_has_no_gates(self):
        self.build(repo_cell="Primary repo")
        self.assertEqual(self.status_of(self.gates()[0], "GATES_AT_COMMIT"), "SKIP")

    def test_gates_use_the_timeout_and_the_repository_directory(self):
        self.build(repo_cell="Backend", branch_work=self.SCHEMA)
        _report, runner = self.gates()
        gate_calls = [c for c in runner.calls if c[0][:3] == ["uv", "run", "--frozen"]]
        self.assertTrue(gate_calls)
        self.assertTrue(all(cwd == "acme-backend" and timeout == 1800 for _c, cwd, timeout in gate_calls))


class TestSkillGates(PreflightFixture):
    def skill_gates(self, files, runner=None):
        self.build(repo_cell="Tooling (Billy-Skill)", branch_work={"Billy-Skill": files})
        runner = runner or RecordingRunner()
        report = self.run_preflight(runner=runner, run_gates=True)
        return report, runner

    def test_changed_skill_maps_to_its_test_modules_then_the_full_suite_runs(self):
        report, runner = self.skill_gates({"core-skills/audit-task/scripts/x.py": "x = 1\n"})
        commands = runner.commands("Billy-Skill")
        targeted = commands[0]
        self.assertEqual(targeted[:3], ["python3", "-m", "unittest"])
        self.assertIn("tests.test_audit_task_v2", targeted)
        self.assertIn("tests.test_audit_preflight", targeted)
        self.assertIn("tests.test_shared_scripts", targeted)
        self.assertEqual(commands[1], ["python3", "-m", "unittest", "discover", "-s", "tests", "-t", "tests"])
        self.assertEqual(self.status_of(report, "GATES_AT_COMMIT"), "PASS")

    def test_changed_test_file_is_added_to_the_targeted_modules(self):
        _report, runner = self.skill_gates({"tests/test_new_thing.py": "x = 1\n"})
        self.assertIn("tests.test_new_thing", runner.commands("Billy-Skill")[0])

    def test_a_full_suite_failure_only_warns(self):
        full = ("python3", "-m", "unittest", "discover")
        report, _ = self.skill_gates({"core-skills/pick-task/scripts/x.py": "x\n"}, RecordingRunner(fail={full: (1, "FAILED (failures=5)")}))
        self.assertEqual(self.status_of(report, "GATES_AT_COMMIT"), "WARN")
        self.assertIn("full suite", self.message_of(report, "GATES_AT_COMMIT"))
        self.assertNotIn("GATES_AT_COMMIT", self.failed_ids(report))

    def test_a_targeted_module_failure_fails(self):
        failing = ("python3", "-m", "unittest", "tests.test_pick_task_review")
        report, _ = self.skill_gates({"core-skills/pick-task/scripts/y.py": "y\n"}, RecordingRunner(fail={failing: (1, "boom")}))
        self.assertEqual(self.status_of(report, "GATES_AT_COMMIT"), "FAIL")
        self.assertIn("targeted tests", self.message_of(report, "GATES_AT_COMMIT"))

    def test_skill_change_with_no_mapped_module_still_runs_the_shared_core_modules(self):
        _report, runner = self.skill_gates({"README.md": "x\n"})
        self.assertIn("tests.test_skills_frontmatter", runner.commands("Billy-Skill")[0])


class FakePg:
    def __init__(self, ok=True, skipped=0, error=None):
        self.calls = []
        self.ok, self.skipped, self.error = ok, skipped, error

    def __call__(self, backend):
        self.calls.append(Path(backend).name)
        if self.error:
            raise pg_test_run.PostgresUnavailable(self.error)
        summary = pg_test_run.PytestSummary(passed=667, skipped=self.skipped, raw_line=f"667 passed, {self.skipped} skipped in 20s")
        return pg_test_run.PgRunResult(
            ok=self.ok and not self.skipped,
            exit_code=0,
            summary=summary,
            command_redacted="uv run pytest",
            duration_s=1.0,
            reason=f"{self.skipped} test(s) skipped" if self.skipped else "",
        )


class TestPgEvidence(PreflightFixture):
    MIGRATION = {"acme-backend": {"alembic/versions/0010_x.py": "x = 1\n"}}
    SCHEMA = {"acme-backend": {"app/modules/cycles/schemas.py": "x = 1\n"}}
    URL = "postgresql+asyncpg://dbuser:pw12345678@127.0.0.1:5432/postgres"

    def test_skipped_when_the_diff_has_no_postgres_only_code(self):
        self.build(repo_cell="Backend", branch_work=self.SCHEMA)
        report = self.run_preflight(run_gates=True, pg_runner=FakePg(), environ={})
        self.assertEqual(self.status_of(report, "PG_EVIDENCE"), "SKIP")

    def test_skipped_when_the_backend_is_not_part_of_the_task(self):
        self.build(repo_cell="Frontend", branch_work={"acme-frontend": {"src/features/auth/x.ts": "x\n", ".gitignore": "node_modules/\n"}})
        (self.ws / "acme-frontend" / "node_modules").mkdir(exist_ok=True)
        self.assertEqual(self.status_of(self.run_preflight(environ={}), "PG_EVIDENCE"), "SKIP")

    def test_required_but_unavailable_fails_like_e02_007_attempt_3(self):
        self.build(repo_cell="Backend", branch_work=self.MIGRATION)
        which = lambda name: None if name == "docker" else f"/usr/bin/{name}"  # noqa: E731
        report = self.run_preflight(environ={}, which=which)
        self.assertEqual(self.status_of(report, "PG_EVIDENCE"), "FAIL")
        message = self.message_of(report, "PG_EVIDENCE")
        self.assertIn("MIGRATION_DATABASE_URL", message)
        self.assertEqual(report.exit_code, 1)

    def test_docker_daemon_down_counts_as_unavailable(self):
        self.build(repo_cell="Backend", branch_work=self.MIGRATION)
        runner = RecordingRunner(fail={("docker", "info"): (1, "Cannot connect to the Docker daemon")})
        report = self.run_preflight(environ={}, runner=runner)
        self.assertEqual(self.status_of(report, "PG_EVIDENCE"), "FAIL")
        self.assertIn("daemon", self.message_of(report, "PG_EVIDENCE"))

    def test_supplied_url_makes_postgres_available_without_running_tests(self):
        self.build(repo_cell="Backend", branch_work=self.MIGRATION)
        pg = FakePg()
        report = self.run_preflight(environ={"MIGRATION_DATABASE_URL": self.URL}, pg_runner=pg)
        self.assertEqual(self.status_of(report, "PG_EVIDENCE"), "PASS")
        self.assertIn("MIGRATION_DATABASE_URL", self.message_of(report, "PG_EVIDENCE"))
        self.assertNotIn("pw12345678", self.message_of(report, "PG_EVIDENCE"))
        self.assertEqual(pg.calls, [])

    def test_docker_available_counts_as_available_without_running_tests(self):
        self.build(repo_cell="Backend", branch_work=self.MIGRATION)
        pg = FakePg()
        report = self.run_preflight(environ={}, pg_runner=pg)
        self.assertEqual(self.status_of(report, "PG_EVIDENCE"), "PASS")
        self.assertIn("container", self.message_of(report, "PG_EVIDENCE"))
        self.assertEqual(pg.calls, [])

    def test_run_gates_runs_the_suite_on_postgres_and_passes_on_zero_skips(self):
        self.build(repo_cell="Backend", branch_work=self.MIGRATION)
        pg = FakePg()
        report = self.run_preflight(run_gates=True, pg_runner=pg, environ={})
        self.assertEqual(self.status_of(report, "PG_EVIDENCE"), "PASS", self.message_of(report, "PG_EVIDENCE"))
        self.assertEqual(pg.calls, ["acme-backend"])
        self.assertIn("0 skipped", self.message_of(report, "PG_EVIDENCE"))

    def test_run_gates_fails_when_tests_were_skipped(self):
        self.build(repo_cell="Backend", branch_work=self.MIGRATION)
        report = self.run_preflight(run_gates=True, pg_runner=FakePg(skipped=41), environ={})
        self.assertEqual(self.status_of(report, "PG_EVIDENCE"), "FAIL")
        self.assertIn("skipped", self.message_of(report, "PG_EVIDENCE"))

    def test_run_gates_reports_unavailable_postgres_as_a_single_line_failure(self):
        self.build(repo_cell="Backend", branch_work=self.MIGRATION)
        report = self.run_preflight(run_gates=True, pg_runner=FakePg(error="Docker daemon is not running"), environ={})
        self.assertEqual(self.status_of(report, "PG_EVIDENCE"), "FAIL")
        self.assertNotIn("\n", self.message_of(report, "PG_EVIDENCE"))
        self.assertIn("Docker daemon", self.message_of(report, "PG_EVIDENCE"))

    def test_postgres_tests_are_not_run_when_the_tree_is_dirty(self):
        self.build(repo_cell="Backend", branch_work=self.MIGRATION)
        (self.ws / "acme-backend" / "scratch.txt").write_text("x", encoding="utf-8")
        pg = FakePg()
        report = self.run_preflight(run_gates=True, pg_runner=pg, environ={})
        self.assertEqual(self.status_of(report, "PG_EVIDENCE"), "SKIP")
        self.assertEqual(pg.calls, [])


def plan_header(**fields) -> str:
    lines = ["---", f"task_id: {TASK}"] + [f"{key}: {value}" for key, value in fields.items()] + ["---", "# plan", ""]
    return "\n".join(lines)


class TestPlanScope(PreflightFixture):
    def scope(self, repo_cell="Backend", header_fields=None, files=None, repo="acme-backend", preflight=None):
        fields = {"classification": "MEDIUM", "declared_files": "acme-backend:app/modules/cycles/**"}
        fields.update(header_fields or {})
        self.build(
            repo_cell=repo_cell,
            plan_text=plan_header(**fields),
            branch_work={repo: files or {"app/modules/cycles/schemas.py": "x = 1\n"}},
        )
        return self.run_preflight(**(preflight or {}))

    def test_all_changed_files_declared_passes(self):
        report = self.scope()
        self.assertEqual(self.status_of(report, "PLAN_SCOPE"), "PASS", self.message_of(report, "PLAN_SCOPE"))

    def test_undeclared_production_file_fails_and_is_named(self):
        report = self.scope(files={"app/modules/cycles/schemas.py": "x\n", "app/modules/cycles_extra/service.py": "y\n"})
        self.assertEqual(self.status_of(report, "PLAN_SCOPE"), "FAIL")
        self.assertIn("app/modules/cycles_extra/service.py", self.message_of(report, "PLAN_SCOPE"))
        self.assertEqual(report.exit_code, 1)

    def test_undeclared_test_or_document_file_only_warns(self):
        report = self.scope(files={"app/modules/cycles/schemas.py": "x\n", "tests/test_other.py": "t\n", "NOTES.md": "n\n"})
        self.assertEqual(self.status_of(report, "PLAN_SCOPE"), "WARN")
        self.assertIn("tests/test_other.py", self.message_of(report, "PLAN_SCOPE"))

    def test_undeclared_production_code_fails_whatever_class_the_plan_declares(self):
        report = self.scope(header_fields={"classification": "LIGHT"}, files={"app/other/x.py": "x\n"})
        self.assertEqual(self.status_of(report, "PLAN_SCOPE"), "FAIL")

    def test_accept_undeclared_marks_a_path_as_agreed(self):
        report = self.scope(files={"app/other/x.py": "x\n"}, preflight={"accept_undeclared": ["acme-backend:app/other/x.py"]})
        self.assertEqual(self.status_of(report, "PLAN_SCOPE"), "PASS", self.message_of(report, "PLAN_SCOPE"))

    def test_task_records_in_docs_are_ignored(self):
        info = self.build(repo_cell="Backend", plan_text=plan_header(classification="MEDIUM", declared_files="acme-backend:app/**"), branch_work={"acme-backend": {"app/x.py": "x\n"}})
        docs = info["docs"]
        git(docs, "switch", "-c", "task")
        (docs / "agent-work" / "audits").mkdir(parents=True, exist_ok=True)
        (docs / "agent-work" / "audits" / "r.md").write_text("r\n", encoding="utf-8")
        git(docs, "add", "-A")
        git(docs, "commit", "-m", "records")
        self.assertEqual(self.status_of(self.run_preflight(), "PLAN_SCOPE"), "PASS")

    def test_declared_kb_files_count_as_declared(self):
        self.build(
            repo_cell="Tooling (Billy-Skill) + Docs + KB",
            plan_text=plan_header(classification="LIGHT", declared_files="Billy-Skill:CHANGELOG.md", kb_files="acme-kb:GLOSSARY.md"),
            branch_work={"Billy-Skill": {"CHANGELOG.md": "c\n"}, "acme-kb": {"GLOSSARY.md": "g\n"}},
        )
        self.assertEqual(self.status_of(self.run_preflight(), "PLAN_SCOPE"), "PASS")

    def test_pattern_without_a_repository_applies_to_every_repository(self):
        report = self.scope(header_fields={"declared_files": "app/modules/cycles/**"})
        self.assertEqual(self.status_of(report, "PLAN_SCOPE"), "PASS")

    def test_double_star_pattern_matches_nested_paths(self):
        report = self.scope(header_fields={"declared_files": "acme-backend:app/**"}, files={"app/a/b/c/d.py": "x\n"})
        self.assertEqual(self.status_of(report, "PLAN_SCOPE"), "PASS")

    def test_plan_without_a_header_warns_instead_of_failing(self):
        self.build(repo_cell="Backend", plan_text="# legacy plan\n", branch_work={"acme-backend": {"app/x.py": "x\n"}})
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "PLAN_SCOPE"), "WARN")
        self.assertIn("header", self.message_of(report, "PLAN_SCOPE"))
        self.assertNotIn("PLAN_SCOPE", self.failed_ids(report))

    def test_header_without_declared_files_warns(self):
        self.build(repo_cell="Backend", plan_text=plan_header(classification="MEDIUM"), branch_work={"acme-backend": {"app/x.py": "x\n"}})
        self.assertEqual(self.status_of(self.run_preflight(), "PLAN_SCOPE"), "WARN")

    def test_no_changes_is_skipped(self):
        self.build(repo_cell="Backend", plan_text=plan_header(classification="MEDIUM", declared_files="acme-backend:app/**"))
        self.assertEqual(self.status_of(self.run_preflight(), "PLAN_SCOPE"), "SKIP")

    def test_renamed_file_is_checked_by_its_new_path(self):
        self.build(
            repo_cell="Backend",
            plan_text=plan_header(classification="MEDIUM", declared_files="acme-backend:app/new/**"),
            repo_files={"acme-backend": {"app/old/mod.py": "x = 1\n" * 30}},
        )
        repo = self.ws / "acme-backend"
        git(repo, "switch", "-c", "task")
        (repo / "app" / "new").mkdir(parents=True)
        git(repo, "mv", "app/old/mod.py", "app/new/mod.py")
        git(repo, "commit", "-m", "rename")
        # the ledger SHA now lags HEAD by one commit; scope is judged on the real diff regardless
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "PLAN_SCOPE"), "PASS", self.message_of(report, "PLAN_SCOPE"))


class TestKbValid(PreflightFixture):
    KB_CELL = "Tooling (Billy-Skill) + Docs + KB"
    KB_FILES = {"acme-kb": {"scripts/validate_kb.py": "print('ok')\n", "KNOWLEDGE_MAP.json": '{"entries": []}\n'}}

    def test_exit_zero_passes(self):
        self.build(repo_cell=self.KB_CELL, repo_files=self.KB_FILES)
        runner = RecordingRunner()
        report = self.run_preflight(runner=runner)
        self.assertEqual(self.status_of(report, "KB_VALID"), "PASS", self.message_of(report, "KB_VALID"))
        self.assertIn(["python3", "scripts/validate_kb.py"], runner.commands("acme-kb"))

    def test_nonzero_exit_fails_with_the_last_line(self):
        self.build(repo_cell=self.KB_CELL, repo_files=self.KB_FILES)
        runner = RecordingRunner(fail={("python3", "scripts/validate_kb.py"): (1, "validate\nKB validation failed: 3 error(s), 0 warning(s)")})
        report = self.run_preflight(runner=runner)
        self.assertEqual(self.status_of(report, "KB_VALID"), "FAIL")
        self.assertIn("3 error(s)", self.message_of(report, "KB_VALID"))

    def test_skipped_without_the_kb_repository(self):
        self.build(repo_cell="Backend")
        self.assertEqual(self.status_of(self.run_preflight(), "KB_VALID"), "SKIP")

    def test_skipped_when_the_validator_script_is_absent(self):
        self.build(repo_cell=self.KB_CELL)
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "KB_VALID"), "SKIP")
        self.assertIn("validate_kb.py", self.message_of(report, "KB_VALID"))


class TestKbPins(PreflightFixture):
    KB_CELL = "Tooling (Billy-Skill) + Docs + KB"
    SKILL_PATH = "core-skills/audit-task/SKILL.md"

    @staticmethod
    def knowledge_map(*pins) -> str:
        entries = [
            {
                "kb_id": kb_id,
                "source_refs": [
                    {"repo": repo, "path": path, "commit_sha": "a" * 40, "content_sha256": digest, "working_tree_state": "clean", "verified_at": "2026-11-25T00:00:00Z"}
                ],
            }
            for kb_id, repo, path, digest in pins
        ]
        return json.dumps({"schema_version": "1.0.0", "entries": entries})

    def scenario(self, *, impact, pin_content="v1\n", kb_branch_work=True, extra_pins=(), skill_content="v2\n", map_override=None):
        pins = [("KB-OPS-001", "Billy-Skill", self.SKILL_PATH, sha256_text(pin_content)), *extra_pins]
        kb_files = {"KNOWLEDGE_MAP.json": map_override or self.knowledge_map(*pins), "scripts/validate_kb.py": "print('ok')\n"}
        header = plan_header(classification="HEAVY", declared_files=f"Billy-Skill:{self.SKILL_PATH}", kb_impact=impact, kb_files="acme-kb:KNOWLEDGE_MAP.json")
        branch_work = {"Billy-Skill": {self.SKILL_PATH: skill_content}}
        if kb_branch_work:
            branch_work["acme-kb"] = {"GLOSSARY.md": "term\n"}
        self.build(
            repo_cell=self.KB_CELL,
            plan_text=header,
            repo_files={"Billy-Skill": {self.SKILL_PATH: "v1\n"}, "acme-kb": kb_files},
            branch_work=branch_work,
        )
        return self.run_preflight()

    def test_no_pin_pointing_at_a_changed_file_passes_for_any_impact(self):
        report = self.scenario(impact="NONE", map_override=self.knowledge_map(("KB-X", "acme-docs", "README.md", "0" * 64)))
        self.assertEqual(self.status_of(report, "KB_PINS"), "PASS", self.message_of(report, "KB_PINS"))

    def test_impact_none_with_a_pinned_changed_file_fails_and_names_the_entry(self):
        report = self.scenario(impact="NONE")
        self.assertEqual(self.status_of(report, "KB_PINS"), "FAIL")
        message = self.message_of(report, "KB_PINS")
        self.assertIn("KB-OPS-001", message)
        self.assertIn(self.SKILL_PATH, message)
        self.assertIn("NONE", message)

    def test_impact_verify_only_warns(self):
        report = self.scenario(impact="VERIFY_ONLY")
        self.assertEqual(self.status_of(report, "KB_PINS"), "WARN")
        self.assertNotIn("KB_PINS", self.failed_ids(report))

    def test_update_required_with_a_stale_pin_fails(self):
        report = self.scenario(impact="UPDATE_REQUIRED", pin_content="v1\n")
        self.assertEqual(self.status_of(report, "KB_PINS"), "FAIL")
        self.assertIn("stale", self.message_of(report, "KB_PINS"))

    def test_update_required_with_fresh_pins_and_kb_commits_passes(self):
        report = self.scenario(impact="UPDATE_REQUIRED", pin_content="v2\n")
        self.assertEqual(self.status_of(report, "KB_PINS"), "PASS", self.message_of(report, "KB_PINS"))

    def test_update_required_without_any_kb_commit_fails_even_with_fresh_pins(self):
        report = self.scenario(impact="UPDATE_REQUIRED", pin_content="v2\n", kb_branch_work=False)
        self.assertEqual(self.status_of(report, "KB_PINS"), "FAIL")
        self.assertIn("no commit", self.message_of(report, "KB_PINS"))

    def test_plan_without_a_kb_impact_declaration_warns_when_a_pin_is_hit(self):
        kb_files = {"KNOWLEDGE_MAP.json": self.knowledge_map(("KB-OPS-001", "Billy-Skill", self.SKILL_PATH, sha256_text("v1\n")))}
        self.build(
            repo_cell=self.KB_CELL,
            plan_text="# legacy plan\n",
            repo_files={"Billy-Skill": {self.SKILL_PATH: "v1\n"}, "acme-kb": kb_files},
            branch_work={"Billy-Skill": {self.SKILL_PATH: "v2\n"}},
        )
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "KB_PINS"), "WARN")
        self.assertIn("KB Impact", self.message_of(report, "KB_PINS"))

    def decisions_scenario(self, impact: str, *, edit: bool):
        """A task whose docs branch appends a DEC-AW record to the pinned DECISIONS.md, or edits the existing one."""
        pins = ("KB-CORE-001", "acme-docs", "agent-work/DECISIONS.md", "0" * 64)
        info = self.build(
            repo_cell=self.KB_CELL,
            plan_text=plan_header(classification="LIGHT", kb_impact=impact),
            repo_files={"acme-kb": {"KNOWLEDGE_MAP.json": self.knowledge_map(pins)}},
            branch_work={"Billy-Skill": {"CHANGELOG.md": "c\n"}},
        )
        docs = info["docs"]
        decisions = docs / "agent-work" / "DECISIONS.md"
        current = decisions.read_text(encoding="utf-8")
        git(docs, "switch", "-c", "task")
        if edit:
            changed = current.replace("(Gate B)", "(Gate B, reworded)", 1)
            self.assertNotEqual(changed, current)
        else:
            changed = current + "### DEC-AW-002 — Approval of Gate C Audit TASK-E00-001\n- **Decision**: APPROVED.\n"
        decisions.write_text(changed, encoding="utf-8")
        git(docs, "add", "-A")
        git(docs, "commit", "-m", "decision")
        return self.run_preflight()

    def test_an_appended_decision_record_warns(self):
        """EPIC-E03-F13: the pin on DECISIONS.md was never checked. An append only warns, whatever the KB Impact."""
        report = self.decisions_scenario("NONE", edit=False)
        self.assertEqual(self.status_of(report, "KB_PINS"), "WARN", self.message_of(report, "KB_PINS"))
        self.assertIn("KB-CORE-001", self.message_of(report, "KB_PINS"))
        self.assertIn("append", self.message_of(report, "KB_PINS"))

    def test_an_edited_decision_record_fails_under_none(self):
        report = self.decisions_scenario("NONE", edit=True)
        self.assertEqual(self.status_of(report, "KB_PINS"), "FAIL", self.message_of(report, "KB_PINS"))
        self.assertIn("KB-CORE-001", self.message_of(report, "KB_PINS"))

    def test_an_appended_ledger_needs_no_repin(self):
        """The stale pin and the missing KB commit do not matter when DECISIONS.md only grew."""
        report = self.decisions_scenario("UPDATE_REQUIRED", edit=False)
        self.assertIn(self.status_of(report, "KB_PINS"), ("PASS", "WARN"), self.message_of(report, "KB_PINS"))
        self.assertNotIn("stale", self.message_of(report, "KB_PINS"))

    def test_a_pin_on_a_deleted_file_is_stale(self):
        pins = [("KB-OPS-001", "Billy-Skill", self.SKILL_PATH, sha256_text("v1\n"))]
        self.build(
            repo_cell=self.KB_CELL,
            plan_text=plan_header(classification="HEAVY", kb_impact="UPDATE_REQUIRED"),
            repo_files={"Billy-Skill": {self.SKILL_PATH: "v1\n", "README.md": "r\n"}, "acme-kb": {"KNOWLEDGE_MAP.json": self.knowledge_map(*pins)}},
            branch_work={"acme-kb": {"GLOSSARY.md": "g\n"}},
        )
        repo = self.ws / "Billy-Skill"
        git(repo, "switch", "-c", "task")
        git(repo, "rm", "-q", self.SKILL_PATH)
        git(repo, "commit", "-m", "remove")
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "KB_PINS"), "FAIL")
        self.assertIn("missing", self.message_of(report, "KB_PINS"))

    def test_skipped_without_a_knowledge_map(self):
        self.build(repo_cell="Backend")
        self.assertEqual(self.status_of(self.run_preflight(), "KB_PINS"), "SKIP")

    def test_unreadable_map_fails(self):
        report = self.scenario(impact="NONE", map_override="{not json")
        self.assertEqual(self.status_of(report, "KB_PINS"), "FAIL")
        self.assertIn("KNOWLEDGE_MAP.json", self.message_of(report, "KB_PINS"))


class TestReviewBinding(PreflightFixture):
    """The pre-commit review must exist, cover the committed content, and (HEAVY or CRITICAL) include a semantic review."""

    SCHEMA = {"acme-backend": {"app/modules/cycles/schemas.py": "x = 1\n"}}
    MIGRATION = {"acme-backend": {"alembic/versions/0010_x.py": "x = 1\n"}}

    def write_sidecar(self, info, *, classification="MEDIUM", files=None, fingerprint=None, verdict="APPROVED_TO_COMMIT", semantic=None, number=1, repo="acme-backend"):
        repo_path = self.ws / repo
        paths = files or sorted(c.path for c in workspace_state_module.committed_changes(repo_path, workspace_state_module.merge_base(repo_path, "main", "origin/main"), "HEAD"))
        actual = workspace_state_module.content_fingerprint(repo_path, paths, rev="HEAD")
        payload = {
            "schema_version": 1,
            "task_id": TASK,
            "attempt": number,
            "verdict": verdict,
            "classification": classification,
            "combined_fingerprint": COMBINED,
            "semantic_review": semantic,
            "repositories": {repo: {"files": paths, "content_fingerprint": fingerprint or actual, "head": "x", "merge_base": "y"}},
        }
        directory = info["docs"] / "agent-work" / "reviews" / TASK
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"review-attempt-{number:03d}.json").write_text(json.dumps(payload), encoding="utf-8")
        (directory / f"review-attempt-{number:03d}.md").write_text("# review\n", encoding="utf-8")
        git(info["docs"], "add", "-A")
        git(info["docs"], "commit", "-m", f"review {number}")

    def semantic(self, degraded=False, fingerprint=COMBINED_VALUE):
        record = {"reviewer": "fresh subagent", "model": "m", "degraded": degraded, "domains_reviewed": ["Business Correctness"], "findings": [], "summary": "ok"}
        if fingerprint:
            record["content_fingerprint"] = fingerprint
        return record

    def test_no_review_at_all_fails(self):
        self.build(repo_cell="Backend", plan_text=plan_header(classification="MEDIUM", declared_files="acme-backend:app/**"), branch_work=self.SCHEMA)
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "REVIEW_PRESENT"), "FAIL")
        self.assertIn("no pre-commit review", self.message_of(report, "REVIEW_PRESENT"))

    def test_matching_approved_review_passes(self):
        info = self.build(repo_cell="Backend", plan_text=plan_header(classification="MEDIUM", declared_files="acme-backend:app/**"), branch_work=self.SCHEMA)
        self.write_sidecar(info)
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "REVIEW_PRESENT"), "PASS", self.message_of(report, "REVIEW_PRESENT"))
        self.assertEqual(self.status_of(report, "SEMANTIC_REVIEW"), "SKIP")

    def test_code_edited_after_the_review_fails_with_the_file_name(self):
        info = self.build(repo_cell="Backend", plan_text=plan_header(classification="MEDIUM", declared_files="acme-backend:app/**"), branch_work=self.SCHEMA)
        self.write_sidecar(info, fingerprint="0" * 64)
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "REVIEW_PRESENT"), "FAIL")
        self.assertIn("changed since the review", self.message_of(report, "REVIEW_PRESENT"))

    def test_a_file_changed_that_the_review_never_listed_fails(self):
        info = self.build(repo_cell="Backend", plan_text=plan_header(classification="MEDIUM", declared_files="acme-backend:app/**"), branch_work=self.SCHEMA)
        self.write_sidecar(info, files=["README.md"])
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "REVIEW_PRESENT"), "FAIL")
        self.assertIn("app/modules/cycles/schemas.py", self.message_of(report, "REVIEW_PRESENT"))

    def test_remediation_required_verdict_fails(self):
        info = self.build(repo_cell="Backend", plan_text=plan_header(classification="MEDIUM", declared_files="acme-backend:app/**"), branch_work=self.SCHEMA)
        self.write_sidecar(info, verdict="REMEDIATION_REQUIRED")
        self.assertEqual(self.status_of(self.run_preflight(), "REVIEW_PRESENT"), "FAIL")

    def test_the_latest_attempt_is_the_one_that_counts(self):
        info = self.build(repo_cell="Backend", plan_text=plan_header(classification="MEDIUM", declared_files="acme-backend:app/**"), branch_work=self.SCHEMA)
        self.write_sidecar(info, verdict="REMEDIATION_REQUIRED", number=1)
        self.write_sidecar(info, number=2)
        self.assertEqual(self.status_of(self.run_preflight(), "REVIEW_PRESENT"), "PASS")

    def test_legacy_markdown_only_review_warns(self):
        info = self.build(repo_cell="Backend", plan_text=plan_header(classification="MEDIUM", declared_files="acme-backend:app/**"), branch_work=self.SCHEMA)
        directory = info["docs"] / "agent-work" / "reviews" / TASK
        directory.mkdir(parents=True)
        (directory / "review-attempt-001.md").write_text("# legacy review\n", encoding="utf-8")
        git(info["docs"], "add", "-A")
        git(info["docs"], "commit", "-m", "legacy review")
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "REVIEW_PRESENT"), "WARN")
        self.assertIn("no JSON sidecar", self.message_of(report, "REVIEW_PRESENT"))
        self.assertEqual(report.exit_code, 0)

    def test_corrupt_sidecar_fails(self):
        info = self.build(repo_cell="Backend", plan_text=plan_header(classification="MEDIUM", declared_files="acme-backend:app/**"), branch_work=self.SCHEMA)
        directory = info["docs"] / "agent-work" / "reviews" / TASK
        directory.mkdir(parents=True)
        (directory / "review-attempt-001.json").write_text("{broken", encoding="utf-8")
        git(info["docs"], "add", "-A")
        git(info["docs"], "commit", "-m", "bad")
        self.assertEqual(self.status_of(self.run_preflight(), "REVIEW_PRESENT"), "FAIL")

    def test_heavy_task_without_a_semantic_review_fails(self):
        info = self.build(repo_cell="Backend", plan_text=plan_header(classification="CRITICAL", declared_files="acme-backend:alembic/**"), branch_work=self.MIGRATION)
        self.write_sidecar(info, classification="CRITICAL", semantic=None)
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "SEMANTIC_REVIEW"), "FAIL")
        self.assertIn("CRITICAL", self.message_of(report, "SEMANTIC_REVIEW"))

    def test_heavy_task_with_a_semantic_review_passes(self):
        info = self.build(repo_cell="Backend", plan_text=plan_header(classification="CRITICAL", declared_files="acme-backend:alembic/**"), branch_work=self.MIGRATION)
        self.write_sidecar(info, classification="CRITICAL", semantic=self.semantic())
        self.assertEqual(self.status_of(self.run_preflight(), "SEMANTIC_REVIEW"), "PASS")

    def test_a_semantic_review_without_a_fingerprint_fails(self):
        info = self.build(repo_cell="Backend", plan_text=plan_header(classification="CRITICAL", declared_files="acme-backend:alembic/**"), branch_work=self.MIGRATION)
        self.write_sidecar(info, classification="CRITICAL", semantic=self.semantic(fingerprint=""))
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "SEMANTIC_REVIEW"), "FAIL")
        self.assertIn("content_fingerprint", self.message_of(report, "SEMANTIC_REVIEW"))

    def test_a_semantic_review_bound_to_other_content_fails(self):
        info = self.build(repo_cell="Backend", plan_text=plan_header(classification="CRITICAL", declared_files="acme-backend:alembic/**"), branch_work=self.MIGRATION)
        self.write_sidecar(info, classification="CRITICAL", semantic=self.semantic(fingerprint="d" * 64))
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "SEMANTIC_REVIEW"), "FAIL")
        self.assertIn("different content", self.message_of(report, "SEMANTIC_REVIEW"))

    def test_degraded_semantic_review_warns(self):
        info = self.build(repo_cell="Backend", plan_text=plan_header(classification="CRITICAL", declared_files="acme-backend:alembic/**"), branch_work=self.MIGRATION)
        self.write_sidecar(info, classification="CRITICAL", semantic=self.semantic(degraded=True))
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "SEMANTIC_REVIEW"), "WARN")
        self.assertIn("DEGRADED_VERIFICATION", self.message_of(report, "SEMANTIC_REVIEW"))
        self.assertEqual(report.exit_code, 0)

    def test_class_is_taken_from_the_real_diff_not_from_the_review_file(self):
        """A review that claims MEDIUM for a migration cannot skip the semantic review."""
        info = self.build(repo_cell="Backend", plan_text=plan_header(classification="MEDIUM", declared_files="acme-backend:alembic/**"), branch_work=self.MIGRATION)
        self.write_sidecar(info, classification="MEDIUM", semantic=None)
        self.assertEqual(self.status_of(self.run_preflight(), "SEMANTIC_REVIEW"), "FAIL")


class TestPlanSize(PreflightFixture):
    SCHEMA = {"acme-backend": {"app/modules/cycles/schemas.py": "x = 1\n"}}

    def sized_plan(self, classification: str, total_bytes: int) -> str:
        base = plan_header(classification=classification, declared_files="acme-backend:app/**")
        return base + "x" * max(0, total_bytes - len(base.encode("utf-8")))

    def test_plan_within_the_budget_passes(self):
        self.build(repo_cell="Backend", plan_text=self.sized_plan("MEDIUM", 7000), branch_work=self.SCHEMA)
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "PLAN_SIZE"), "PASS", self.message_of(report, "PLAN_SIZE"))

    def test_plan_over_the_budget_warns_and_never_fails(self):
        self.build(repo_cell="Backend", plan_text=self.sized_plan("MEDIUM", 9000), branch_work=self.SCHEMA)
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "PLAN_SIZE"), "WARN")
        message = self.message_of(report, "PLAN_SIZE")
        self.assertIn("9000", message)
        self.assertIn("8192", message)
        self.assertNotIn("PLAN_SIZE", self.failed_ids(report))

    def test_heavy_and_critical_get_the_larger_budget(self):
        for cls in ("HEAVY", "CRITICAL"):
            with self.subTest(cls=cls):
                with tempfile.TemporaryDirectory() as tmp:
                    self.ws = Path(tmp)
                    self.build(repo_cell="Backend", plan_text=self.sized_plan(cls, 14000), branch_work=self.SCHEMA)
                    self.assertEqual(self.status_of(self.run_preflight(), "PLAN_SIZE"), "PASS")

    def test_the_budget_follows_the_computed_class_when_it_is_higher(self):
        """A plan that declares LIGHT but changes a migration is judged against the CRITICAL budget, not the LIGHT one."""
        self.build(repo_cell="Backend", plan_text=self.sized_plan("LIGHT", 5000), branch_work={"acme-backend": {"alembic/versions/0010_x.py": "x = 1\n"}})
        self.assertEqual(self.status_of(self.run_preflight(), "PLAN_SIZE"), "PASS")

    def test_a_light_plan_over_three_kb_warns(self):
        self.build(repo_cell="Primary repo", plan_text=self.sized_plan("LIGHT", 4000))
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "PLAN_SIZE"), "WARN")

    def test_plan_without_a_header_is_measured_against_the_computed_class(self):
        self.build(repo_cell="Backend", plan_text="# legacy\n" + "x" * 9000, branch_work=self.SCHEMA)
        self.assertEqual(self.status_of(self.run_preflight(), "PLAN_SIZE"), "WARN")

    def test_missing_plan_is_skipped_because_plan_bound_already_fails(self):
        self.build(repo_cell="Backend", plan_text=None, branch_work=self.SCHEMA)
        self.assertEqual(self.status_of(self.run_preflight(), "PLAN_SIZE"), "SKIP")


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
        self.assertIn("team.yaml", result.stderr)

    def test_cli_passes_for_a_docs_only_valid_task(self):
        self.build(repo_cell="Primary repo")
        result = self.run_cli()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("PREFLIGHT: PASS", result.stdout)


class TestRunnerGuard(PreflightFixture):
    """audit_runner must not create an attempt directory when preflight fails (AC-02)."""

    def run_runner(self, *extra):
        audits = self.ws / "acme-docs" / "agent-work" / "audits"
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



class TestKbPinsWithoutTheKbInTheTask(PreflightFixture):
    """A backend task that edits a pinned file is a KB drift risk even when its ledger row never names the KB."""

    PINNED = "app/modules/cycles/service.py"

    def scenario(self, impact):
        pin = {
            "kb_id": "KB-BE-001",
            "source_refs": [
                {"repo": "acme-backend", "path": self.PINNED, "commit_sha": "a" * 40, "content_sha256": sha256_text("v1\n"),
                 "working_tree_state": "clean", "verified_at": "2026-11-25T00:00:00Z"}
            ],
        }
        self.build(
            repo_cell="Backend",
            plan_text=plan_header(classification="MEDIUM", declared_files="acme-backend:app/**", kb_impact=impact),
            repo_files={"acme-backend": {self.PINNED: "v1\n"}},
            branch_work={"acme-backend": {self.PINNED: "v2\n"}},
        )
        make_repo(self.ws / "acme-kb", {"KNOWLEDGE_MAP.json": json.dumps({"entries": [pin]}), "scripts/validate_kb.py": "print('ok')\n"})
        return self.run_preflight()

    def test_impact_none_fails_and_names_the_entry(self):
        report = self.scenario("NONE")
        self.assertEqual(self.status_of(report, "KB_PINS"), "FAIL", self.message_of(report, "KB_PINS"))
        self.assertIn("KB-BE-001", self.message_of(report, "KB_PINS"))

    def test_impact_verify_only_warns(self):
        self.assertEqual(self.status_of(self.scenario("VERIFY_ONLY"), "KB_PINS"), "WARN")

    def test_a_task_without_any_pinned_change_still_passes(self):
        self.build(repo_cell="Backend", plan_text=plan_header(classification="MEDIUM", declared_files="acme-backend:app/**", kb_impact="NONE"),
                   branch_work={"acme-backend": {"app/modules/cycles/schemas.py": "x\n"}})
        make_repo(self.ws / "acme-kb", {"KNOWLEDGE_MAP.json": json.dumps({"entries": []})})
        self.assertEqual(self.status_of(self.run_preflight(), "KB_PINS"), "PASS")


class TestDiffMustBeReadable(PreflightFixture):
    def test_an_unreadable_diff_fails_instead_of_looking_like_an_empty_one(self):
        self.build(repo_cell="Backend", plan_text=plan_header(classification="LIGHT"), branch_work={"acme-backend": {"alembic/versions/0010_x.py": "x\n"}})
        git(self.ws / "acme-backend", "branch", "-m", "main", "trunk")
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "DIFF_READABLE"), "FAIL")
        self.assertIn("merge base", self.message_of(report, "DIFF_READABLE"))
        self.assertEqual(report.exit_code, 1)

    def test_a_readable_diff_passes(self):
        self.build(repo_cell="Backend", branch_work={"acme-backend": {"app/modules/cycles/schemas.py": "x\n"}})
        self.assertEqual(self.status_of(self.run_preflight(), "DIFF_READABLE"), "PASS")


class TestSpecWithoutDigestAfterBinding(PreflightFixture):
    def test_a_spec_approved_after_digest_binding_without_a_digest_fails(self):
        late = "### DEC-AW-020 — Approval of SPEC-E02 (Gate A)\n- **Decision**: APPROVED as written.\n\n"
        self.build(repo_cell="Backend", spec_cell="SPEC-E02", spec_text="# spec\n", spec_dec=late)
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "SPEC_BOUND"), "FAIL")
        self.assertIn("DEC-AW-020", self.message_of(report, "SPEC_BOUND"))
        self.assertIn("spec_content_sha256", self.message_of(report, "SPEC_BOUND"))


class TestRemediationPlanScope(PreflightFixture):
    def test_a_bound_remediation_plan_extends_the_declared_scope(self):
        remediation = plan_header(classification="MEDIUM", declared_files="acme-backend:app/b/**")
        bound = f"### DEC-AW-002 — Approval of remediation plan (Gate B)\n- `plan_content_sha256: {sha256_text(remediation)}`\n\n"
        self.build(
            repo_cell="Backend",
            plan_text=plan_header(classification="MEDIUM", declared_files="acme-backend:app/a/**"),
            extra_plans={f"{TASK}-remediation-001": remediation},
            decisions_extra=bound,
            branch_work={"acme-backend": {"app/a/x.py": "x\n", "app/b/y.py": "y\n"}},
        )
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "PLAN_BOUND"), "PASS", self.message_of(report, "PLAN_BOUND"))
        self.assertEqual(self.status_of(report, "PLAN_SCOPE"), "PASS", self.message_of(report, "PLAN_SCOPE"))


class TestScopeUsesTheEffectiveClass(PreflightFixture):
    def test_a_declared_light_class_does_not_excuse_undeclared_production_code(self):
        self.build(
            repo_cell="Backend",
            plan_text=plan_header(classification="LIGHT", declared_files="acme-docs:README.md"),
            branch_work={"acme-backend": {"app/modules/auth/service.py": "x\n"}},
        )
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "PLAN_SCOPE"), "FAIL", self.message_of(report, "PLAN_SCOPE"))

    def test_the_gate_names_the_override_that_exists_at_audit_time(self):
        self.build(repo_cell="Backend", plan_text=plan_header(classification="MEDIUM", declared_files="acme-backend:app/a/**"),
                   branch_work={"acme-backend": {"app/zzz/x.py": "x\n"}})
        message = self.message_of(self.run_preflight(), "PLAN_SCOPE")
        self.assertIn("remediation plan", message)
        self.assertIn("audit_preflight.py --accept-undeclared", message)


class TestSkillGateSelection(PreflightFixture):
    def skill_gates(self, files, runner):
        self.build(repo_cell="Tooling (Billy-Skill)", branch_work={"Billy-Skill": files})
        return self.run_preflight(runner=runner, run_gates=True), runner

    def test_every_test_module_is_mapped_to_a_skill_or_marked_full_suite_only(self):
        mapped = (
            set(pf.SKILL_CORE_MODULES)
            | {m for modules in pf.SKILL_MODULES.values() for m in modules}
            | {m for _pattern, modules in pf.SKILL_PATH_MODULES for m in modules}
            | set(pf.SKILL_FULL_SUITE_ONLY)
        )
        on_disk = {path.stem for path in (REPO_ROOT / "tests").glob("test_*.py")}
        self.assertEqual(sorted(on_disk - mapped), [], "a test module that no changed file selects is only run by the advisory full suite")

    def test_the_jira_sync_skill_installer_and_routing_files_select_their_modules(self):
        cases = {
            "core-skills/jira-sync/scripts/x.py": "tests.test_jira_sync",
            "install.sh": "tests.test_installer",
            "config/acme-docs-jira-status-map.json": "tests.test_jira_sync",
        }
        for path, module in cases.items():
            with self.subTest(path=path):
                modules = pf._skill_test_modules([pf.Change("Billy-Skill", path, "M")], tooling_repo="Billy-Skill")
                self.assertIn(module, modules)

    def test_new_pick_task_modules_are_selected(self):
        _report, runner = self.skill_gates({"core-skills/pick-task/scripts/task_reviewer.py": "x\n"}, RecordingRunner())
        targeted = runner.commands("Billy-Skill")[0]
        for module in ("tests.test_task_reviewer", "tests.test_context_pack"):
            self.assertIn(module, targeted)

    def test_new_audit_task_modules_are_selected(self):
        _report, runner = self.skill_gates({"core-skills/audit-task/scripts/render_audit_report.py": "x\n"}, RecordingRunner())
        targeted = runner.commands("Billy-Skill")[0]
        for module in ("tests.test_report_compaction", "tests.test_audit_engine_changes"):
            self.assertIn(module, targeted)

    def test_the_ledger_guard_tests_run_for_each_skill_that_ships_the_guard(self):
        for skill in ("pick-task", "audit-task", "safe-git-pr"):
            with self.subTest(skill=skill):
                modules = pf._skill_test_modules([pf.Change("Billy-Skill", f"core-skills/{skill}/scripts/ledger_merge_guard.py", "M")], tooling_repo="Billy-Skill")
                self.assertIn("tests.test_ledger_merge_guard", modules)

    def test_a_deleted_test_file_is_not_selected(self):
        self.build(repo_cell="Tooling (Billy-Skill)", repo_files={"Billy-Skill": {"tests/test_gone.py": "x = 1\n"}})
        repo = self.ws / "Billy-Skill"
        git(repo, "switch", "-c", "task")
        git(repo, "rm", "-q", "tests/test_gone.py")
        git(repo, "commit", "-m", "remove test")
        runner = RecordingRunner()
        self.run_preflight(runner=runner, run_gates=True)
        self.assertNotIn("tests.test_gone", runner.commands("Billy-Skill")[0])


class TestKnownLiveDataTests(PreflightFixture):
    """Tests that read ~/.gemini or the live ledger fail on a clean clone (TASK-E00-014); they must not block a gate."""

    UNITTEST_OUTPUT = (
        "======================================================================\n"
        "FAIL: test_live_workspace_e01_dry_run (tests.test_audit_epic.TestArtifactRenderingAndRunner.test_live_workspace_e01_dry_run)\n"
        "----------------------------------------------------------------------\n"
        "Ran 40 tests in 1.0s\n\nFAILED (failures=1)\n"
    )
    FILES = {"core-skills/audit-epic/scripts/x.py": "x\n"}

    def run_with(self, output):
        self.build(repo_cell="Tooling (Billy-Skill)", branch_work={"Billy-Skill": self.FILES})
        runner = RecordingRunner(fail={("python3", "-m", "unittest", "tests.test_audit_epic"): (1, output)})
        return self.run_preflight(runner=runner, run_gates=True)

    def test_only_known_live_data_failures_warn(self):
        report = self.run_with(self.UNITTEST_OUTPUT)
        self.assertEqual(self.status_of(report, "GATES_AT_COMMIT"), "WARN", self.message_of(report, "GATES_AT_COMMIT"))
        self.assertIn("test_live_workspace_e01_dry_run", self.message_of(report, "GATES_AT_COMMIT"))

    def test_any_other_failure_still_fails(self):
        output = self.UNITTEST_OUTPUT + "FAIL: test_real_regression (tests.test_audit_epic.TestX.test_real_regression)\n"
        self.assertEqual(self.status_of(self.run_with(output), "GATES_AT_COMMIT"), "FAIL")

    def test_a_failure_without_parseable_test_names_still_fails(self):
        self.assertEqual(self.status_of(self.run_with("ModuleNotFoundError: no module named x\n"), "GATES_AT_COMMIT"), "FAIL")


class TestRunnerAcceptsAgreedUndeclaredPaths(PreflightFixture):
    """The PLAN_SCOPE message names --accept-undeclared; the runner must honour the same agreement and record it."""

    def build_with_undeclared_file(self):
        self.build(
            repo_cell="Backend",
            plan_text=plan_header(classification="MEDIUM", declared_files="acme-backend:app/a/**"),
            branch_work={"acme-backend": {"app/zzz/x.py": "x\n"}},
        )

    def run_runner(self, *extra):
        audits = self.ws / "acme-docs" / "agent-work" / "audits"
        return audits, subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "audit_runner.py"), "--task-id", TASK, "--audits-dir", str(audits), "--workspace", str(self.ws), *extra],
            capture_output=True, text=True, check=False,
        )

    def test_without_the_agreement_the_plan_scope_check_fails_and_nothing_is_written(self):
        self.build_with_undeclared_file()
        audits, result = self.run_runner()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("[FAIL] PLAN_SCOPE", result.stderr)
        self.assertFalse((audits / TASK).exists())

    def test_with_the_agreement_the_runner_passes_the_plan_scope_check(self):
        """The other checks of this bare fixture (no backend environment, no review) still fail; scope must not."""
        self.build_with_undeclared_file()
        _audits, result = self.run_runner("--accept-undeclared", "acme-backend:app/zzz/x.py")
        self.assertIn("[PASS] PLAN_SCOPE", result.stderr, result.stderr)


class TestGovernanceLedgers(PreflightFixture):
    """Governance ledgers reach the preflight; only generated records stay out (TASK-E00-015, EPIC-E03-F13)."""

    SCHEMA = {"acme-backend": {"app/modules/cycles/schemas.py": "x = 1\n"}}
    GENERATED = ("audits", "reviews", "plans", "epic-audits", "evidence")

    @staticmethod
    def docs_branch(docs: Path, files: dict[str, str], *, append: bool = False) -> None:
        """Commit `files` on a docs task branch; `append` adds the text to the file instead of replacing it."""
        if git(docs, "branch", "--show-current") != "task":
            git(docs, "switch", "-c", "task")
        for rel, content in files.items():
            target = docs / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            existing = target.read_text(encoding="utf-8") if append and target.is_file() else ""
            target.write_text(existing + content, encoding="utf-8")
        git(docs, "add", "-A")
        git(docs, "commit", "-m", "docs work")

    def write_review(self, docs: Path, repositories: dict) -> None:
        payload = {
            "schema_version": 1, "task_id": TASK, "attempt": 1, "verdict": "APPROVED_TO_COMMIT", "classification": "LIGHT",
            "combined_fingerprint": COMBINED, "semantic_review": None, "repositories": repositories,
        }
        directory = docs / "agent-work" / "reviews" / TASK
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "review-attempt-001.json").write_text(json.dumps(payload), encoding="utf-8")
        (directory / "review-attempt-001.md").write_text("# review\n", encoding="utf-8")
        git(docs, "add", "-A")
        git(docs, "commit", "-m", "review")

    def docs_only_ledger_task(self) -> dict:
        info = self.build(repo_cell="Primary repo", plan_text=plan_header(classification="LIGHT", declared_files="acme-docs:README.md"))
        self.docs_branch(info["docs"], {"agent-work/DECISIONS.md": "### DEC-AW-002 — Approval of Gate C\n- **Decision**: APPROVED.\n"}, append=True)
        return info

    def test_generated_records_stay_excluded(self):
        info = self.build(repo_cell="Primary repo", plan_text=plan_header(classification="LIGHT", declared_files="acme-docs:README.md"))
        self.docs_branch(info["docs"], {f"agent-work/{folder}/sample/record.md": "record\n" for folder in self.GENERATED})
        diff = pf.read_task_diff(self.ws, pf.PlanHeader(), ["acme-docs"], docs_repo="acme-docs")
        self.assertEqual(diff.changes, [])
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "REVIEW_PRESENT"), "SKIP", self.message_of(report, "REVIEW_PRESENT"))

    def test_a_docs_only_ledger_change_needs_a_review(self):
        """TASK-E03-011-F02: a DECISIONS.md-only change skipped the review check with 'no changed files'."""
        info = self.docs_only_ledger_task()
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "REVIEW_PRESENT"), "FAIL", self.message_of(report, "REVIEW_PRESENT"))
        self.assertIn("no pre-commit review", self.message_of(report, "REVIEW_PRESENT"))
        self.assertEqual(self.status_of(report, "PLAN_SCOPE"), "PASS", self.message_of(report, "PLAN_SCOPE"))
        # The review the reviewer now writes lists the ledger outside its bound files.
        docs = info["docs"]
        empty = workspace_state_module.content_fingerprint(docs, [], rev="HEAD")
        self.write_review(docs, {"acme-docs": {"files": [], "ledger_files": ["agent-work/DECISIONS.md"], "content_fingerprint": empty, "head": "x", "merge_base": "y"}})
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "REVIEW_PRESENT"), "PASS", self.message_of(report, "REVIEW_PRESENT"))

    def test_the_audit_manifest_sees_the_ledger_change(self):
        from resolve_task_scope import resolve_scope

        self.docs_only_ledger_task()
        manifest = resolve_scope(self.ws, TASK)
        self.assertNotIn("NO_CHANGES", [signal["id"] for signal in manifest["risk_signals"]], manifest["risk_signals"])
        self.assertEqual(manifest["classification_computed"], "LIGHT")

    def test_ledger_edits_after_review_keep_it_valid(self):
        """The checkpoint edits TASKS.md and DECISIONS.md after the review; an older sidecar never listed them."""
        info = self.build(repo_cell="Backend", plan_text=plan_header(classification="MEDIUM", declared_files="acme-backend:app/**"), branch_work=self.SCHEMA)
        backend = self.ws / "acme-backend"
        paths = ["app/modules/cycles/schemas.py"]
        actual = workspace_state_module.content_fingerprint(backend, paths, rev="HEAD")
        self.write_review(info["docs"], {"acme-backend": {"files": paths, "content_fingerprint": actual, "head": "x", "merge_base": "y"}})
        self.docs_branch(
            info["docs"],
            {"agent-work/TASKS.md": "\nCheckpoint note.\n", "agent-work/DECISIONS.md": "### DEC-AW-002 — Gate C\n- **Decision**: APPROVED.\n"},
            append=True,
        )
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "REVIEW_PRESENT"), "PASS", self.message_of(report, "REVIEW_PRESENT"))

    def test_governance_ledgers_need_no_declaration(self):
        info = self.build(repo_cell="Backend", plan_text=plan_header(classification="MEDIUM", declared_files="acme-backend:app/**"), branch_work=self.SCHEMA)
        self.docs_branch(
            info["docs"],
            {
                "agent-work/TASKS.md": "\nCheckpoint note.\n",
                "agent-work/DECISIONS.md": "### DEC-AW-002 — Gate C\n- **Decision**: APPROVED.\n",
                "agent-work/TRACEABILITY.md": "| AC | Test |\n",
                "agent-work/QUESTIONS.md": "## Q1\n",
            },
            append=True,
        )
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "PLAN_SCOPE"), "PASS", self.message_of(report, "PLAN_SCOPE"))

    def test_a_goal_md_pin_is_caught(self):
        """EPIC-E03-F13: KB-CORE-003 pins GOAL.md, which the old agent-work filter hid from KB_PINS."""
        info = self.build(repo_cell="Primary repo", plan_text=plan_header(classification="LIGHT", declared_files="acme-docs:agent-work/GOAL.md", kb_impact="NONE"))
        docs = info["docs"]
        (docs / "agent-work" / "GOAL.md").write_text("goal v1\n", encoding="utf-8")
        git(docs, "add", "-A")
        git(docs, "commit", "-m", "goal")
        pin = {
            "kb_id": "KB-CORE-003",
            "source_refs": [
                {"repo": "acme-docs", "path": "agent-work/GOAL.md", "commit_sha": "a" * 40, "content_sha256": sha256_text("goal v1\n"),
                 "working_tree_state": "clean", "verified_at": "2026-11-25T00:00:00Z"}
            ],
        }
        make_repo(self.ws / "acme-kb", {"KNOWLEDGE_MAP.json": json.dumps({"entries": [pin]})})
        self.docs_branch(docs, {"agent-work/GOAL.md": "goal v2\n"})
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "KB_PINS"), "FAIL", self.message_of(report, "KB_PINS"))
        self.assertIn("KB-CORE-003", self.message_of(report, "KB_PINS"))


class TestSwarmRoutingModuleIsAdvisory(unittest.TestCase):
    def test_a_change_under_the_routing_rules_does_not_select_a_module_that_reads_the_home_directory(self):
        modules = pf._skill_test_modules([pf.Change("Billy-Skill", "antigravity-global-final/config/rules/swarm-model-routing.md", "M")], tooling_repo="Billy-Skill")
        self.assertNotIn("tests.test_swarm_model_routing", modules)
        self.assertIn("test_swarm_model_routing", pf.SKILL_FULL_SUITE_ONLY)


if __name__ == "__main__":
    unittest.main()
