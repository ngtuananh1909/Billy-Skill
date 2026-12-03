"""TASK-E00-023: the workflow tooling knows the smart5-AI repository (ledger Repo value `AI`).

Covers SPEC-E00-ADDENDUM-AI-SERVICE §11 (T-AIS-tooling) and AC-AIS-004: ledger cells map to smart5-AI,
`All` includes it, risk rules and contract patterns name it, epic audit lists and gates include it,
preflight runs its gates, and the reviewer applies the Python craftsmanship checks to it.
"""

from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
AUDIT_SCRIPTS = REPO_ROOT / "core-skills" / "audit-task" / "scripts"
EPIC_SCRIPTS = REPO_ROOT / "core-skills" / "audit-epic" / "scripts"
PICK_SCRIPTS = REPO_ROOT / "core-skills" / "pick-task" / "scripts"
for scripts in (AUDIT_SCRIPTS, EPIC_SCRIPTS, PICK_SCRIPTS):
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

AI = "smart5-AI"


class TestLedgerCells(unittest.TestCase):
    def test_ai_cells_map_to_the_ai_repository(self):
        cases = {
            "AI": [AI],
            "smart5-AI": [AI],
            "AI + Backend": [AI, "smart5-backend"],
            "Gateway + Backend": ["smart5-backend", "smart5-gateway"],
            "Primary repo + KB": ["smart5-docs", "smart5-kb"],
            "Email": ["smart5-docs"],
            "Detail": ["smart5-docs"],
            "Tooling (Smart5-Skill)": ["Smart5-Skill"],
        }
        for cell, expected in cases.items():
            with self.subTest(cell=cell):
                self.assertEqual(sorted(ws.repos_for(cell)), sorted(expected))

    def test_all_includes_the_ai_repository(self):
        self.assertEqual(
            ws.repos_for("All"),
            ["smart5-backend", "smart5-frontend", "smart5-gateway", AI, "smart5-docs"],
        )

    def test_epic_ledger_maps_ai_and_keeps_the_backend_fallback(self):
        self.assertEqual(verify_task_ledger.map_repo_name("AI"), AI)
        self.assertEqual(verify_task_ledger.map_repo_name("Backend"), "smart5-backend")
        self.assertEqual(verify_task_ledger.map_repo_name("Email"), "smart5-backend")


class TestRiskRules(unittest.TestCase):
    def classify(self, path: str) -> str:
        return cc.classify([Change(AI, path, "M")]).classification

    def test_ai_is_an_application_repository(self):
        self.assertIn(AI, cc.load_rules()["application_repos"])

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

    def test_contract_patterns_name_the_vendored_contract(self):
        self.assertIn("contracts/**", cc._CONTRACT_PATTERNS[AI])
        self.assertIn("contracts/**", cc._CONTRACT_PATTERNS["smart5-backend"])


class TestEpicAudit(unittest.TestCase):
    def test_repository_lists_include_ai(self):
        self.assertIn(AI, resolve_epic_scope.STANDARD_REPOS)
        self.assertIn(AI, ric.MANIFEST_REPOS)

    def test_phase4_has_the_three_uv_gates_for_ai(self):
        gates = [g for g in ric.PHASE4_GATES if g["repo"] == AI]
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
        self.assertEqual(cp.REPO_TASK_TYPE[AI], "ai")


class TestPreflight(tap.PreflightFixture):
    WORK = {AI: {"app/modules/ocr/service.py": "x = 1\n"}}

    def test_ai_task_needs_uv(self):
        self.build(repo_cell="AI", branch_work=self.WORK)
        which = lambda name: None if name == "uv" else f"/usr/bin/{name}"  # noqa: E731
        report = self.run_preflight(which=which)
        self.assertEqual(self.status_of(report, "ENVIRONMENT"), "FAIL")
        self.assertIn("uv", self.message_of(report, "ENVIRONMENT"))

    def test_ai_import_failure_fails_the_environment(self):
        self.build(repo_cell="AI", branch_work=self.WORK)

        def runner(cmd, cwd, timeout):
            return (1, "", "ModuleNotFoundError: No module named 'fastapi'")

        report = self.run_preflight(runner=runner)
        self.assertEqual(self.status_of(report, "ENVIRONMENT"), "FAIL")
        self.assertIn("smart5-AI", self.message_of(report, "ENVIRONMENT"))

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
        self.assertEqual([pf._EVIDENCE_LABELS[label.lower()] for label, _sha in found], ["smart5-backend", AI])


class TestReviewer(unittest.TestCase):
    def test_python_craftsmanship_checks_apply_to_ai(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / AI / "app" / "api" / "x.py"
            target.parent.mkdir(parents=True)
            target.write_text(
                "def f(a: Any) -> Any:\n    return a\n\nasync def g(session):\n    await session.execute(q)\n",
                encoding="utf-8",
            )
            rules = {f["rule"] for f in tr.scan_craftsmanship_violations(root, {AI: ["app/api/x.py"]})}
        self.assertIn("STRICT_TYPING_NO_ANY", rules)
        self.assertIn("BACKEND_LAYERING", rules)


if __name__ == "__main__":
    unittest.main()
