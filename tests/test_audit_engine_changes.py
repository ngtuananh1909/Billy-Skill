"""Tests for the audit engine changes of TASK-E00-013, Task 7.

* the dependency cone and the classification fields in the frozen manifest;
* auto-seeded N/A records for domains the diff does not touch;
* two new validator rules (invalid command record, N/A on an applicable domain without OVERRIDE);
* verdict.json next to every attempt, and one is_preexisting predicate for the verdict engine,
  the report renderer and audit-epic.
"""

import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

REPO_ROOT = Path(__file__).resolve().parents[1]
AUDIT_SCRIPTS = REPO_ROOT / "core-skills" / "audit-task" / "scripts"
EPIC_SCRIPTS = REPO_ROOT / "core-skills" / "audit-epic" / "scripts"
sys.path.insert(0, str(AUDIT_SCRIPTS))
sys.path.insert(0, str(EPIC_SCRIPTS))

import classify_change as cc  # noqa: E402
from derive_verdict import derive_verdict  # noqa: E402
from render_audit_report import render_report  # noqa: E402
from resolve_task_scope import resolve_scope  # noqa: E402
from validate_audit_evidence import ALL_22_DOMAINS, validate_evidence  # noqa: E402
import verify_task_ledger as vtl  # noqa: E402
from workspace_state import Change, is_preexisting  # noqa: E402

BE, FE = "acme-backend", "acme-frontend"
TEST_TEAM_YAML = (
    "project_name: Acme\n"
    "project_slug: acme\n"
    "topology: multi-repo\n"
    "docs_root: acme-docs\n"
    "kb_root: acme-kb\n"
    "repositories:\n"
    "  - name: acme-docs\n    path: acme-docs\n    role: docs\n"
    "  - name: acme-kb\n    path: acme-kb\n    role: kb\n"
    "  - name: acme-backend\n    path: acme-backend\n    role: backend\n"
    "  - name: acme-frontend\n    path: acme-frontend\n    role: frontend\n"
    "  - name: Billy-Skill\n    path: Billy-Skill\n    role: tooling\n"
)


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {result.stderr}")
    return result.stdout.strip()


def make_repo(path: Path, files: dict[str, str]) -> str:
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-b", "main")
    git(path, "config", "user.name", "T")
    git(path, "config", "user.email", "t@t.local")
    write_files(path, files)
    git(path, "add", "-A")
    git(path, "commit", "-m", "base")
    return git(path, "rev-parse", "HEAD")


def write_files(path: Path, files: dict[str, str]) -> None:
    for rel, content in files.items():
        target = path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def commit_branch(path: Path, files: dict[str, str]) -> str:
    git(path, "switch", "-c", "task")
    write_files(path, files)
    git(path, "add", "-A")
    git(path, "commit", "-m", "task work")
    return git(path, "rev-parse", "HEAD")


def full_coverage(overrides: dict | None = None) -> list[dict]:
    records = []
    for domain in ALL_22_DOMAINS:
        record = {"type": "domain_coverage", "domain": domain, "status": "N/A", "applicability_reason": f"AUTO: not touched [{domain[:3].upper()}]", "auto_generated": True}
        if domain == "Requirements, Traceability & KB Drift":
            record = {"type": "domain_coverage", "domain": domain, "status": "COVERED", "evidence_refs": ["acme-backend:app/x.py:1"]}
        record.update((overrides or {}).get(domain, {}))
        records.append(record)
    return records


class TestDependencyCone(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ws = Path(self.tmp.name)
        (self.ws / ".agent").mkdir(parents=True, exist_ok=True)
        (self.ws / ".agent" / "team.yaml").write_text(TEST_TEAM_YAML, encoding="utf-8")
        make_repo(
            self.ws / BE,
            {
                "app/modules/users/service.py": "def f():\n    return 1\n",
                "app/modules/users/other.py": "from app.modules.users.service import f\n",
                "app/modules/cycles/svc.py": "from app.modules.users import service\n",
                "app/modules/users/rel.py": "from .service import f\n",
                "app/modules/users/pkg_rel.py": "from . import service\n",
                "app/unrelated.py": "import os\n",
                "app/modules/users/schemas.py": "class A: ...\n",
                "tests/test_service.py": "from app.modules.users.service import f\n",
                "alembic/versions/0001_base.py": "x = 1\n",
            },
        )
        make_repo(
            self.ws / FE,
            {
                "src/features/auth/auth-api.ts": "export const a = 1;\n",
                "src/features/auth/LoginPage.tsx": "import { a } from './auth-api';\n",
                "src/app/Other.tsx": "import { a } from '../features/auth/auth-api';\n",
                "src/unrelated.tsx": "export const b = 2;\n",
            },
        )

    def cone(self, *specs):
        changes = []
        for spec in specs:
            repo, path, *rest = spec.split(":")
            changes.append(Change(repo, path, rest[0] if rest else "M"))
        return cc.dependency_cone(self.ws, changes)

    def test_python_importers_are_found_in_every_import_style(self):
        cone = self.cone(f"{BE}:app/modules/users/service.py")
        self.assertEqual(
            cone["consumers"],
            [f"{BE}:app/modules/cycles/svc.py", f"{BE}:app/modules/users/other.py", f"{BE}:app/modules/users/pkg_rel.py", f"{BE}:app/modules/users/rel.py"],
        )

    def test_unrelated_files_and_the_changed_file_itself_are_excluded(self):
        cone = self.cone(f"{BE}:app/modules/users/service.py")
        self.assertNotIn(f"{BE}:app/unrelated.py", cone["consumers"])
        self.assertNotIn(f"{BE}:app/modules/users/service.py", cone["consumers"])

    def test_test_importers_go_to_tests_not_consumers(self):
        cone = self.cone(f"{BE}:app/modules/users/service.py")
        self.assertIn(f"{BE}:tests/test_service.py", cone["tests"])
        self.assertNotIn(f"{BE}:tests/test_service.py", cone["consumers"])

    def test_changed_test_files_are_listed_under_tests(self):
        self.assertEqual(self.cone(f"{BE}:tests/test_new.py:A")["tests"], [f"{BE}:tests/test_new.py"])

    def test_typescript_importers_are_found_by_module_stem(self):
        cone = self.cone(f"{FE}:src/features/auth/auth-api.ts")
        self.assertEqual(cone["consumers"], [f"{FE}:src/app/Other.tsx", f"{FE}:src/features/auth/LoginPage.tsx"])

    def test_schemas_migrations_and_contracts_come_from_the_changed_files(self):
        cone = self.cone(f"{BE}:app/modules/users/schemas.py", f"{BE}:alembic/versions/0002_x.py:A", f"{BE}:app/api/v1/endpoints/cycles.py", f"{FE}:src/features/auth/auth-api.ts")
        self.assertEqual(cone["schemas"], [f"{BE}:app/modules/users/schemas.py"])
        self.assertEqual(cone["migrations"], [f"{BE}:alembic/versions/0002_x.py"])
        self.assertIn(f"{BE}:app/api/v1/endpoints/cycles.py", cone["contracts"])
        self.assertIn(f"{FE}:src/features/auth/auth-api.ts", cone["contracts"])

    def test_the_contract_keys_are_all_present_and_callers_stays_empty(self):
        cone = self.cone(f"{BE}:app/unrelated.py")
        self.assertEqual(sorted(cone), ["callers", "consumers", "contracts", "migrations", "schemas", "tests"])
        self.assertEqual(cone["callers"], [])

    def test_a_deleted_module_still_reports_the_files_that_import_it(self):
        cone = self.cone(f"{BE}:app/modules/users/service.py:D")
        self.assertIn(f"{BE}:app/modules/users/other.py", cone["consumers"])

    def test_a_renamed_module_reports_importers_of_its_old_name(self):
        change = Change(BE, "app/modules/users/new_service.py", "R", old_path="app/modules/users/service.py")
        cone = cc.dependency_cone(self.ws, [change])
        self.assertIn(f"{BE}:app/modules/users/other.py", cone["consumers"])

    def test_missing_repository_gives_empty_lists_without_raising(self):
        cone = cc.dependency_cone(self.ws, [Change("acme-missing", "app/x.py", "M")])
        self.assertEqual(cone["consumers"], [])

    def test_result_is_stable_and_json_serialisable(self):
        first = self.cone(f"{BE}:app/modules/users/service.py")
        self.assertEqual(first, self.cone(f"{BE}:app/modules/users/service.py"))
        json.dumps(first)


class ScopeFixture(unittest.TestCase):
    TASK = "TASK-E00-001"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ws = Path(self.tmp.name) / "ws"

    def build(self, repo_cell="Backend", plan_header="MEDIUM", branch_files=None, spec_cell="—", base_files=None) -> Path:
        (self.ws / ".agent").mkdir(parents=True, exist_ok=True)
        (self.ws / ".agent" / "team.yaml").write_text(TEST_TEAM_YAML, encoding="utf-8")
        docs = self.ws / "acme-docs"
        plan = f"---\ntask_id: {self.TASK}\nclassification: {plan_header}\n---\n# plan\n" if plan_header else "# plan\n"
        make_repo(
            docs,
            {
                f"agent-work/plans/{self.TASK}.md": plan,
                "agent-work/TASKS.md": (
                    "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |\n"
                    f"| {self.TASK} | {repo_cell} | Desc | None | {spec_cell} | B | 🧪 IMPLEMENTED_AWAITING_AUDIT | Billy | billy | — | br | — | — | 2026-11-25 |\n"
                ),
                "agent-work/DECISIONS.md": "# DECISIONS\n",
            },
        )
        for name in ("acme-backend", "acme-frontend", "acme-kb", "Billy-Skill"):
            make_repo(self.ws / name, {"README.md": "base\n", **(base_files or {}).get(name, {})})
        if branch_files:
            for name, files in branch_files.items():
                commit_branch(self.ws / name, files)
        return docs


class TestManifestClassification(ScopeFixture):
    def test_manifest_carries_classification_depth_and_postgres_need(self):
        self.build(plan_header="MEDIUM", branch_files={BE: {"alembic/versions/0010_x.py": "x = 1\n"}})
        manifest = resolve_scope(self.ws, self.TASK)
        self.assertEqual(manifest["classification_declared"], "MEDIUM")
        self.assertEqual(manifest["classification_computed"], "CRITICAL")
        self.assertEqual(manifest["classification"], "CRITICAL")
        self.assertEqual(manifest["audit_depth"], "HIGH")
        self.assertTrue(manifest["requires_pg_evidence"])
        self.assertTrue(manifest["risk_signals"])

    def test_declared_class_above_the_computed_one_wins(self):
        self.build(plan_header="HEAVY", branch_files={BE: {"app/modules/cycles/schemas.py": "x = 1\n"}})
        manifest = resolve_scope(self.ws, self.TASK)
        self.assertEqual(manifest["classification_computed"], "MEDIUM")
        self.assertEqual(manifest["classification"], "HEAVY")
        self.assertEqual(manifest["audit_depth"], "HIGH")

    def test_plan_without_a_header_still_gets_a_computed_class(self):
        self.build(plan_header=None, branch_files={BE: {"app/modules/cycles/schemas.py": "x = 1\n"}})
        manifest = resolve_scope(self.ws, self.TASK)
        self.assertEqual(manifest["classification_declared"], "")
        self.assertEqual(manifest["classification"], "MEDIUM")

    def test_manifest_lists_all_22_domains_with_applicability(self):
        self.build(branch_files={BE: {"alembic/versions/0010_x.py": "x = 1\n"}})
        manifest = resolve_scope(self.ws, self.TASK)
        applicability = manifest["domain_applicability"]
        self.assertEqual([d["domain"] for d in applicability], ALL_22_DOMAINS)
        self.assertTrue(next(d for d in applicability if d["domain"] == "Database & Migrations")["applies"])

    def test_manifest_dependency_cone_is_filled_from_the_real_diff(self):
        self.build(
            branch_files={
                BE: {
                    "alembic/versions/0010_x.py": "x = 1\n",
                    "app/modules/cycles/schemas.py": "x = 1\n",
                    "tests/test_x.py": "x = 1\n",
                }
            }
        )
        cone = resolve_scope(self.ws, self.TASK)["dependency_cone"]
        self.assertEqual(cone["migrations"], [f"{BE}:alembic/versions/0010_x.py"])
        self.assertEqual(cone["schemas"], [f"{BE}:app/modules/cycles/schemas.py"])
        self.assertEqual(cone["tests"], [f"{BE}:tests/test_x.py"])

    def test_task_bookkeeping_in_docs_does_not_raise_the_class(self):
        docs = self.build(repo_cell="Primary repo", plan_header="LIGHT")
        git(docs, "switch", "-c", "task")
        write_files(docs, {"agent-work/audits/x/report.md": "r\n", "README.md": "readme\n"})
        git(docs, "add", "-A")
        git(docs, "commit", "-m", "records")
        self.assertEqual(resolve_scope(self.ws, self.TASK)["classification"], "LIGHT")

    def test_existing_manifest_fields_are_unchanged(self):
        self.build(branch_files={BE: {"app/modules/cycles/schemas.py": "x = 1\n"}})
        manifest = resolve_scope(self.ws, self.TASK)
        for key in ["schema_version", "task_id", "spec_id", "spec_sha256", "plan_path", "plan_sha256", "is_eligible", "ineligibility_reasons", "repositories", "changed_files"]:
            self.assertIn(key, manifest)
        self.assertEqual(manifest["schema_version"], 2)


class TestSeedEvidence(ScopeFixture):
    def run_cli(self, seed: Path):
        return subprocess.run(
            [sys.executable, str(AUDIT_SCRIPTS / "resolve_task_scope.py"), "--task-id", self.TASK, "--workspace", str(self.ws), "--seed-evidence", str(seed)],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_seed_file_has_one_auto_na_record_per_untouched_domain(self):
        self.build(branch_files={BE: {"alembic/versions/0010_x.py": "x = 1\n"}})
        seed = Path(self.tmp.name) / "seed.jsonl"
        self.run_cli(seed)
        records = [json.loads(line) for line in seed.read_text(encoding="utf-8").splitlines()]
        applying = {d["domain"] for d in resolve_scope(self.ws, self.TASK)["domain_applicability"] if d["applies"]}
        self.assertEqual({r["domain"] for r in records}, set(ALL_22_DOMAINS) - applying)
        for record in records:
            self.assertEqual(record["type"], "domain_coverage")
            self.assertEqual(record["status"], "N/A")
            self.assertTrue(record["auto_generated"])
            self.assertTrue(record["applicability_reason"].startswith("AUTO: "))

    def test_applying_domains_are_left_for_the_auditor(self):
        self.build(branch_files={BE: {"alembic/versions/0010_x.py": "x = 1\n"}})
        seed = Path(self.tmp.name) / "seed.jsonl"
        self.run_cli(seed)
        domains = {json.loads(line)["domain"] for line in seed.read_text(encoding="utf-8").splitlines()}
        self.assertNotIn("Database & Migrations", domains)
        self.assertNotIn("Requirements, Traceability & KB Drift", domains)

    def test_seed_plus_auditor_records_validate(self):
        self.build(branch_files={BE: {"alembic/versions/0010_x.py": "x = 1\n"}})
        seed = Path(self.tmp.name) / "seed.jsonl"
        self.run_cli(seed)
        manifest = resolve_scope(self.ws, self.TASK)
        records = [json.loads(line) for line in seed.read_text(encoding="utf-8").splitlines()]
        for domain in (d["domain"] for d in manifest["domain_applicability"] if d["applies"]):
            records.append({"type": "domain_coverage", "domain": domain, "status": "COVERED", "evidence_refs": ["acme-backend:alembic/versions/0010_x.py:1"]})
        manifest["repositories"] = {name: info for name, info in manifest["repositories"].items() if name != "acme-docs"} or manifest["repositories"]
        ok, errors = validate_evidence(manifest, records, [])
        self.assertTrue(ok, errors)

    def test_seeding_works_even_when_the_task_is_not_eligible(self):
        docs = self.build(branch_files={BE: {"alembic/versions/0010_x.py": "x = 1\n"}})
        tasks = docs / "agent-work" / "TASKS.md"
        tasks.write_text(tasks.read_text(encoding="utf-8").replace("🧪 IMPLEMENTED_AWAITING_AUDIT", "🔄 IN_PROGRESS"), encoding="utf-8")
        git(docs, "add", "-A")
        git(docs, "commit", "-m", "status")
        seed = Path(self.tmp.name) / "seed.jsonl"
        result = self.run_cli(seed)
        self.assertEqual(result.returncode, 1)
        self.assertTrue(seed.is_file())


class TestValidatorRules(unittest.TestCase):
    def manifest(self, applies=("Database & Migrations",)):
        return {
            "schema_version": 2,
            "task_id": "TASK-E00-001",
            "is_eligible": True,
            "repositories": {BE: {"target_sha": "abc1234567890def", "dirty": False}},
            "domain_applicability": [{"domain": d, "applies": d in applies, "reason": "x"} for d in ALL_22_DOMAINS],
        }

    def records(self, **overrides):
        base = full_coverage({d: {"status": "COVERED", "evidence_refs": ["acme-backend:alembic/versions/x.py:1"], "applicability_reason": ""} for d in ["Database & Migrations"]})
        for record in base:
            record.update(overrides.get(record["domain"], {}))
        return base

    def test_applicable_domain_marked_na_without_override_is_rejected(self):
        records = self.records(**{"Database & Migrations": {"status": "N/A", "applicability_reason": "Not relevant to this task"}})
        ok, errors = validate_evidence(self.manifest(), records, [])
        self.assertFalse(ok)
        self.assertTrue(any(e.startswith("UNJUSTIFIED_NA_FOR_APPLICABLE_DOMAIN") and "Database & Migrations" in e for e in errors), errors)

    def test_the_override_prefix_makes_it_acceptable(self):
        records = self.records(**{"Database & Migrations": {"status": "N/A", "applicability_reason": "OVERRIDE: the migration only renames a comment"}})
        ok, errors = validate_evidence(self.manifest(), records, [])
        self.assertTrue(ok, errors)

    def test_an_empty_override_is_still_unjustified(self):
        records = self.records(**{"Database & Migrations": {"status": "N/A", "applicability_reason": "OVERRIDE:   "}})
        self.assertFalse(validate_evidence(self.manifest(), records, [])[0])

    def test_auto_na_on_an_untouched_domain_is_accepted(self):
        self.assertTrue(validate_evidence(self.manifest(), self.records(), [])[0])

    def test_manifest_without_applicability_keeps_the_old_behaviour(self):
        manifest = self.manifest()
        del manifest["domain_applicability"]
        records = self.records(**{"Database & Migrations": {"status": "N/A", "applicability_reason": "Not relevant"}})
        self.assertTrue(validate_evidence(manifest, records, [])[0])

    def command(self, **fields):
        record = {"type": "command_evidence", "command_id": "CMD-1", "repository": BE, "command": "uv run pytest", "exit_code": 0, "commit_sha": "abc1234567890def"}
        record.update(fields)
        return record

    def test_valid_command_record_passes(self):
        self.assertTrue(validate_evidence(self.manifest(), self.records() + [self.command()], [])[0])

    def test_empty_command_is_invalid(self):
        for value in ["", "   "]:
            with self.subTest(command=value):
                ok, errors = validate_evidence(self.manifest(), self.records() + [self.command(command=value)], [])
                self.assertFalse(ok)
                self.assertTrue(any(e.startswith("INVALID_COMMAND_RECORD") for e in errors), errors)

    def test_unknown_sha_is_invalid(self):
        ok, errors = validate_evidence(self.manifest(), self.records() + [self.command(commit_sha="UNKNOWN_SHA")], [])
        self.assertFalse(ok)
        self.assertTrue(any(e.startswith("INVALID_COMMAND_RECORD") and "UNKNOWN_SHA" in e for e in errors), errors)

    def test_sha_that_matches_no_target_is_invalid_and_a_short_prefix_is_fine(self):
        bad = validate_evidence(self.manifest(), self.records() + [self.command(commit_sha="ffff000")], [])
        self.assertFalse(bad[0])
        self.assertTrue(any(e.startswith("INVALID_COMMAND_RECORD") for e in bad[1]))
        self.assertTrue(validate_evidence(self.manifest(), self.records() + [self.command(commit_sha="abc1234")], [])[0])

    def test_record_without_a_sha_is_invalid(self):
        record = self.command()
        del record["commit_sha"]
        ok, errors = validate_evidence(self.manifest(), self.records() + [record], [])
        self.assertFalse(ok)
        self.assertTrue(any(e.startswith("INVALID_COMMAND_RECORD") and "no commit_sha" in e for e in errors), errors)

    def test_a_record_with_an_unknown_type_is_rejected(self):
        ok, errors = validate_evidence(self.manifest(), self.records() + [{"type": "command", "command_id": "C", "exit_code": 1}], [])
        self.assertFalse(ok)
        self.assertTrue(any(e.startswith("UNKNOWN_EVIDENCE_TYPE") for e in errors), errors)

    def test_a_record_without_a_type_is_rejected(self):
        ok, errors = validate_evidence(self.manifest(), self.records() + [{"command_id": "C"}], [])
        self.assertFalse(ok)
        self.assertTrue(any(e.startswith("UNKNOWN_EVIDENCE_TYPE") for e in errors), errors)


class RunnerFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ws = Path(self.tmp.name)
        self.audits = self.ws / "audits"

    def write(self, manifest, records, findings=None):
        (self.ws / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        (self.ws / "evidence.jsonl").write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
        if findings is not None:
            (self.ws / "findings.json").write_text(json.dumps(findings), encoding="utf-8")

    def manifest(self, **extra):
        manifest = {
            "schema_version": 2,
            "task_id": "TASK-TEST-009",
            "is_eligible": True,
            "classification": "HEAVY",
            "audit_depth": "HIGH",
            "repositories": {BE: {"path": "../acme-backend", "target_sha": "fedcba987654", "dirty": False}},
            "domain_applicability": [{"domain": d, "applies": d == "Requirements, Traceability & KB Drift", "reason": "x"} for d in ALL_22_DOMAINS],
        }
        manifest.update(extra)
        return manifest

    def run_runner(self, with_findings=False, extra=()):
        args = [
            sys.executable, str(AUDIT_SCRIPTS / "audit_runner.py"),
            "--task-id", "TASK-TEST-009", "--commit-sha", "fedcba987654", "--audits-dir", str(self.audits),
            "--manifest-file", str(self.ws / "manifest.json"), "--evidence-file", str(self.ws / "evidence.jsonl"),
        ]
        if with_findings:
            args += ["--findings-file", str(self.ws / "findings.json")]
        return subprocess.run([*args, *extra], capture_output=True, text=True, check=False)


class TestVerdictJson(RunnerFixture):
    def test_every_attempt_gets_a_verdict_json(self):
        self.write(self.manifest(), full_coverage())
        result = self.run_runner()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        verdict = json.loads((self.audits / "TASK-TEST-009" / "attempt-001" / "verdict.json").read_text(encoding="utf-8"))
        self.assertEqual(verdict["verdict"], "PASS")
        self.assertEqual(verdict["resulting_status"], "READY_TO_PUBLISH")
        self.assertEqual(verdict["classification"], "HEAVY")
        self.assertEqual(verdict["audit_depth"], "HIGH")
        self.assertEqual(verdict["attempt"], 1)
        self.assertEqual(verdict["task_id"], "TASK-TEST-009")
        self.assertEqual(verdict["validator_errors"], [])
        self.assertIn("p0", verdict["statistics"])
        self.assertEqual(verdict["preflight"], "SKIPPED_NO_WORKSPACE")

    def test_an_audit_fail_is_recorded_with_its_statistics(self):
        self.write(self.manifest(), full_coverage(), [{"id": "F-1", "severity": "P1", "domain": "Authorization & RBAC", "description": "x"}])
        result = self.run_runner(with_findings=True)
        self.assertEqual(result.returncode, 1)
        verdict = json.loads((self.audits / "TASK-TEST-009" / "attempt-001" / "verdict.json").read_text(encoding="utf-8"))
        self.assertEqual(verdict["verdict"], "AUDIT_FAIL")
        self.assertEqual(verdict["statistics"]["p1"], 1)

    def test_a_pre_existing_p2_leaves_the_verdict_passing_and_is_counted(self):
        finding = {"id": "PRE-1", "severity": "P2", "domain": "CI & Supply Chain", "description": "old", "is_preexisting": True, "scope_classification": "PRE_EXISTING_OUT_OF_SCOPE"}
        self.write(self.manifest(), full_coverage(), [finding])
        self.assertEqual(self.run_runner(with_findings=True).returncode, 0)
        verdict = json.loads((self.audits / "TASK-TEST-009" / "attempt-001" / "verdict.json").read_text(encoding="utf-8"))
        self.assertEqual(verdict["verdict"], "PASS")
        self.assertEqual(verdict["statistics"]["preexisting"], 1)

    def test_existing_result_fields_are_kept(self):
        self.write(self.manifest(), full_coverage())
        data = json.loads(self.run_runner().stdout)
        for key in ["task_id", "attempt", "verdict", "next_status", "attempt_dir", "report_path", "statistics", "validation_passed"]:
            self.assertIn(key, data)


class TestRunnerAborts(RunnerFixture):
    def test_invalid_command_record_exits_two_and_writes_nothing(self):
        record = {"type": "command_evidence", "command_id": "C", "repository": BE, "command": "", "exit_code": 1, "commit_sha": "UNKNOWN_SHA"}
        self.write(self.manifest(), full_coverage() + [record])
        result = self.run_runner()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("INVALID_COMMAND_RECORD", result.stderr)
        self.assertFalse((self.audits / "TASK-TEST-009").exists())

    def test_na_on_an_applicable_domain_exits_two_and_writes_nothing(self):
        records = full_coverage({"Requirements, Traceability & KB Drift": {"status": "N/A", "applicability_reason": "skipped", "evidence_refs": []}})
        self.write(self.manifest(), records)
        result = self.run_runner()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("UNJUSTIFIED_NA_FOR_APPLICABLE_DOMAIN", result.stderr)
        self.assertFalse((self.audits / "TASK-TEST-009").exists())

    def test_the_override_prefix_lets_the_runner_proceed(self):
        records = full_coverage({"Requirements, Traceability & KB Drift": {"status": "N/A", "applicability_reason": "OVERRIDE: docs-only change", "evidence_refs": []}})
        self.write(self.manifest(), records)
        self.assertEqual(self.run_runner().returncode, 0)

    def test_a_truncated_evidence_line_exits_two_instead_of_being_dropped(self):
        failing = {"type": "command_evidence", "command_id": "C", "repository": BE, "command": "pytest", "exit_code": 1, "commit_sha": "fedcba987654"}
        self.write(self.manifest(), full_coverage())
        with open(self.ws / "evidence.jsonl", "a", encoding="utf-8") as handle:
            handle.write(json.dumps(failing)[:-12] + "\n")
        result = self.run_runner()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("INVALID_EVIDENCE_LINE", result.stderr)
        self.assertFalse((self.audits / "TASK-TEST-009").exists())

    def test_a_record_with_an_unknown_type_exits_two(self):
        self.write(self.manifest(), full_coverage() + [{"type": "command", "command_id": "C", "exit_code": 1}])
        result = self.run_runner()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("UNKNOWN_EVIDENCE_TYPE", result.stderr)

    def test_a_blocker_record_is_written_even_when_a_command_record_is_unusable(self):
        record = {"type": "command_evidence", "command_id": "C", "repository": BE, "command": "git status", "exit_code": 128, "commit_sha": "UNKNOWN_SHA"}
        self.write(self.manifest(), full_coverage() + [record])
        result = self.run_runner(extra=["--blocked", "git cannot read the repository"])
        self.assertNotEqual(result.returncode, 2, result.stdout + result.stderr)
        verdict = json.loads((self.audits / "TASK-TEST-009" / "attempt-001" / "verdict.json").read_text(encoding="utf-8"))
        self.assertEqual(verdict["verdict"], "BLOCKED")
        self.assertTrue(any(e.startswith("INVALID_COMMAND_RECORD") for e in verdict["validator_errors"]))

    def test_other_validation_errors_still_produce_an_attempt(self):
        records = [r for r in full_coverage() if r["domain"] != "Backup & Recovery"]
        self.write(self.manifest(), records)
        self.run_runner()
        verdict = json.loads((self.audits / "TASK-TEST-009" / "attempt-001" / "verdict.json").read_text(encoding="utf-8"))
        self.assertEqual(verdict["verdict"], "BLOCKED")
        self.assertTrue(any("MISSING_DOMAIN" in e for e in verdict["validator_errors"]))


class TestOnePredicate(unittest.TestCase):
    CASES = [
        ({}, False),
        ({"is_preexisting": True}, True),
        ({"scope_classification": "PRE_EXISTING_OUT_OF_SCOPE"}, True),
        ({"is_preexisting": True, "scope_classification": "PRE_EXISTING_OUT_OF_SCOPE"}, True),
        ({"is_preexisting": False, "scope_classification": "INTRODUCED_BY_TASK"}, False),
        ({"scope_classification": "EXPOSED_BY_TASK"}, False),
        ({"scope_classification": "IN_RANGE"}, False),
        ({"is_preexisting": True, "scope_classification": "REQUIRED_DEPENDENCY"}, False),
        ({"scope_classification": "REQUIRED_DEPENDENCY"}, False),
        ({"is_preexisting": True, "scope_classification": "INTRODUCED_BY_TASK"}, False),
        ({"is_preexisting": True, "scope_classification": "EXPOSED_BY_TASK"}, False),
        ({"is_preexisting": "false"}, False),
        ({"scope_classification": " required_dependency ", "is_preexisting": True}, False),
        ({"scope_classification": "PRE_EXISTING_GOVERNANCE", "is_preexisting": True}, True),
        ({"scope_classification": "IN_RANGE_NONBLOCKING"}, False),
        ({"scope_classification": "WHATEVER", "is_preexisting": "yes"}, False),
    ]

    def test_audit_epic_uses_the_same_answers_as_the_shared_predicate(self):
        for finding, expected in self.CASES:
            with self.subTest(finding=finding):
                self.assertEqual(is_preexisting(finding), expected)
                self.assertEqual(vtl.is_preexisting_finding(finding), expected)

    def test_verdict_engine_follows_the_predicate(self):
        manifest = {"is_eligible": True, "repositories": {}}
        for finding, expected in self.CASES:
            with self.subTest(finding=finding):
                verdict, _status, stats = derive_verdict(manifest, [], [{"severity": "P2", "id": "F", **finding}])
                self.assertEqual(verdict, "PASS" if expected else "AUDIT_FAIL")
                self.assertEqual(stats["preexisting"], 1 if expected else 0)

    def render(self, findings):
        return render_report("TASK-E00-001", 1, "PASS", "READY_TO_PUBLISH", {"repositories": {}}, full_coverage(), findings)

    def test_renderer_counts_follow_the_predicate(self):
        report = self.render([{"id": "PRE-1", "severity": "P2", "domain": "x", "description": "old", "scope_classification": "PRE_EXISTING_OUT_OF_SCOPE"}])
        self.assertIn("**P2 (Medium)**: 0", report)
        self.assertIn("**Pre-existing / Out-of-Scope Findings**: 1", report)

    def test_a_required_dependency_finding_is_a_task_finding_in_the_report(self):
        report = self.render([{"id": "REQ-1", "severity": "P1", "domain": "Security", "description": "dep", "is_preexisting": True, "scope_classification": "REQUIRED_DEPENDENCY"}])
        self.assertIn("**P1 (High)**: 1", report)
        row = next(line for line in report.splitlines() if "REQ-1" in line)
        self.assertIn("BLOCKS", row)
        self.assertIn("**Pre-existing / Out-of-Scope Findings**: 0", report)


class EpicFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.audits = Path(self.tmp.name) / "audits"

    def attempt(self, findings=None, verdict_json=None, task="TASK-E03-007", number=1, raw_verdict=None):
        directory = self.audits / task / f"attempt-{number:03d}"
        directory.mkdir(parents=True)
        (directory / "manifest.json").write_text(json.dumps({"schema_version": 2, "repositories": {BE: {"target_sha": "abc1234"}}}), encoding="utf-8")
        (directory / "evidence.jsonl").write_text("{}\n", encoding="utf-8")
        (directory / "report.md").write_text("# r\n", encoding="utf-8")
        (directory / "findings.json").write_text(json.dumps(findings or []), encoding="utf-8")
        if verdict_json is not None:
            (directory / "verdict.json").write_text(json.dumps(verdict_json), encoding="utf-8")
        if raw_verdict is not None:
            (directory / "verdict.json").write_text(raw_verdict, encoding="utf-8")
        return task

    def inspect(self, task):
        return vtl.inspect_task_audit(self.audits, task)


class TestEpicReadsTheSameVerdict(EpicFixture):
    PRE = {"id": "PRE-1", "severity": "P2", "is_preexisting": True, "scope_classification": "PRE_EXISTING_OUT_OF_SCOPE"}
    INTRODUCED = {"id": "F-1", "severity": "P2", "scope_classification": "INTRODUCED_BY_TASK"}

    def test_only_pre_existing_p2_findings_give_pass_with_warnings(self):
        info = self.inspect(self.attempt([self.PRE]))
        self.assertEqual(info["audit_verdict"], "PASS_WITH_WARNINGS")
        self.assertEqual(info["audit_status"], "VALID_V2")

    def test_an_introduced_p2_gives_audit_fail(self):
        self.assertEqual(self.inspect(self.attempt([self.INTRODUCED]))["audit_verdict"], "AUDIT_FAIL")

    def test_no_findings_gives_pass(self):
        self.assertEqual(self.inspect(self.attempt([]))["audit_verdict"], "PASS")

    def test_verdict_json_is_preferred_over_the_findings(self):
        task = self.attempt([self.INTRODUCED], {"verdict": "PASS_WITH_WARNINGS"})
        self.assertEqual(self.inspect(task)["audit_verdict"], "PASS_WITH_WARNINGS")

    def test_a_failed_command_with_no_findings_is_audit_fail_via_verdict_json(self):
        """Without verdict.json the old derivation said PASS for an attempt whose gate command failed."""
        task = self.attempt([], {"verdict": "AUDIT_FAIL"})
        self.assertEqual(self.inspect(task)["audit_verdict"], "AUDIT_FAIL")

    def test_a_malformed_or_unknown_verdict_json_fails_closed(self):
        for raw in ["{broken", json.dumps({"verdict": "MAYBE"}), json.dumps(["x"]), json.dumps({})]:
            with self.subTest(raw=raw):
                with tempfile.TemporaryDirectory() as tmp:
                    self.audits = Path(tmp) / "audits"
                    task = self.attempt([self.PRE], raw_verdict=raw)
                    self.assertEqual(self.inspect(task)["audit_verdict"], "INVALID_STATE")

    def test_an_attempt_with_unreadable_findings_and_no_verdict_json_fails_closed(self):
        task = self.attempt([self.INTRODUCED])
        (self.audits / task / "attempt-001" / "findings.json").write_text("{broken", encoding="utf-8")
        self.assertEqual(self.inspect(task)["audit_verdict"], "INVALID_STATE")

    def test_the_latest_attempt_is_the_one_read(self):
        self.attempt([self.INTRODUCED], number=1)
        self.attempt([self.PRE], number=2)
        info = self.inspect("TASK-E03-007")
        self.assertEqual((info["audit_attempt"], info["audit_verdict"]), (2, "PASS_WITH_WARNINGS"))

    def test_legacy_markdown_attempts_are_still_legacy(self):
        directory = self.audits / "TASK-E01-001"
        directory.mkdir(parents=True)
        (directory / "attempt-001.md").write_text("# old\n", encoding="utf-8")
        self.assertEqual(self.inspect("TASK-E01-001")["audit_status"], "LEGACY_V1")

    def test_every_real_status_word_from_the_runner_is_accepted(self):
        for verdict in ["PASS", "PASS_WITH_WARNINGS", "AUDIT_FAIL", "BLOCKED", "INVALID_STATE", "STALE"]:
            with self.subTest(verdict=verdict):
                with tempfile.TemporaryDirectory() as tmp:
                    self.audits = Path(tmp) / "audits"
                    task = self.attempt([], {"verdict": verdict})
                    self.assertEqual(self.inspect(task)["audit_verdict"], verdict)



class TestScopeFixes(ScopeFixture):
    def test_an_unreadable_diff_makes_the_manifest_ineligible_and_never_light(self):
        self.build(plan_header="LIGHT", branch_files={BE: {"alembic/versions/0010_x.py": "x = 1\n"}})
        git(self.ws / BE, "branch", "-m", "main", "trunk")
        manifest = resolve_scope(self.ws, self.TASK)
        self.assertFalse(manifest["is_eligible"])
        self.assertTrue(any("cannot be read" in reason for reason in manifest["ineligibility_reasons"]), manifest["ineligibility_reasons"])
        self.assertEqual(manifest["classification"], "HEAVY")
        self.assertEqual(manifest["audit_depth"], "HIGH")
        self.assertTrue(manifest["classification_warnings"])
        self.assertTrue(all(item["applies"] for item in manifest["domain_applicability"]))

    def test_an_importer_of_a_changed_file_makes_the_domain_apply_in_the_manifest(self):
        self.build(
            base_files={BE: {"app/api/v1/endpoints/cycles.py": "from app.modules.cycles.service import run\n", "app/modules/cycles/service.py": "def run():\n    pass\n"}},
            branch_files={BE: {"app/modules/cycles/service.py": "def run():\n    return 1\n"}},
        )
        manifest = resolve_scope(self.ws, self.TASK)
        api = next(d for d in manifest["domain_applicability"] if d["domain"] == "API & Contract Compatibility")
        self.assertTrue(api["applies"], api)
        self.assertIn("imports a changed file", api["reason"])


class TestSeedIsNeverDestructive(ScopeFixture):
    def run_cli(self, seed: Path):
        return subprocess.run(
            [sys.executable, str(AUDIT_SCRIPTS / "resolve_task_scope.py"), "--task-id", self.TASK, "--workspace", str(self.ws), "--seed-evidence", str(seed)],
            capture_output=True, text=True, check=False,
        )

    def test_an_existing_evidence_file_is_not_truncated(self):
        self.build(branch_files={BE: {"alembic/versions/0010_x.py": "x = 1\n"}})
        seed = Path(self.tmp.name) / "evidence.jsonl"
        self.assertIn(self.run_cli(seed).returncode, (0, 1))
        with open(seed, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"type": "command_evidence", "command_id": "C1", "command": "pytest", "exit_code": 0}) + "\n")
        before = seed.read_text(encoding="utf-8")
        result = self.run_cli(seed)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("refusing to overwrite", result.stderr)
        self.assertEqual(seed.read_text(encoding="utf-8"), before)

    def test_an_empty_existing_file_may_be_seeded(self):
        self.build(branch_files={BE: {"alembic/versions/0010_x.py": "x = 1\n"}})
        seed = Path(self.tmp.name) / "evidence.jsonl"
        seed.write_text("", encoding="utf-8")
        self.assertIn(self.run_cli(seed).returncode, (0, 1))
        self.assertGreater(len(seed.read_text(encoding="utf-8").splitlines()), 0)


class LedgerFixture(unittest.TestCase):
    TASK = "TASK-E00-012"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ws = Path(self.tmp.name)
        (self.ws / ".agent").mkdir(parents=True, exist_ok=True)
        (self.ws / ".agent" / "team.yaml").write_text(TEST_TEAM_YAML, encoding="utf-8")
        self.docs = self.ws / "acme-docs"
        (self.docs / "agent-work" / "audits").mkdir(parents=True)

    def ledger_row(self, repo_cell, status="✅ DONE", evidence="—"):
        (self.docs / "agent-work" / "TASKS.md").write_text(
            "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
            f"| {self.TASK} | {repo_cell} | Desc | None | — | B | {status} | Billy | billy | — | br | PASS | {evidence} | 2026-11-25 |\n",
            encoding="utf-8",
        )

    def audit(self, manifest_repos, verdict="PASS", preflight=None):
        directory = self.docs / "agent-work" / "audits" / self.TASK / "attempt-001"
        directory.mkdir(parents=True)
        (directory / "manifest.json").write_text(json.dumps({"schema_version": 2, "repositories": manifest_repos}), encoding="utf-8")
        (directory / "evidence.jsonl").write_text("{}\n", encoding="utf-8")
        (directory / "report.md").write_text("# r\n", encoding="utf-8")
        (directory / "findings.json").write_text("[]", encoding="utf-8")
        record = {"verdict": verdict}
        if preflight:
            record["preflight"] = preflight
        (directory / "verdict.json").write_text(json.dumps(record), encoding="utf-8")

    def ledger(self):
        return vtl.verify_task_ledger(self.ws, {"epic_id": "E00", "task_ids": [self.TASK]})["tasks"][0]


class TestLedgerRepository(LedgerFixture):
    def test_a_tooling_task_is_checked_in_the_skill_repository_not_the_backend(self):
        sha = make_repo(self.ws / "Billy-Skill", {"README.md": "x\n"})
        docs_sha = make_repo(self.docs, {"README.md": "docs\n"})
        self.ledger_row("Tooling (Billy-Skill)")
        self.audit({"Billy-Skill": {"target_sha": sha}, "acme-docs": {"target_sha": docs_sha}})
        self.assertTrue(self.ledger()["commit_in_target_history"])

    def test_the_sha_is_checked_in_the_repository_the_audit_manifest_names(self):
        sha = make_repo(self.ws / "acme-kb", {"README.md": "x\n"})
        self.ledger_row("KB (acme-kb)")
        self.audit({"acme-kb": {"target_sha": sha}})
        self.assertTrue(self.ledger()["commit_in_target_history"])

    def test_an_evidence_sha_without_an_audit_is_resolved_through_the_ledger_cell(self):
        sha = make_repo(self.ws / "Billy-Skill", {"README.md": "x\n"})
        self.ledger_row("Tooling (Billy-Skill)", status="🚀 READY_TO_PUBLISH", evidence=f"skill={sha[:7]}")
        self.assertTrue(self.ledger()["commit_in_target_history"])


class TestLedgerVerdictCounts(LedgerFixture):
    def completed(self, verdict):
        sha = make_repo(self.ws / "acme-backend", {"README.md": "x\n"})
        self.ledger_row("Backend")
        self.audit({"acme-backend": {"target_sha": sha}}, verdict=verdict)
        return vtl.verify_task_ledger(self.ws, {"epic_id": "E00", "task_ids": [self.TASK]})["tasks_summary"]["completed"]

    def test_a_done_task_whose_latest_attempt_failed_is_not_completed(self):
        for verdict in ("AUDIT_FAIL", "BLOCKED", "INVALID_STATE", "STALE"):
            with self.subTest(verdict=verdict):
                self.tearDown_ws()
                self.assertEqual(self.completed(verdict), 0)

    def test_a_passing_attempt_counts(self):
        self.assertEqual(self.completed("PASS_WITH_WARNINGS"), 1)

    def test_an_attempt_that_skipped_the_preflight_does_not_count(self):
        sha = make_repo(self.ws / "acme-backend", {"README.md": "x\n"})
        self.ledger_row("Backend")
        self.audit({"acme-backend": {"target_sha": sha}}, verdict="PASS", preflight="SKIPPED_NO_WORKSPACE")
        summary = vtl.verify_task_ledger(self.ws, {"epic_id": "E00", "task_ids": [self.TASK]})["tasks_summary"]
        self.assertEqual((summary["completed"], summary["incomplete"]), (0, 1))

    def test_an_attempt_that_passed_the_preflight_counts(self):
        sha = make_repo(self.ws / "acme-backend", {"README.md": "x\n"})
        self.ledger_row("Backend")
        self.audit({"acme-backend": {"target_sha": sha}}, verdict="PASS", preflight="PASS")
        self.assertEqual(vtl.verify_task_ledger(self.ws, {"epic_id": "E00", "task_ids": [self.TASK]})["tasks_summary"]["completed"], 1)

    def tearDown_ws(self):
        import shutil

        shutil.rmtree(self.ws / "acme-backend", ignore_errors=True)
        shutil.rmtree(self.docs / "agent-work" / "audits" / self.TASK, ignore_errors=True)


class TestRunnerAbortsForRecordedBlockersOnly(RunnerFixture):
    def test_a_fault_that_validation_turns_into_a_blocker_still_aborts(self):
        """22 records of an unknown type also make every domain MISSING; that is not a blocker the auditor recorded."""
        records = [{"type": "coverage", "domain": domain, "status": "N/A"} for domain in ALL_22_DOMAINS]
        self.write(self.manifest(), records)
        result = self.run_runner()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertFalse((self.audits / "TASK-TEST-009").exists())

    def test_a_truncated_domain_line_aborts_instead_of_recording_a_blocked_attempt(self):
        self.write(self.manifest(), full_coverage())
        lines = (self.ws / "evidence.jsonl").read_text(encoding="utf-8").splitlines()
        lines[3] = lines[3][:-9]
        (self.ws / "evidence.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        result = self.run_runner()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("INVALID_EVIDENCE_LINE", result.stderr)
        self.assertFalse((self.audits / "TASK-TEST-009").exists())

    def test_note_records_are_accepted_and_carry_no_weight(self):
        notes = [
            {"type": "environment_constraint", "detail": "no PostgreSQL in the sandbox"},
            {"type": "note", "detail": "free text"},
        ]
        self.write(self.manifest(), full_coverage() + notes)
        result = self.run_runner()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_accepted_undeclared_paths_default_to_an_empty_list_in_verdict_json(self):
        self.write(self.manifest(), full_coverage())
        self.run_runner()
        verdict = json.loads((self.audits / "TASK-TEST-009" / "attempt-001" / "verdict.json").read_text(encoding="utf-8"))
        self.assertEqual(verdict["accepted_undeclared"], [])


class TestStandaloneCommandsFailClosed(RunnerFixture):
    """SKILL.md Phase 7 tells the auditor to run these three before the runner; they must not say PASS for a bad file."""

    def corrupt(self):
        self.write(self.manifest(), full_coverage())
        with open(self.ws / "evidence.jsonl", "a", encoding="utf-8") as handle:
            handle.write('{"type": "command_evidence", "command_id": "C", "exit_code": 1, "command": "pytest"\n')

    def run_script(self, name, *args):
        return subprocess.run([sys.executable, str(AUDIT_SCRIPTS / name), *args], capture_output=True, text=True, check=False)

    def test_the_validator_rejects_a_truncated_line(self):
        self.corrupt()
        result = self.run_script("validate_audit_evidence.py", "--manifest", str(self.ws / "manifest.json"), "--evidence", str(self.ws / "evidence.jsonl"))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("INVALID_EVIDENCE_LINE", result.stdout)
        self.assertNotIn("PASSED", result.stdout)

    def test_the_verdict_command_refuses_to_derive_a_verdict(self):
        self.corrupt()
        result = self.run_script("derive_verdict.py", "--manifest", str(self.ws / "manifest.json"), "--evidence", str(self.ws / "evidence.jsonl"))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("INVALID_EVIDENCE_LINE", result.stderr)
        self.assertNotIn('"verdict"', result.stdout)

    def test_the_report_command_refuses_to_render(self):
        self.corrupt()
        output = self.ws / "report.md"
        result = self.run_script(
            "render_audit_report.py", "--task-id", "TASK-TEST-009", "--manifest", str(self.ws / "manifest.json"),
            "--evidence", str(self.ws / "evidence.jsonl"), "--output", str(output),
        )
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertFalse(output.exists())


class TestLedgerExplainsIncompleteTasks(LedgerFixture):
    def reason(self, **audit_kwargs):
        sha = make_repo(self.ws / "acme-backend", {"README.md": "x\n"})
        self.ledger_row("Backend")
        self.audit({"acme-backend": {"target_sha": sha}}, **audit_kwargs)
        return self.ledger()

    def test_a_failed_latest_attempt_is_named(self):
        task = self.reason(verdict="AUDIT_FAIL")
        self.assertIn("AUDIT_FAIL", task["incomplete_reason"])
        self.assertIn("attempt 1", task["incomplete_reason"])

    def test_a_skipped_preflight_is_named_and_shown(self):
        task = self.reason(verdict="PASS", preflight="SKIPPED_NO_WORKSPACE")
        self.assertIn("--workspace", task["incomplete_reason"])
        self.assertEqual(task["preflight"], "SKIPPED_NO_WORKSPACE")

    def test_a_completed_task_has_no_reason(self):
        self.assertEqual(self.reason(verdict="PASS", preflight="PASS")["incomplete_reason"], "")


class TestRound3Fixes(RunnerFixture):
    def test_a_gate_integrity_blocker_note_blocks_the_verdict(self):
        """A note that says a gate could not run must not end in READY_TO_PUBLISH."""
        self.write(self.manifest(), full_coverage() + [{"type": "gate_integrity_blocker", "detail": "ruff is not installed"}])
        result = self.run_runner()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        verdict = json.loads((self.audits / "TASK-TEST-009" / "attempt-001" / "verdict.json").read_text(encoding="utf-8"))
        self.assertEqual(verdict["verdict"], "BLOCKED")

    def test_an_unhashable_record_type_is_reported_not_a_traceback(self):
        for bad in ({"type": ["x"]}, {"type": {}}):
            with self.subTest(record=bad):
                ok, errors = validate_evidence({"task_id": "TASK-TEST-009", "repositories": {BE: {"target_sha": "abc1234"}}}, [bad], [])
                self.assertFalse(ok)
                self.assertTrue(any(e.startswith("UNKNOWN_EVIDENCE_TYPE") for e in errors), errors)

    def test_agreed_paths_are_recorded_only_when_the_preflight_evaluated_them(self):
        import audit_runner
        from audit_preflight import PreflightReport

        self.write(self.manifest(), full_coverage())
        argv = [
            "audit_runner.py", "--task-id", "TASK-TEST-009", "--commit-sha", "fedcba987654", "--audits-dir", str(self.audits),
            "--manifest-file", str(self.ws / "manifest.json"), "--evidence-file", str(self.ws / "evidence.jsonl"),
            "--workspace", str(self.ws), "--accept-undeclared", "acme-backend:app/zzz/x.py",
        ]
        passing = PreflightReport("TASK-TEST-009")
        with unittest.mock.patch.object(audit_runner, "run_preflight", return_value=passing) as preflight, \
                unittest.mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
            audit_runner.main()
        self.assertEqual(preflight.call_args.kwargs["accept_undeclared"], ["acme-backend:app/zzz/x.py"])
        verdict = json.loads((self.audits / "TASK-TEST-009" / "attempt-001" / "verdict.json").read_text(encoding="utf-8"))
        self.assertEqual(verdict["preflight"], "PASS")
        self.assertEqual(verdict["accepted_undeclared"], ["acme-backend:app/zzz/x.py"])

    def test_agreed_paths_are_not_recorded_when_the_preflight_was_skipped(self):
        self.write(self.manifest(), full_coverage())
        self.run_runner(extra=["--accept-undeclared", "acme-backend:app/zzz/x.py"])
        verdict = json.loads((self.audits / "TASK-TEST-009" / "attempt-001" / "verdict.json").read_text(encoding="utf-8"))
        self.assertEqual(verdict["preflight"], "SKIPPED_NO_WORKSPACE")
        self.assertEqual(verdict["accepted_undeclared"], [])


class TestLedgerReasonWithoutASha(LedgerFixture):
    def test_a_missing_sha_is_named_not_reported_as_history(self):
        self.ledger_row("Backend")
        directory = self.docs / "agent-work" / "audits" / self.TASK / "attempt-001"
        directory.mkdir(parents=True)
        (directory / "manifest.json").write_text(json.dumps({"schema_version": 2, "repositories": {}}), encoding="utf-8")
        (directory / "evidence.jsonl").write_text("{}\n", encoding="utf-8")
        (directory / "report.md").write_text("# r\n", encoding="utf-8")
        (directory / "findings.json").write_text("[]", encoding="utf-8")
        (directory / "verdict.json").write_text(json.dumps({"verdict": "PASS"}), encoding="utf-8")
        self.assertIn("no audited commit SHA", self.ledger()["incomplete_reason"])

    def test_a_ledger_sha_that_is_not_in_history_is_named_as_such(self):
        make_repo(self.ws / "acme-backend", {"README.md": "x\n"})
        self.ledger_row("Backend", evidence="backend=deadbee")
        directory = self.docs / "agent-work" / "audits" / self.TASK / "attempt-001"
        directory.mkdir(parents=True)
        (directory / "manifest.json").write_text(json.dumps({"schema_version": 2, "repositories": {}}), encoding="utf-8")
        for name, content in (("evidence.jsonl", "{}\n"), ("report.md", "# r\n"), ("findings.json", "[]"), ("verdict.json", json.dumps({"verdict": "PASS"}))):
            (directory / name).write_text(content, encoding="utf-8")
        self.assertIn("not in the repository's history", self.ledger()["incomplete_reason"])


if __name__ == "__main__":
    unittest.main()
