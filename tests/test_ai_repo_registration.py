"""Tests that the workflow tooling supports an `ai` role repository declared in `.agent/team.yaml`."""

from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
AUDIT_SCRIPTS = REPO_ROOT / "core-skills" / "audit-task" / "scripts"
EPIC_SCRIPTS = REPO_ROOT / "core-skills" / "audit-epic" / "scripts"
PICK_SCRIPTS = REPO_ROOT / "core-skills" / "pick-task" / "scripts"
# The preflight fixture module is imported by name, so the tests directory must be importable too
# (audit_preflight runs targeted modules as `python3 -m unittest tests.<module>` from the repo root).
for scripts in (AUDIT_SCRIPTS, EPIC_SCRIPTS, PICK_SCRIPTS, Path(__file__).resolve().parent):
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))

import classify_change as cc  # noqa: E402
import context_pack as cp  # noqa: E402
import resolve_epic_scope  # noqa: E402
import run_integration_checks as ric  # noqa: E402
import task_reviewer as tr  # noqa: E402
import test_audit_preflight as tap  # noqa: E402
import verify_task_ledger  # noqa: E402
import workspace_state as ws  # noqa: E402
from workspace_state import Change  # noqa: E402

AI = "acme-ai"
TEAM_CFG = ws.ProjectConfig(
    project_name="Acme",
    project_slug="acme",
    topology="multi-repo",
    docs_root="acme-docs",
    docs_repo="acme-docs",
    kb_root="acme-kb",
    repositories=[
        ws.RepoConfig(name="acme-backend", path="acme-backend", role="backend"),
        ws.RepoConfig(name="acme-frontend", path="acme-frontend", role="frontend"),
        ws.RepoConfig(name="acme-gateway", path="acme-gateway", role="gateway"),
        ws.RepoConfig(name=AI, path=AI, role="ai"),
        ws.RepoConfig(name="acme-docs", path="acme-docs", role="docs"),
        ws.RepoConfig(name="acme-kb", path="acme-kb", role="kb"),
        ws.RepoConfig(name="Billy-Skill", path="Billy-Skill", role="tooling"),
    ],
    source="team_yaml",
)
TEAM_YAML = (
    "project_name: Acme\n"
    "project_slug: acme\n"
    "topology: multi-repo\n"
    "docs_root: acme-docs\n"
    "kb_root: acme-kb\n"
    "repositories:\n"
    "  - name: acme-backend\n    path: acme-backend\n    role: backend\n"
    "  - name: acme-frontend\n    path: acme-frontend\n    role: frontend\n"
    "  - name: acme-gateway\n    path: acme-gateway\n    role: gateway\n"
    f"  - name: {AI}\n    path: {AI}\n    role: ai\n"
    "  - name: acme-docs\n    path: acme-docs\n    role: docs\n"
    "  - name: acme-kb\n    path: acme-kb\n    role: kb\n"
    "  - name: Billy-Skill\n    path: Billy-Skill\n    role: tooling\n"
)


class TestLedgerCells(unittest.TestCase):
    def test_ai_cells_map_to_the_ai_repository(self):
        cases = {
            "AI": [AI],
            AI: [AI],
            "AI + Backend": [AI, "acme-backend"],
            "Gateway + Backend": ["acme-backend", "acme-gateway"],
            "Primary repo + KB": ["acme-kb"],
            "Email": ["acme-docs"],
            "Detail": ["acme-docs"],
            "Tooling (Billy-Skill)": ["Billy-Skill"],
        }
        for cell, expected in cases.items():
            with self.subTest(cell=cell):
                self.assertEqual(sorted(ws.repos_for(cell, config=TEAM_CFG)), sorted(expected))

    def test_all_includes_the_ai_repository(self):
        self.assertEqual(
            ws.repos_for("All", config=TEAM_CFG),
            ["acme-backend", "acme-frontend", "acme-gateway", AI, "acme-docs", "Billy-Skill"],
        )

    def test_epic_ledger_maps_ai_and_keeps_the_backend_fallback(self):
        self.assertEqual(verify_task_ledger.map_repo_name("AI"), "ai")
        self.assertEqual(verify_task_ledger.map_repo_name("Backend"), "backend")
        self.assertEqual(verify_task_ledger.map_repo_name("Email"), "email")


class TestRiskRules(unittest.TestCase):
    def classify(self, path: str) -> str:
        return cc.classify([Change("ai", path, "M")]).classification

    def test_ai_is_an_application_repository(self):
        self.assertIn("ai", cc.load_rules()["application_repos"])

    def test_ai_runtime_and_supply_chain_paths_are_critical(self):
        for path in (
            "app/core/config.py",
            "app/core/security.py",
            "app/main.py",
            "app/db/base.py",
            "alembic/env.py",
            "contracts/ai-service/v1/job-envelope.schema.json",
            "pyproject.toml",
            "uv.lock",
            "Dockerfile",
            ".github/workflows/ci.yml",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.classify(path), "CRITICAL")

    def test_ai_feature_module_is_not_critical(self):
        self.assertEqual(self.classify("app/modules/ocr/service.py"), "MEDIUM")

    def test_ai_readme_is_light_but_agent_rules_are_not(self):
        self.assertEqual(self.classify("README.md"), "LIGHT")
        self.assertEqual(self.classify("docs/runbook.md"), "LIGHT")
        self.assertNotEqual(self.classify("AGENTS.md"), "LIGHT")

    def test_contract_patterns_name_the_vendored_contract(self):
        self.assertIn("contracts/**", cc._CONTRACT_PATTERNS["ai"])
        self.assertIn("contracts/**", cc._CONTRACT_PATTERNS["backend"])


class TestEpicAudit(unittest.TestCase):
    def test_repository_lists_include_ai(self):
        self.assertEqual(resolve_epic_scope.STANDARD_REPOS, ())
        self.assertIn("ai", ric.MANIFEST_REPOS)

    def test_phase4_has_the_three_uv_gates_for_ai(self):
        gates = [g for g in ric.PHASE4_GATES if g["repo"] == "ai"]
        self.assertEqual(
            [g["cmd"] for g in gates],
            [
                ["uv", "run", "--frozen", "ruff", "check", "."],
                ["uv", "run", "--frozen", "ruff", "format", "--check", "."],
                ["uv", "run", "--frozen", "pytest", "-q", "-p", "no:cacheprovider"],
            ],
        )
        self.assertEqual(len({g["check_id"] for g in ric.PHASE4_GATES}), len(ric.PHASE4_GATES))


class TestContextPack(unittest.TestCase):
    def test_ai_repository_routes_to_the_ai_task_type(self):
        self.assertEqual(cp.ROLE_TASK_TYPE["ai"], "ai")


class TestPreflight(tap.PreflightFixture):
    WORK = {AI: {"app/modules/ocr/service.py": "x = 1\n"}}

    def test_ai_task_needs_uv(self):
        self.build(repo_cell="AI", branch_work=self.WORK)
        which = lambda name: None if name == "uv" else f"/usr/bin/{name}"  # noqa: E731
        report = self.run_preflight(which=which)
        self.assertEqual(self.status_of(report, "ENVIRONMENT"), "FAIL")
        self.assertIn("uv", self.message_of(report, "ENVIRONMENT"))

    def test_ai_import_failure_fails_the_environment(self):
        """Under generic team_yaml config, ENVIRONMENT checks configured gate tools (no hardcoded fastapi probe)."""
        self.build(repo_cell="AI", branch_work=self.WORK)
        which = lambda name: None if name == "uv" else f"/usr/bin/{name}"  # noqa: E731
        report = self.run_preflight(which=which)
        self.assertEqual(self.status_of(report, "ENVIRONMENT"), "FAIL")
        self.assertIn("uv", self.message_of(report, "ENVIRONMENT"))

    def test_ai_gates_run_in_order(self):
        self.build(repo_cell="AI", branch_work=self.WORK)
        runner = tap.RecordingRunner()
        report = self.run_preflight(runner=runner, run_gates=True)
        self.assertEqual(self.status_of(report, "GATES_AT_COMMIT"), "PASS", self.message_of(report, "GATES_AT_COMMIT"))
        self.assertEqual(
            [c for c in runner.commands(AI) if c[:2] != ["uv", "run"] or c[3] != "python"],
            [
                ["uv", "run", "--frozen", "ruff", "check", "."],
                ["uv", "run", "--frozen", "ruff", "format", "--check", "."],
                ["uv", "run", "--frozen", "pytest", "-q"],
            ],
        )

    def test_ai_evidence_label_is_parsed(self):
        import audit_preflight as pf

        found = pf._EVIDENCE_RE.findall("backend=abc1234; ai=def5678")
        self.assertEqual([pf._EVIDENCE_LABELS[label.lower()] for label, _sha in found], ["backend", "ai"])


class TestReviewer(unittest.TestCase):
    def test_python_craftsmanship_checks_apply_to_ai(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".agent").mkdir()
            (root / ".agent" / "team.yaml").write_text(TEAM_YAML, encoding="utf-8")
            target = root / AI / "app" / "api" / "x.py"
            target.parent.mkdir(parents=True)
            target.write_text(
                "def f(a: Any) -> Any:\n    return a\n\nasync def g(session):\n    await session.execute(q)\n",
                encoding="utf-8",
            )
            rules = {f["rule"] for f in tr.scan_craftsmanship_violations(root, {AI: ["app/api/x.py"]})}
        self.assertIn("STRICT_TYPING_NO_ANY", rules)
        self.assertIn("BACKEND_LAYERING", rules)


class TestMissingAiClone(unittest.TestCase):
    """Review Focus 2: a workspace without the configured AI repository clone."""

    HEADER = (
        "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch "
        "| Audit Status | Test evidence | Updated | Chi tiết & Đầu ra (VI) |\n"
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
    )

    def test_claim_of_an_ai_task_without_the_clone_is_refused_and_the_ledger_is_untouched(self):
        import tempfile

        import sync_main

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".agent").mkdir()
            (root / ".agent" / "team.yaml").write_text(TEAM_YAML, encoding="utf-8")
            tasks = root / "acme-docs" / "agent-work" / "TASKS.md"
            tasks.parent.mkdir(parents=True)
            tasks.write_text(
                self.HEADER + "| TASK-E08-003 | AI | Models | None | SPEC-E08 | B | 📥 BACKLOG | Bob | Bob | Alice "
                "| — | — | — | 2026-12-03 | Mô tả |\n",
                encoding="utf-8",
            )
            before = tasks.read_text(encoding="utf-8")
            result = sync_main.setup_task_branch(root, "TASK-E08-003", "bob")
            self.assertEqual(result["status"], "NO_TARGET_REPOSITORY", result)
            self.assertIn(AI, result["message"])
            self.assertEqual(tasks.read_text(encoding="utf-8"), before)

    def epic_records(self, named: bool) -> list[dict]:
        import json
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".agent").mkdir()
            (root / ".agent" / "team.yaml").write_text(TEAM_YAML, encoding="utf-8")
            manifest = {"task_ids": ["TASK-E08-003"]}
            if named:
                attempt = root / "acme-docs" / "agent-work" / "audits" / "TASK-E08-003" / "attempt-001"
                attempt.mkdir(parents=True)
                (attempt / "manifest.json").write_text(
                    json.dumps({"repositories": {AI: {"base_sha": "a" * 40, "target_sha": "b" * 40}}}),
                    encoding="utf-8",
                )
            records = ric.run_all_integration_checks(root, manifest, which=lambda _name: None)
        return [r for r in records if r.get("check_id") in ("A1", "A2", "A3")]

    def test_epic_gates_for_a_missing_named_ai_clone_are_not_run(self):
        records = self.epic_records(named=True)
        self.assertEqual([r["check_id"] for r in records], ["A1", "A2", "A3"])
        self.assertEqual({r["status"] for r in records}, {"NOT_RUN"})

    def test_epic_gates_for_an_unnamed_missing_ai_clone_are_omitted(self):
        self.assertEqual(self.epic_records(named=False), [])


class TestPreflightMissingClone(tap.PreflightFixture):
    def test_missing_ai_directory_is_named_in_the_environment_message(self):
        self.build(repo_cell="AI", branch_work={AI: {"app/x.py": "x = 1\n"}})
        import shutil

        shutil.rmtree(self.ws / AI)
        report = self.run_preflight()
        self.assertEqual(self.status_of(report, "ENVIRONMENT"), "FAIL")
        self.assertIn(f"{AI} repository directory", self.message_of(report, "ENVIRONMENT"))


if __name__ == "__main__":
    unittest.main()
