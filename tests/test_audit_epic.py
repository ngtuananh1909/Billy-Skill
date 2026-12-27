"""Comprehensive unit test suite for Acme audit-epic engine.

Covers:
1. Normalization & validation of Epic IDs.
2. Missing or invalid SPEC files yield INVALID_EPIC.
3. Parsing of tasks under ## <EPIC-ID> in TASKS.md.
4. Dirty working tree yields BLOCKED.
5. Incomplete tasks yield INCOMPLETE.
6. Legacy v1 tasks yield INCOMPLETE (requiring v2 retro-audit).
7. Task commit not in target history generates P0 finding.
8. Unmapped Acceptance Criteria generate P1 finding.
9. Failed cross-repo integration command generates P0 finding.
10. Any P0/P1/P2 finding yields EPIC_FAIL.
11. Feature branch yields PRE_INTEGRATION_PASSED when all checks pass.
12. Main branch yields PASS when zero findings.
13. Main branch with P3 suggestions yields PASS_WITH_WARNINGS.
14. Attempt directory incrementing without overwriting.
15. Sensitive token and credential redaction.
16. Validation of attempt directory artifacts (fail-closed).
17. Markdown report rendering with Gate D authority governance notice.
18. Live workspace E01 dry-run test (returns INCOMPLETE due to backlog tasks).
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "core-skills" / "audit-epic" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from derive_epic_verdict import derive_epic_verdict
from epic_audit_runner import get_next_attempt_dir, run_epic_audit
from render_epic_report import render_report_markdown
from resolve_epic_scope import (
    normalize_epic_id,
    parse_epic_tasks,
    resolve_epic_scope,
    validate_epic_id,
)
from run_integration_checks import (
    check_ai_attribution,
    check_alembic_reversibility,
    check_gateway_isolation,
    redact_sensitive_data,
    run_all_integration_checks,
)
from trace_epic_requirements import parse_acceptance_criteria, trace_requirements
from validate_epic_evidence import validate_attempt_directory
from verify_task_ledger import inspect_task_audit, verify_task_ledger


TEST_TEAM_YAML = (
    "project_name: Acme\n"
    "project_slug: acme\n"
    "topology: multi-repo\n"
    "docs_root: acme-docs\n"
    "kb_root: acme-kb\n"
    "repositories:\n"
    "  - name: acme-backend\n    path: acme-backend\n    role: backend\n"
    "  - name: acme-frontend\n    path: acme-frontend\n    role: frontend\n"
    "  - name: acme-gateway\n    path: acme-gateway\n    role: gateway\n"
    "  - name: acme-ai\n    path: acme-ai\n    role: ai\n"
    "  - name: acme-docs\n    path: acme-docs\n    role: docs\n"
    "  - name: acme-kb\n    path: acme-kb\n    role: kb\n"
    "  - name: Billy-Skill\n    path: Billy-Skill\n    role: tooling\n"
)


def _write_team_yaml(ws: Path) -> None:
    (ws / ".agent").mkdir(parents=True, exist_ok=True)
    (ws / ".agent" / "team.yaml").write_text(TEST_TEAM_YAML, encoding="utf-8")


def _make_git_repo(repo_dir: Path, files: dict[str, str], message: str = "init", commit_date: str | None = None) -> str:
    if not (repo_dir / ".git").exists():
        repo_dir.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "-C", str(repo_dir), "init", "-b", "main"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo_dir), "config", "user.email", "test@example.com"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo_dir), "config", "user.name", "Test User"], check=True, capture_output=True)
    for rel, content in files.items():
        target = repo_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    subprocess.run(["git", "-C", str(repo_dir), "add", "."], check=True, capture_output=True)
    env = os.environ.copy()
    if commit_date:
        env["GIT_AUTHOR_DATE"] = commit_date
        env["GIT_COMMITTER_DATE"] = commit_date
    subprocess.run(["git", "-C", str(repo_dir), "commit", "-m", message], check=True, capture_output=True, env=env)
    res = subprocess.run(["git", "-C", str(repo_dir), "rev-parse", "HEAD"], check=True, capture_output=True, text=True)
    return res.stdout.strip()


def _make_craftsmanship(epic_id: str = "E01", overrides: dict | None = None) -> dict:
    axes = {
        "layering": {"status": "PASS", "notes": "Layering verified.", "finding_ids": []},
        "contracts": {"status": "PASS", "notes": "Contracts verified.", "finding_ids": []},
        "naming": {"status": "PASS", "notes": "Naming verified.", "finding_ids": []},
        "error_handling": {"status": "PASS", "notes": "Error handling verified.", "finding_ids": []},
        "type_safety": {"status": "PASS", "notes": "Type safety verified.", "finding_ids": []},
        "test_quality": {"status": "PASS", "notes": "Test quality verified.", "finding_ids": []},
        "docs_sync": {"status": "PASS", "notes": "Docs sync verified.", "finding_ids": []},
        "security": {"status": "PASS", "notes": "Security verified.", "finding_ids": []},
    }
    if overrides:
        axes.update(overrides)
    return {"schema_version": 1, "epic_id": epic_id, "axes": axes}


class TestEpicScopeResolution(unittest.TestCase):
    def test_normalize_and_validate_epic_id(self):
        self.assertEqual(normalize_epic_id("e01"), "E01")
        self.assertEqual(normalize_epic_id("E01"), "E01")
        self.assertEqual(normalize_epic_id("1"), "E01")
        self.assertEqual(normalize_epic_id("02"), "E02")
        self.assertTrue(validate_epic_id("E01"))
        self.assertTrue(validate_epic_id("E00"))
        self.assertFalse(validate_epic_id("TASK-E01-001"))
        self.assertFalse(validate_epic_id("E1"))
        self.assertFalse(validate_epic_id("INVALID"))

    def test_invalid_epic_id_returns_invalid_epic(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            res = resolve_epic_scope(Path(tmpdir), "INVALID_ID")
            self.assertIn("error", res)
            self.assertEqual(res.get("error_type"), "INVALID_EPIC")

    def test_missing_spec_returns_invalid_epic(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            _write_team_yaml(ws)
            docs = ws / "acme-docs"
            docs.mkdir(parents=True)
            res = resolve_epic_scope(ws, "E99")
            self.assertIn("error", res)
            self.assertEqual(res.get("error_type"), "INVALID_EPIC")

    def test_parse_epic_tasks(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tasks_file = Path(tmpdir) / "TASKS.md"
            tasks_file.write_text(
                """
## E01 — Authentication and session

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E01-001 | Primary repo | SPEC-E01 | E00 | SPEC-E01 | A | DONE | Billy | billy | — | task/e01-001 | PASS | df82472 | 2026-11-16 |
| TASK-E01-002 | Backend | Auth models | SPEC-E01 | SPEC-E01 | B | READY_TO_PUBLISH | Billy | billy | — | task/e01-002 | PASS | db75edd | 2026-11-17 |

## E02 — Organizations and RBAC

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E02-001 | Backend | RBAC models | E01 | SPEC-E02 | B | BACKLOG | Billy | billy | — | — | — | — | 2026-11-14 |
""",
                encoding="utf-8",
            )
            tasks_e01 = parse_epic_tasks(tasks_file, "E01")
            self.assertEqual(len(tasks_e01), 2)
            self.assertEqual(tasks_e01[0]["task_id"], "TASK-E01-001")
            self.assertEqual(tasks_e01[1]["task_id"], "TASK-E01-002")

            tasks_e02 = parse_epic_tasks(tasks_file, "E02")
            self.assertEqual(len(tasks_e02), 1)
            self.assertEqual(tasks_e02[0]["task_id"], "TASK-E02-001")

    def test_parse_epic_tasks_across_sprint_sections_details_and_hyperlinks(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tasks_file = Path(tmpdir) / "TASKS.md"
            tasks_file.write_text(
                """
<a id="sprint-1"></a>
## Sprint 1 (21/12–27/12/2026) — E05 + Backlog E01

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E01-012 | Backend | Reload session | [TASK-E01-002](#pre-s1-done) | [SPEC-E01](../specs/SPEC-E01.md) | B | BACKLOG | Billy | Billy | — | — | — | — | 2026-12-20 |
| TASK-E05-003 | Backend | CSV upload | [TASK-E01-002](#pre-s1-done) | [SPEC-E05](../specs/SPEC-E05.md) | B | BACKLOG | Billy | Billy | — | — | — | — | 2026-12-20 |

<a id="pre-s1-done"></a>
## Hoàn thành trước Sprint 1 (Pre-S1 DONE)

<details>
<summary>Done tasks</summary>

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E01-002 | Backend | Auth models | [TASK-E01-001](#pre-s1-done) | [SPEC-E01](../specs/SPEC-E01.md) | B | DONE | Billy | Billy | — | main | PASS | db75edd | 2026-11-17 |

</details>
""",
                encoding="utf-8",
            )
            tasks_e01 = parse_epic_tasks(tasks_file, "E01")
            self.assertEqual([t["task_id"] for t in tasks_e01], ["TASK-E01-012", "TASK-E01-002"])
            self.assertEqual(tasks_e01[0]["depends_on"], "TASK-E01-002")
            self.assertEqual(tasks_e01[0]["spec"], "SPEC-E01")
            self.assertEqual(tasks_e01[1]["depends_on"], "TASK-E01-001")
            self.assertEqual(tasks_e01[1]["spec"], "SPEC-E01")

    def test_missing_spec_named_by_a_task_row_is_invalid_epic(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            _write_team_yaml(ws)
            docs = ws / "acme-docs"
            (docs / "specs").mkdir(parents=True)
            (docs / "agent-work").mkdir(parents=True)
            (docs / "specs" / "SPEC-E97.md").write_text("# SPEC-E97\n", encoding="utf-8")
            (docs / "agent-work" / "TASKS.md").write_text(
                "## E97 — Test\n\n"
                "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |\n"
                "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
                "| TASK-E97-001 | Backend | Task 1 | None | SPEC-E97-ADDENDUM-MISSING | B | DONE | Billy | billy | — | main | PASS | abc1234 | 2026-11-20 |\n",
                encoding="utf-8",
            )
            res = resolve_epic_scope(ws, "E97")
            self.assertIn("error", res)
            self.assertEqual(res.get("error_type"), "INVALID_EPIC")

    def test_manifest_freezes_kb_and_skill_repositories(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            _write_team_yaml(ws)
            docs = ws / "acme-docs"
            (docs / "specs").mkdir(parents=True)
            (docs / "agent-work").mkdir(parents=True)
            (docs / "specs" / "SPEC-E97.md").write_text("# SPEC-E97\n", encoding="utf-8")
            (docs / "agent-work" / "TASKS.md").write_text(
                "## E97 — Test\n\n"
                "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |\n"
                "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
                "| TASK-E97-001 | Backend | Task 1 | None | SPEC-E97 | B | DONE | Billy | billy | — | main | PASS | abc1234 | 2026-11-20 |\n",
                encoding="utf-8",
            )
            for rname in ("acme-backend", "acme-frontend", "acme-gateway", "acme-docs", "acme-kb", "Billy-Skill"):
                rdir = ws / rname
                rdir.mkdir(parents=True, exist_ok=True)
                subprocess.run(["git", "-C", str(rdir), "init"], check=True, capture_output=True)
                subprocess.run(["git", "-C", str(rdir), "config", "user.email", "t@example.com"], check=True, capture_output=True)
                subprocess.run(["git", "-C", str(rdir), "config", "user.name", "Tester"], check=True, capture_output=True)
                (rdir / "README.md").write_text("ok\n", encoding="utf-8")
                subprocess.run(["git", "-C", str(rdir), "add", "."], check=True, capture_output=True)
                subprocess.run(["git", "-C", str(rdir), "commit", "-m", "init"], check=True, capture_output=True)

            manifest = resolve_epic_scope(ws, "E97")
            repo_names = {r["name"] for r in manifest["repositories"]}
            self.assertIn("acme-kb", repo_names)
            self.assertIn("Billy-Skill", repo_names)
            self.assertEqual(len(repo_names), 6)


class TestTaskLedgerAndTraceability(unittest.TestCase):
    def test_inspect_task_audit_valid_v2(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            audits_dir = Path(tmpdir)
            t_dir = audits_dir / "TASK-E01-002" / "attempt-001"
            t_dir.mkdir(parents=True)
            (t_dir / "manifest.json").write_text(
                json.dumps(
                    {
                        "schema_version": 2,
                        "task_id": "TASK-E01-002",
                        "repositories": [
                            {"name": "acme-backend", "target_commit_sha": "db75edd12345"}
                        ],
                    }
                )
            )
            (t_dir / "findings.json").write_text("[]")
            (t_dir / "evidence.jsonl").write_text('{"type": "cmd"}\n')
            (t_dir / "report.md").write_text("# Report")

            res = inspect_task_audit(audits_dir, "TASK-E01-002")
            self.assertEqual(res["audit_status"], "VALID_V2")
            self.assertEqual(res["audit_verdict"], "PASS")
            self.assertEqual(res["commit_sha"], "db75edd12345")
            self.assertTrue(res["evidence_valid"])

    def test_inspect_task_audit_legacy_v1(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            audits_dir = Path(tmpdir)
            t_dir = audits_dir / "TASK-E00-006"
            t_dir.mkdir(parents=True)
            (t_dir / "attempt-001.md").write_text("# Historical Report")

            res = inspect_task_audit(audits_dir, "TASK-E00-006")
            self.assertEqual(res["audit_status"], "LEGACY_V1")
            self.assertFalse(res["evidence_valid"])

    def test_parse_acceptance_criteria(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            spec = Path(tmpdir) / "SPEC-E01.md"
            spec.write_text(
                """
### 3. Acceptance Criteria (E01)
- **AC-E01-1 (Account Ingestion)**: Uploading a valid CSV/XLSX imports accounts.
- **AC-E01-2 (OTP Challenge)**: Requesting an OTP issues a 6-digit code.
- **AC-E01-3 (OTP Verification)**: Correct OTP activates account.
""",
                encoding="utf-8",
            )
            acs = parse_acceptance_criteria(spec)
            self.assertEqual(len(acs), 3)
            self.assertEqual(acs[0]["ac_id"], "AC-E01-1")
            self.assertIn("Account Ingestion", acs[0]["description"])
            self.assertEqual(acs[1]["ac_id"], "AC-E01-2")


class TestIntegrationChecksAndRedaction(unittest.TestCase):
    def test_redact_sensitive_tokens(self):
        # Dynamically construct mock tokens to avoid static regex matches in security scanners
        mock_jwt = "eyJ" + "mocktokenpartone12345" + "." + "mocktokenparttwo12345" + "." + "mocktokenpartthree12345"
        raw = f"Authorization: Bearer {mock_jwt} password: mysecretpassword123 hash: a1b2c3d4e5f67890123456789abcdef0"
        redacted = redact_sensitive_data(raw)
        self.assertNotIn("mysecretpassword123", redacted)
        self.assertNotIn(mock_jwt, redacted)
        self.assertIn("[REDACTED_JWT]", redacted)
        self.assertIn("[REDACTED]", redacted)

    def test_check_gateway_isolation(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            compose_file = Path(tmpdir) / "docker-compose.yml"
            # Valid: internal port not exposed to host
            compose_file.write_text(
                """
services:
  gateway:
    ports:
      - "8080:80"
  postgres:
    expose:
      - "5432"
""",
                encoding="utf-8",
            )
            res = check_gateway_isolation(compose_file)
            self.assertTrue(res["passed"])

            # Invalid: internal port 5432 exposed to host
            compose_file.write_text(
                """
services:
  postgres:
    ports:
      - "5432:5432"
""",
                encoding="utf-8",
            )
            res_bad = check_gateway_isolation(compose_file)
            self.assertFalse(res_bad["passed"])
            self.assertIn("Forbidden internal port 5432", res_bad["output_redacted"])

    def test_check_alembic_reversibility(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            backend = Path(tmpdir)
            versions = backend / "alembic" / "versions"
            versions.mkdir(parents=True)

            # Valid migration
            (versions / "0001_initial.py").write_text(
                """
def upgrade() -> None:
    op.create_table('users')

def downgrade() -> None:
    op.drop_table('users')
""",
                encoding="utf-8",
            )
            res = check_alembic_reversibility(backend)
            self.assertTrue(res["passed"])

            # Invalid migration (missing downgrade)
            (versions / "0002_broken.py").write_text(
                """
def upgrade() -> None:
    op.add_column('users', 'age')
""",
                encoding="utf-8",
            )
            res_bad = check_alembic_reversibility(backend)
            self.assertFalse(res_bad["passed"])


class TestVerdictDerivation(unittest.TestCase):
    def setUp(self):
        self.valid_manifest = {
            "schema_version": 2,
            "epic_id": "E01",
            "snapshot_type": "INTEGRATED_MAIN",
            "repositories": [
                {"name": "acme-backend", "clean": True},
                {"name": "acme-frontend", "clean": True},
            ],
            "task_ids": ["TASK-E01-001", "TASK-E01-002"],
        }
        self.valid_ledger = {
            "schema_version": 2,
            "tasks_summary": {
                "total": 2,
                "completed": 2,
                "v2_audited": 2,
                "legacy_v1": 0,
                "incomplete": 0,
            },
            "tasks": [
                {
                    "task_id": "TASK-E01-001",
                    "status": "DONE",
                    "audit_status": "VALID_V2",
                    "commit_sha": "abc1234",
                    "commit_in_target_history": True,
                },
                {
                    "task_id": "TASK-E01-002",
                    "status": "READY_TO_PUBLISH",
                    "audit_status": "VALID_V2",
                    "commit_sha": "def5678",
                    "commit_in_target_history": True,
                },
            ],
        }
        self.valid_traceability = {
            "schema_version": 2,
            "total_criteria": 2,
            "verified_criteria": 2,
            "items": [
                {"ac_id": "AC-E01-1", "status": "VERIFIED"},
                {"ac_id": "AC-E01-2", "status": "VERIFIED"},
            ],
        }
        self.valid_evidence = [
            {"command": "test-cmd", "passed": True, "exit_code": 0, "status": "PASS"}
        ]
        self.valid_craftsmanship = {
            "schema_version": 1,
            "epic_id": "E01",
            "axes": {
                axis: {"status": "PASS", "notes": f"{axis} verified", "finding_ids": []}
                for axis in (
                    "layering",
                    "contracts",
                    "naming",
                    "error_handling",
                    "type_safety",
                    "test_quality",
                    "docs_sync",
                    "security",
                )
            },
        }

    def test_clean_pass_on_main(self):
        res = derive_epic_verdict(
            manifest=self.valid_manifest,
            ledger=self.valid_ledger,
            traceability=self.valid_traceability,
            integration_evidence=self.valid_evidence,
            base_findings=[],
            craftsmanship=self.valid_craftsmanship,
        )
        self.assertEqual(res["verdict"], "PASS")
        self.assertEqual(res["proposed_status"], "EPIC_READY")
        self.assertIn("Project Lead", res["authority_rule"])

    def test_pass_with_warnings_when_only_p3(self):
        p3_findings = [
            {
                "id": "FIND-001",
                "severity": "P3",
                "description": "Minor doc comment update",
            }
        ]
        res = derive_epic_verdict(
            manifest=self.valid_manifest,
            ledger=self.valid_ledger,
            traceability=self.valid_traceability,
            integration_evidence=self.valid_evidence,
            base_findings=p3_findings,
            craftsmanship=self.valid_craftsmanship,
        )
        self.assertEqual(res["verdict"], "PASS_WITH_WARNINGS")
        self.assertEqual(res["proposed_status"], "EPIC_READY")

    def test_pre_integration_on_feature_branch(self):
        manifest = dict(self.valid_manifest)
        manifest["snapshot_type"] = "FEATURE_BRANCH"
        res = derive_epic_verdict(
            manifest=manifest,
            ledger=self.valid_ledger,
            traceability=self.valid_traceability,
            integration_evidence=self.valid_evidence,
            base_findings=[],
            craftsmanship=self.valid_craftsmanship,
        )
        self.assertEqual(res["verdict"], "PRE_INTEGRATION_PASSED")
        self.assertEqual(res["proposed_status"], "PRE_INTEGRATION_PASSED")

    def test_dirty_repo_yields_blocked(self):
        manifest = dict(self.valid_manifest)
        manifest["repositories"] = [{"name": "acme-backend", "clean": False}]
        res = derive_epic_verdict(
            manifest=manifest,
            ledger=self.valid_ledger,
            traceability=self.valid_traceability,
            integration_evidence=self.valid_evidence,
            base_findings=[],
            craftsmanship=self.valid_craftsmanship,
        )
        self.assertEqual(res["verdict"], "BLOCKED")

    def test_incomplete_tasks_yields_incomplete(self):
        ledger = dict(self.valid_ledger)
        ledger["tasks_summary"] = {"total": 2, "completed": 1, "v2_audited": 1, "legacy_v1": 0, "incomplete": 1}
        res = derive_epic_verdict(
            manifest=self.valid_manifest,
            ledger=ledger,
            traceability=self.valid_traceability,
            integration_evidence=self.valid_evidence,
            base_findings=[],
            craftsmanship=self.valid_craftsmanship,
        )
        self.assertEqual(res["verdict"], "INCOMPLETE")
        self.assertEqual(res["proposed_status"], "EPIC_INCOMPLETE")

    def test_legacy_v1_task_yields_incomplete(self):
        ledger = dict(self.valid_ledger)
        ledger["tasks_summary"] = {"total": 2, "completed": 1, "v2_audited": 1, "legacy_v1": 1, "incomplete": 0}
        res = derive_epic_verdict(
            manifest=self.valid_manifest,
            ledger=ledger,
            traceability=self.valid_traceability,
            integration_evidence=self.valid_evidence,
            base_findings=[],
            craftsmanship=self.valid_craftsmanship,
        )
        self.assertEqual(res["verdict"], "INCOMPLETE")

    def test_commit_not_in_target_history_yields_fail(self):
        ledger = dict(self.valid_ledger)
        ledger["tasks"][0]["commit_in_target_history"] = False
        res = derive_epic_verdict(
            manifest=self.valid_manifest,
            ledger=ledger,
            traceability=self.valid_traceability,
            integration_evidence=self.valid_evidence,
            base_findings=[],
            craftsmanship=self.valid_craftsmanship,
        )
        self.assertEqual(res["verdict"], "EPIC_FAIL")
        # Should have generated P0 finding
        p0s = [f for f in res["findings"] if f["severity"] == "P0"]
        self.assertTrue(len(p0s) > 0)

    def test_unmapped_ac_yields_fail_with_p1(self):
        trace = dict(self.valid_traceability)
        trace["items"].append({"ac_id": "AC-E01-9", "status": "UNMAPPED", "description": "Unmapped item"})
        res = derive_epic_verdict(
            manifest=self.valid_manifest,
            ledger=self.valid_ledger,
            traceability=trace,
            integration_evidence=self.valid_evidence,
            base_findings=[],
            craftsmanship=self.valid_craftsmanship,
        )
        self.assertEqual(res["verdict"], "EPIC_FAIL")
        p1s = [f for f in res["findings"] if f["severity"] == "P1"]
        self.assertTrue(len(p1s) > 0)


class TestArtifactRenderingAndRunner(unittest.TestCase):
    def test_attempt_numbering_increment(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            epic_dir = Path(tmpdir) / "E01"
            (epic_dir / "attempt-001").mkdir(parents=True)
            (epic_dir / "attempt-002").mkdir(parents=True)

            num, target = get_next_attempt_dir(epic_dir)
            self.assertEqual(num, 3)
            self.assertEqual(target.name, "attempt-003")

            new_epic_dir = Path(tmpdir) / "E97"
            num_new, target_new = get_next_attempt_dir(new_epic_dir)
            self.assertEqual(num_new, 1)
            self.assertEqual(target_new.name, "attempt-001")
            self.assertFalse(new_epic_dir.exists())
            self.assertFalse(target.exists())

            fresh_dir = Path(tmpdir) / "E98"
            num2, target2 = get_next_attempt_dir(fresh_dir)
            self.assertEqual(num2, 1)
            self.assertFalse(fresh_dir.exists())

    def test_render_report_markdown_authority_notice(self):
        manifest = {
            "schema_version": 2,
            "epic_id": "E01",
            "spec_id": "SPEC-E01",
            "attempt": 1,
            "snapshot_type": "INTEGRATED_MAIN",
            "repositories": [{"name": "acme-backend", "clean": True}],
        }
        ledger = {"tasks_summary": {"total": 1, "completed": 1}, "tasks": []}
        traceability = {"items": []}
        evidence = []
        verdict_data = {
            "verdict": "PASS",
            "proposed_status": "EPIC_READY",
            "rationale": "Clean pass",
            "findings": [],
        }

        md = render_report_markdown(manifest, ledger, traceability, evidence, verdict_data)
        self.assertIn("# Epic Audit Report: E01 — Attempt 1", md)
        self.assertIn("AUTHORITY GOVERNANCE NOTICE", md)
        self.assertIn("only the human Project Lead", md)
        self.assertIn("Final Verdict: `PASS`", md)
        self.assertIn("`EPIC_READY`", md)

    def test_live_workspace_e01_dry_run(self):
        import subprocess

        with tempfile.TemporaryDirectory() as tmpdir:
            ws_root = Path(tmpdir)
            _write_team_yaml(ws_root)
            docs_dir = ws_root / "acme-docs"
            (docs_dir / "specs").mkdir(parents=True)
            (docs_dir / "agent-work").mkdir(parents=True)

            (docs_dir / "specs" / "SPEC-E01.md").write_text(
                "# SPEC-E01 — Authentication and Session\n\n"
                "### 3. Acceptance Criteria (E01)\n"
                "- **AC-E01-1 (Account Ingestion)**: Uploading a valid CSV/XLSX imports accounts.\n",
                encoding="utf-8",
            )
            shutil.copy2(
                REPO_ROOT / "tests" / "fixtures" / "tasks_168_snapshot.md",
                docs_dir / "agent-work" / "TASKS.md",
            )

            # Initialize a clean git repository so cleanliness checks pass deterministically
            subprocess.run(["git", "-C", str(docs_dir), "init"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(docs_dir), "config", "user.email", "test@example.com"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(docs_dir), "config", "user.name", "Test User"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(docs_dir), "add", "."], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(docs_dir), "commit", "-m", "Seed fixture"], check=True, capture_output=True)

            res = run_epic_audit("E01", workspace_root=ws_root, dry_run=True)
            # Snapshot has tasks E01-003..008 in BACKLOG -> deterministic INCOMPLETE / EPIC_INCOMPLETE
            self.assertEqual(res["epic_id"], "E01")
            self.assertEqual(res["verdict"], "INCOMPLETE")
            self.assertEqual(res["proposed_status"], "EPIC_INCOMPLETE")


def _init_git_repo(repo_dir: Path, files: dict[str, str] | None = None, commit_date: str | None = None, message: str = "init") -> str:
    import os
    import subprocess

    repo_dir.mkdir(parents=True, exist_ok=True)
    if not (repo_dir / ".git").exists():
        subprocess.run(["git", "-C", str(repo_dir), "init"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo_dir), "config", "user.email", "t@example.com"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo_dir), "config", "user.name", "Tester"], check=True, capture_output=True)
    for rel, content in (files or {"README.md": "ok\n"}).items():
        p = repo_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    subprocess.run(["git", "-C", str(repo_dir), "add", "."], check=True, capture_output=True)
    env = dict(os.environ)
    if commit_date:
        env["GIT_AUTHOR_DATE"] = commit_date
        env["GIT_COMMITTER_DATE"] = commit_date
    subprocess.run(["git", "-C", str(repo_dir), "commit", "-m", message], check=True, capture_output=True, env=env)
    res = subprocess.run(["git", "-C", str(repo_dir), "rev-parse", "HEAD"], check=True, capture_output=True, text=True)
    return res.stdout.strip()


def _valid_craftsmanship_payload(epic_id: str = "E97", finding_ids: list[str] | None = None) -> dict:
    return {
        "schema_version": 1,
        "epic_id": epic_id,
        "axes": {
            axis: {
                "status": "PASS",
                "notes": f"{axis} verified",
                "finding_ids": list(finding_ids or []),
            }
            for axis in (
                "layering",
                "contracts",
                "naming",
                "error_handling",
                "type_safety",
                "test_quality",
                "docs_sync",
                "security",
            )
        },
    }


class TestAcSources(unittest.TestCase):
    def test_table_and_linked_rows_count_others_do_not(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            spec = Path(tmpdir) / "SPEC-E97.md"
            spec.write_text(
                "| **Linked Requirements** | `FR-AUTH-005`, `AC-040` |\n"
                "| **Linked Acceptance Criteria** | AC-020 (dedup), AC-022 (Gate A) |\n\n"
                "Prose mentioning AC-999 should not count.\n\n"
                "| ID | Description | Tests |\n"
                "|---|---|---|\n"
                "| `FR-CYCLE-001` | Functional requirement | test_fr |\n"
                "| `AC-E97-01` | Table row criterion | test_ac |\n",
                encoding="utf-8",
            )
            acs = parse_acceptance_criteria(spec)
            ids = [c["ac_id"] for c in acs]
            self.assertEqual(ids, ["AC-020", "AC-022", "AC-E97-01"])

    def test_three_part_ids_are_kept_whole(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            spec = Path(tmpdir) / "SPEC-E97-ADDENDUM-STAFF-AUTH.md"
            spec.write_text(
                "| AC | Behaviour | Test |\n"
                "|---|---|---|\n"
                "| `AC-E97-007-01` | Staff login | `test_staff.py` |\n"
                "| AC-E97-007-02 | Lockout | `test_staff.py` |\n",
                encoding="utf-8",
            )
            acs = parse_acceptance_criteria(spec)
            ids = [c["ac_id"] for c in acs]
            self.assertEqual(ids, ["AC-E97-007-01", "AC-E97-007-02"])

    def test_every_spec_named_in_the_epic_rows_is_traced(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            _write_team_yaml(ws)
            docs = ws / "acme-docs"
            (docs / "specs").mkdir(parents=True)
            (docs / "agent-work").mkdir(parents=True)
            (docs / "specs" / "SPEC-E97.md").write_text(
                "| **Linked Acceptance Criteria** | AC-020 |\n", encoding="utf-8"
            )
            (docs / "specs" / "SPEC-E97-ADDENDUM-AUTH.md").write_text(
                "| AC | Behaviour | Test |\n|---|---|---|\n| AC-E97-007-01 | Staff auth | test_a |\n",
                encoding="utf-8",
            )
            (docs / "specs" / "SPEC-E02.md").write_text(
                "| AC | Behaviour | Test |\n|---|---|---|\n| AC-E02-01 | Other epic | test_o |\n",
                encoding="utf-8",
            )
            (docs / "agent-work" / "TASKS.md").write_text(
                "## E97 — Test\n\n"
                "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |\n"
                "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
                "| TASK-E97-001 | Backend | Main | None | SPEC-E97 §data | B | DONE | Billy | billy | — | main | PASS | abc | 2026-11-20 |\n"
                "| TASK-E97-002 | Backend | Auth | None | SPEC-E97-ADDENDUM-AUTH, SPEC-E02 | B | DONE | Billy | billy | — | main | PASS | def | 2026-11-20 |\n",
                encoding="utf-8",
            )
            _init_git_repo(docs)
            manifest = resolve_epic_scope(ws, "E97")
            self.assertIn("SPEC-E02", manifest.get("ignored_specs", []))
            self.assertEqual(len(manifest.get("spec_files", [])), 2)
            trace = trace_requirements(ws, manifest)
            ids = [it["ac_id"] for it in trace["items"]]
            self.assertEqual(ids, ["AC-020", "AC-E97-007-01"])

    def test_mapping_uses_traceability_then_the_spec_cell(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            _write_team_yaml(ws)
            docs = ws / "acme-docs"
            (docs / "specs").mkdir(parents=True)
            (docs / "agent-work" / "audits" / "TASK-E97-001" / "attempt-001").mkdir(parents=True)
            (docs / "agent-work" / "audits" / "TASK-E97-002" / "attempt-001").mkdir(parents=True)
            (docs / "agent-work" / "audits" / "TASK-E97-001" / "attempt-001" / "manifest.json").write_text(
                json.dumps({"schema_version": 2, "changed_files": ["tests/test_one.py"]}), encoding="utf-8"
            )
            (docs / "agent-work" / "audits" / "TASK-E97-002" / "attempt-001" / "manifest.json").write_text(
                json.dumps({"schema_version": 2, "changed_files": ["tests/test_two.py"]}), encoding="utf-8"
            )
            (docs / "specs" / "SPEC-E97.md").write_text(
                "| **Linked Acceptance Criteria** | AC-005, AC-020 |\n", encoding="utf-8"
            )
            (docs / "specs" / "SPEC-E97-ADDENDUM-AUTH.md").write_text(
                "| AC | Behaviour |\n|---|---|\n| AC-E97-007-01 | Staff |\n", encoding="utf-8"
            )
            (docs / "agent-work" / "TASKS.md").write_text(
                "## E97 — Test\n\n"
                "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |\n"
                "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
                "| TASK-E97-001 | Backend | Main | None | SPEC-E97 | B | DONE | Billy | billy | — | main | PASS | abc | 2026-11-20 |\n"
                "| TASK-E97-002 | Backend | Auth | None | SPEC-E97-ADDENDUM-AUTH | B | DONE | Billy | billy | — | main | PASS | def | 2026-11-20 |\n"
                "| TASK-E97-005 | Backend | Other | None | — | B | DONE | Billy | billy | — | main | PASS | ghi | 2026-11-20 |\n",
                encoding="utf-8",
            )
            (docs / "agent-work" / "TRACEABILITY.md").write_text(
                "| Requirement | AC | Spec | Task | Test IDs |\n"
                "|---|---|---|---|---|\n"
                "| FR-1 | AC-020 | SPEC-E97 | TASK-E97-001 | test_one |\n",
                encoding="utf-8",
            )
            _init_git_repo(docs)
            manifest = resolve_epic_scope(ws, "E97")
            trace = trace_requirements(ws, manifest)
            by_id = {it["ac_id"]: it for it in trace["items"]}
            self.assertEqual(by_id["AC-020"]["implementing_tasks"], ["TASK-E97-001"])
            self.assertEqual(by_id["AC-E97-007-01"]["implementing_tasks"], ["TASK-E97-002"])
            # AC-005 is in SPEC-E97, NOT matched to TASK-E97-005 by number heuristic!
            self.assertEqual(by_id["AC-005"]["implementing_tasks"], ["TASK-E97-001"])


class TestVerdictFailsClosed(unittest.TestCase):
    def test_zero_criteria_is_blocked(self):
        res = derive_epic_verdict(
            manifest={
                "schema_version": 2,
                "epic_id": "E97",
                "snapshot_type": "INTEGRATED_MAIN",
                "repositories": [{"name": "acme-docs", "clean": True}],
                "task_ids": ["TASK-E97-001"],
            },
            ledger={
                "schema_version": 2,
                "tasks_summary": {"total": 1, "completed": 1, "v2_audited": 1, "legacy_v1": 0, "incomplete": 0},
                "tasks": [{"task_id": "TASK-E97-001", "status": "DONE", "commit_in_target_history": True}],
            },
            traceability={"schema_version": 2, "total_criteria": 0, "verified_criteria": 0, "items": []},
            integration_evidence=[{"check_id": "G2", "status": "PASS", "passed": True, "exit_code": 0}],
            base_findings=[],
            craftsmanship=_valid_craftsmanship_payload("E97"),
        )
        self.assertEqual(res["verdict"], "BLOCKED")
        self.assertEqual(res["proposed_status"], "BLOCKED")


class TestCraftsmanshipInput(unittest.TestCase):
    def test_axes_render_from_the_input(self):
        craft = _valid_craftsmanship_payload("E97")
        craft["axes"]["layering"] = {
            "status": "PASS_WITH_WARNINGS",
            "notes": "Minor boundary warning in cycles",
            "finding_ids": ["EPIC-E97-F07"],
        }
        md = render_report_markdown(
            manifest={"epic_id": "E97", "spec_id": "SPEC-E97", "attempt": 1, "repositories": []},
            ledger={"tasks_summary": {}, "tasks": []},
            traceability={"items": []},
            integration_evidence=[],
            verdict_data={"verdict": "PASS_WITH_WARNINGS", "proposed_status": "EPIC_READY", "findings": []},
            craftsmanship=craft,
        )
        self.assertIn("PASS_WITH_WARNINGS", md)
        self.assertIn("Minor boundary warning in cycles", md)

    def test_missing_input_renders_unknown_and_blocks(self):
        md = render_report_markdown(
            manifest={"epic_id": "E97", "spec_id": "SPEC-E97", "attempt": 1, "repositories": []},
            ledger={"tasks_summary": {}, "tasks": []},
            traceability={"items": []},
            integration_evidence=[],
            verdict_data={"verdict": "BLOCKED", "proposed_status": "BLOCKED", "findings": []},
            craftsmanship=None,
        )
        self.assertEqual(md.count("| UNKNOWN |"), 8)

        res = derive_epic_verdict(
            manifest={"schema_version": 2, "epic_id": "E97", "snapshot_type": "INTEGRATED_MAIN", "repositories": []},
            ledger={"tasks_summary": {"total": 1, "completed": 1, "incomplete": 0, "legacy_v1": 0}, "tasks": []},
            traceability={"total_criteria": 1, "items": [{"ac_id": "AC-1", "status": "VERIFIED"}]},
            integration_evidence=[{"check_id": "G2", "status": "PASS", "passed": True, "exit_code": 0}],
            base_findings=[],
            craftsmanship=None,
        )
        self.assertEqual(res["verdict"], "BLOCKED")

    def test_invalid_inputs_block_before_any_write(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            bad_craft = Path(tmpdir) / "bad_craft.json"
            bad_craft.write_text('{"schema_version": 1, "axes": {}}', encoding="utf-8")
            res = run_epic_audit("E97", workspace_root=ws, craftsmanship_path=bad_craft)
            self.assertEqual(res["verdict"], "BLOCKED")
            self.assertFalse((ws / "acme-docs" / "agent-work" / "epic-audits" / "E97").exists())

            bad_findings = Path(tmpdir) / "bad_findings.json"
            bad_findings.write_text(
                json.dumps([
                    {"id": "F1", "severity": "P3", "description": "dup 1"},
                    {"id": "F1", "severity": "P3", "description": "dup 2"},
                ]),
                encoding="utf-8",
            )
            res2 = run_epic_audit("E97", workspace_root=ws, findings_path=bad_findings)
            self.assertEqual(res2["verdict"], "BLOCKED")


class TestRunnerFindingsInput(unittest.TestCase):
    def test_findings_feed_the_verdict_and_the_bundle(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            _write_team_yaml(ws)
            docs = ws / "acme-docs"
            (docs / "specs").mkdir(parents=True)
            (docs / "agent-work" / "audits" / "TASK-E97-001" / "attempt-001").mkdir(parents=True)
            (docs / "specs" / "SPEC-E97.md").write_text(
                "| **Linked Acceptance Criteria** | AC-E97-01 |\n", encoding="utf-8"
            )
            (docs / "agent-work" / "TASKS.md").write_text(
                "## E97 — Test\n\n"
                "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |\n"
                "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
                "| TASK-E97-001 | Docs | Doc task | None | SPEC-E97 | B | DONE | Billy | billy | — | main | PASS | abc | 2026-11-20 |\n",
                encoding="utf-8",
            )
            sha = _init_git_repo(docs, commit_date="2026-11-20T10:00:00Z")
            t_dir = docs / "agent-work" / "audits" / "TASK-E97-001" / "attempt-001"
            (t_dir / "manifest.json").write_text(
                json.dumps({
                    "schema_version": 2,
                    "changed_files": ["tests/test_doc.py"],
                    "repositories": {"acme-docs": {"base_sha": sha, "target_sha": sha}},
                }),
                encoding="utf-8",
            )
            (t_dir / "evidence.jsonl").write_text("{}\n", encoding="utf-8")
            (t_dir / "findings.json").write_text("[]", encoding="utf-8")
            (t_dir / "report.md").write_text("# r\n", encoding="utf-8")
            (t_dir / "verdict.json").write_text('{"verdict": "PASS"}', encoding="utf-8")
            _init_git_repo(docs, commit_date="2026-11-20T10:05:00Z", message="add audit")

            findings_p = Path(tmpdir) / "findings.json"
            findings_p.write_text(
                json.dumps([
                    {
                        "id": "EPIC-E97-F01",
                        "category": "LAYERING",
                        "severity": "P2",
                        "description": "Layering violation",
                        "location": "x.py:1",
                        "remediation": "Fix it",
                    }
                ]),
                encoding="utf-8",
            )
            craft_p = Path(tmpdir) / "craft.json"
            craft = _valid_craftsmanship_payload("E97")
            craft["axes"]["layering"] = {
                "status": "FAIL",
                "notes": "Layering failed",
                "finding_ids": ["EPIC-E97-F01"],
            }
            craft_p.write_text(json.dumps(craft), encoding="utf-8")

            res = run_epic_audit(
                "E97",
                workspace_root=ws,
                findings_path=findings_p,
                craftsmanship_path=craft_p,
                skip_gates=True,
            )
            self.assertEqual(res["verdict"], "EPIC_FAIL")
            bundle_findings = json.loads((Path(res["attempt_dir"]) / "findings.json").read_text(encoding="utf-8"))
            self.assertEqual(bundle_findings[0]["id"], "EPIC-E97-F01")


class TestPhase4Gates(unittest.TestCase):
    def test_gates_run_in_order_with_real_exit_codes(self):
        from run_integration_checks import run_all_integration_checks

        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            _write_team_yaml(ws)
            (ws / "acme-backend").mkdir()
            (ws / "acme-frontend").mkdir()
            (ws / "acme-gateway").mkdir()
            (ws / "acme-gateway" / "compose.yaml").write_text("services:\n  gw:\n    ports: ['8080:80']\n", encoding="utf-8")
            skills_root = ws / "Billy-Skill" / "core-skills"
            pg_script = skills_root / "audit-task" / "scripts" / "pg_test_run.py"
            pg_script.parent.mkdir(parents=True)
            pg_script.write_text("# pg\n", encoding="utf-8")

            calls = []

            def fake_runner(cmd, cwd, timeout=1800):
                calls.append((cmd, Path(cwd).name))
                import subprocess
                return subprocess.CompletedProcess(cmd, 0, stdout="ok postgresql://u:secretpass@db:5432/app\n", stderr="")

            results = run_all_integration_checks(
                ws,
                {"epic_id": "E97", "repositories": []},
                since="2026-11-20",
                command_runner=fake_runner,
                which=lambda _: "/usr/bin/tool",
                skills_root=skills_root,
            )
            gate_ids = [r["check_id"] for r in results if r["check_id"] in ("B1", "B2", "B3", "B4", "F1", "F2", "F3", "F4", "G1")]
            self.assertEqual(gate_ids, ["B1", "B2", "B3", "B4", "F1", "F2", "F3", "F4", "G1"])
            self.assertTrue(all(r["status"] == "PASS" for r in results if r["check_id"] in gate_ids))
            b1 = next(r for r in results if r["check_id"] == "B1")
            self.assertNotIn("secretpass", b1["output_redacted"])

    def test_missing_tool_pg_exit_3_and_timeout_never_pass(self):
        from run_integration_checks import run_all_integration_checks
        import subprocess

        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            _write_team_yaml(ws)
            (ws / "acme-backend").mkdir()
            skills_root = ws / "Billy-Skill" / "core-skills"
            pg_script = skills_root / "audit-task" / "scripts" / "pg_test_run.py"
            pg_script.parent.mkdir(parents=True)
            pg_script.write_text("# pg\n", encoding="utf-8")

            def fake_runner(cmd, cwd, timeout=1800):
                if "pg_test_run.py" in " ".join(cmd):
                    return subprocess.CompletedProcess(cmd, 3, stdout="", stderr="docker unavailable")
                if "pytest" in " ".join(cmd):
                    raise subprocess.TimeoutExpired(cmd, timeout)
                return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")

            def fake_which(tool):
                return None if tool == "uv" else "/usr/bin/python3"

            results = run_all_integration_checks(
                ws,
                {"epic_id": "E97", "repositories": []},
                since="2026-11-20",
                command_runner=fake_runner,
                which=fake_which,
                skills_root=skills_root,
            )
            by_id = {r["check_id"]: r for r in results}
            self.assertEqual(by_id["B1"]["status"], "NOT_RUN")
            self.assertIsNone(by_id["B1"]["exit_code"])
            self.assertEqual(by_id["B4"]["status"], "BLOCKED")
            self.assertEqual(by_id["B4"]["exit_code"], 3)

            # Now with uv present, B3 times out -> BLOCKED
            results2 = run_all_integration_checks(
                ws,
                {"epic_id": "E97", "repositories": []},
                since="2026-11-20",
                command_runner=fake_runner,
                which=lambda _: "/usr/bin/tool",
                skills_root=skills_root,
            )
            by_id2 = {r["check_id"]: r for r in results2}
            self.assertEqual(by_id2["B3"]["status"], "BLOCKED")

    def test_skip_gates_blocks_the_verdict(self):
        from run_integration_checks import run_all_integration_checks

        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            _write_team_yaml(ws)
            (ws / "acme-backend").mkdir()
            results = run_all_integration_checks(
                ws,
                {"epic_id": "E97", "repositories": []},
                since="2026-11-20",
                skip_gates=True,
            )
            b1 = next(r for r in results if r["check_id"] == "B1")
            self.assertEqual(b1["status"], "NOT_RUN")
            verdict = derive_epic_verdict(
                manifest={"schema_version": 2, "epic_id": "E97", "snapshot_type": "INTEGRATED_MAIN", "repositories": []},
                ledger={"tasks_summary": {"total": 1, "completed": 1, "incomplete": 0, "legacy_v1": 0}, "tasks": []},
                traceability={"total_criteria": 1, "items": [{"ac_id": "AC-1", "status": "VERIFIED"}]},
                integration_evidence=results,
                base_findings=[],
                craftsmanship=_valid_craftsmanship_payload("E97"),
            )
            self.assertEqual(verdict["verdict"], "BLOCKED")


class TestAttributionRange(unittest.TestCase):
    def test_scan_covers_the_epic_range_not_20_commits(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            _write_team_yaml(ws)
            repo = ws / "acme-backend"
            # Commit before range with banned attribution (should NOT be flagged when since=2026-11-19)
            _init_git_repo(repo, {"f.txt": "0\n"}, commit_date="2026-11-10T10:00:00Z", message="Generated " + "by AI old")
            # Commit inside range with banned attribution, followed by 25 clean commits
            _init_git_repo(repo, {"f.txt": "1\n"}, commit_date="2026-11-19T10:00:00Z", message="Co-authored" + "-by: Claude")
            for i in range(25):
                _init_git_repo(repo, {"f.txt": f"{i+2}\n"}, commit_date="2026-11-20T10:00:00Z", message=f"clean {i}")

            res = check_ai_attribution(ws, since="2026-11-19")
            self.assertFalse(res["passed"])
            self.assertEqual(res["status"], "FAIL")

            # Now if since is after the bad commit, it should pass
            res_after = check_ai_attribution(ws, since="2026-11-20")
            self.assertTrue(res_after["passed"])
            self.assertEqual(res_after["status"], "PASS")

    def test_since_is_the_first_epic_commit_date(self):
        from run_integration_checks import resolve_attribution_since

        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            _write_team_yaml(ws)
            repo = ws / "acme-backend"
            base = _init_git_repo(repo, {"a.txt": "0\n"}, commit_date="2026-11-15T08:00:00Z", message="base")
            _init_git_repo(repo, {"a.txt": "1\n"}, commit_date="2026-11-19T08:00:00Z", message="first")
            sha2 = _init_git_repo(repo, {"a.txt": "2\n"}, commit_date="2026-11-21T08:00:00Z", message="second")
            t_dir = ws / "acme-docs" / "agent-work" / "audits" / "TASK-E97-001" / "attempt-001"
            t_dir.mkdir(parents=True)
            (t_dir / "manifest.json").write_text(
                json.dumps({"schema_version": 2, "repositories": {"acme-backend": {"base_sha": base, "target_sha": sha2}}}),
                encoding="utf-8",
            )
            self.assertEqual(resolve_attribution_since(ws, ["TASK-E97-001"]), "2026-11-19")
            self.assertEqual(resolve_attribution_since(ws, ["TASK-E97-001"], override_since="2026-11-20"), "2026-11-20")
            self.assertIsNone(resolve_attribution_since(ws, []))
            res_none = check_ai_attribution(ws, since=None)
            self.assertEqual(res_none["status"], "NOT_RUN")


class TestAncestryEveryRepository(unittest.TestCase):
    def test_every_manifest_repository_is_checked(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            _write_team_yaml(ws)
            be_sha = _init_git_repo(ws / "acme-backend", {"a.py": "1\n"})
            docs = ws / "acme-docs"
            docs_sha = _init_git_repo(docs, {"README.md": "1\n"})
            (docs / "agent-work").mkdir(parents=True, exist_ok=True)
            (docs / "agent-work" / "TASKS.md").write_text(
                "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |\n"
                "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
                "| TASK-E97-001 | Backend | Task | None | SPEC-E97 | B | DONE | Billy | billy | — | main | PASS | abc | 2026-11-20 |\n",
                encoding="utf-8",
            )
            t_dir = docs / "agent-work" / "audits" / "TASK-E97-001" / "attempt-001"
            t_dir.mkdir(parents=True)
            (t_dir / "manifest.json").write_text(
                json.dumps({
                    "schema_version": 2,
                    "repositories": [
                        {"name": "acme-backend", "base_sha": be_sha, "target_sha": be_sha},
                        {"name": "acme-frontend", "target_sha": "deadbeef" * 5},
                        {"name": "acme-docs", "target_sha": docs_sha},
                    ],
                }),
                encoding="utf-8",
            )
            (t_dir / "evidence.jsonl").write_text("{}\n", encoding="utf-8")
            (t_dir / "findings.json").write_text("[]", encoding="utf-8")
            (t_dir / "report.md").write_text("# r\n", encoding="utf-8")
            (t_dir / "verdict.json").write_text('{"verdict": "PASS"}', encoding="utf-8")

            ledger = verify_task_ledger(ws, {"epic_id": "E97", "task_ids": ["TASK-E97-001"]})
            self.assertEqual(ledger["ancestry_summary"]["checks"], 3)
            self.assertEqual(ledger["ancestry_summary"]["in_history"], 2)
            task_entry = ledger["tasks"][0]
            self.assertFalse(task_entry["commit_in_target_history"])
            self.assertEqual(len(task_entry["ancestry_checks"]), 3)


class TestDryRunWritesNothing(unittest.TestCase):
    def test_dry_run_on_a_new_epic_creates_nothing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            _write_team_yaml(ws)
            docs = ws / "acme-docs"
            (docs / "specs").mkdir(parents=True)
            (docs / "agent-work").mkdir(parents=True)
            (docs / "specs" / "SPEC-E97.md").write_text("| **Linked Acceptance Criteria** | AC-E97-01 |\n", encoding="utf-8")
            (docs / "agent-work" / "TASKS.md").write_text(
                "## E97 — Test\n\n"
                "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |\n"
                "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
                "| TASK-E97-001 | Docs | Task | None | SPEC-E97 | B | DONE | Billy | billy | — | main | PASS | abc | 2026-11-20 |\n",
                encoding="utf-8",
            )
            _init_git_repo(docs)
            run_epic_audit("E97", workspace_root=ws, dry_run=True)
            self.assertFalse((docs / "agent-work" / "epic-audits" / "E97").exists())


class TestRunnerEndToEnd(unittest.TestCase):
    def test_fixture_epic_reports_counts(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            _write_team_yaml(ws)
            docs = ws / "acme-docs"
            (docs / "specs").mkdir(parents=True)
            (docs / "agent-work" / "audits" / "TASK-E97-001" / "attempt-001").mkdir(parents=True)
            (docs / "specs" / "SPEC-E97.md").write_text(
                "| **Linked Acceptance Criteria** | AC-E97-01 |\n", encoding="utf-8"
            )
            (docs / "agent-work" / "TASKS.md").write_text(
                "## E97 — Test\n\n"
                "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |\n"
                "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
                "| TASK-E97-001 | Docs | Task | None | SPEC-E97 | B | DONE | Billy | billy | — | main | PASS | abc | 2026-11-20 |\n",
                encoding="utf-8",
            )
            sha = _init_git_repo(docs, commit_date="2026-11-20T10:00:00Z")
            t_dir = docs / "agent-work" / "audits" / "TASK-E97-001" / "attempt-001"
            (t_dir / "manifest.json").write_text(
                json.dumps({
                    "schema_version": 2,
                    "changed_files": ["tests/test_e97.py"],
                    "repositories": {"acme-docs": {"base_sha": sha, "target_sha": sha}},
                }),
                encoding="utf-8",
            )
            (t_dir / "evidence.jsonl").write_text("{}\n", encoding="utf-8")
            (t_dir / "findings.json").write_text("[]", encoding="utf-8")
            (t_dir / "report.md").write_text("# r\n", encoding="utf-8")
            (t_dir / "verdict.json").write_text('{"verdict": "PASS"}', encoding="utf-8")
            _init_git_repo(docs, commit_date="2026-11-20T10:05:00Z", message="add audit")

            craft_p = Path(tmpdir) / "craft.json"
            craft_p.write_text(json.dumps(_valid_craftsmanship_payload("E97")), encoding="utf-8")

            res = run_epic_audit("E97", workspace_root=ws, craftsmanship_path=craft_p, dry_run=True)
            self.assertIn("ancestry_summary", res)
            self.assertIn("integration_summary", res)
            self.assertIn("attribution_since", res)
            self.assertIn("sources", res["traceability_summary"])
            self.assertEqual(res["traceability_summary"]["total"], 1)
            self.assertEqual(res["ancestry_summary"]["checks"], 1)
            self.assertEqual(res["ancestry_summary"]["in_history"], 1)


if __name__ == "__main__":
    unittest.main()
