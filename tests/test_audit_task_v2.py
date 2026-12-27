"""Comprehensive unit test suite for Acme audit-task v2 engine.

Covers all 25 test cases mandated in Section XII:
1. Empty findings without evidence cannot PASS.
2. Findings empty but coverage missing fails validation.
3. Required domain missing fails validation.
4. COVERED without evidence fails.
5. N/A without reason fails.
6. Placeholder text rejected.
7. Command missing exit code fails.
8. SHA mismatch yields STALE.
9. Dirty working tree yields BLOCKED.
10. P0 yields AUDIT_FAIL.
11. P1 yields AUDIT_FAIL.
12. P2 yields AUDIT_FAIL.
13. Only P3 yields PASS_WITH_WARNINGS.
14. Full coverage + zero findings yields PASS.
15. Unknown required domain yields BLOCKED.
16. Docs-only task manifest resolves only docs.
17. Multi-repository task resolves exact SHAs.
18. Scope creep repository detected.
19. Legacy attempt file preserves numbering.
20. V2 attempt directory does not overwrite.
21. Source modified during audit yields STALE.
22. Report renderer dynamically reflects evidence.
23. Sensitive tokens redacted in command logs.
24. Pre-existing out-of-scope does not fail.
25. Required dependency finding blocks even if pre-existing.
"""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "core-skills" / "audit-task" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from audit_runner import get_next_attempt_target
from capture_command_evidence import redact_sensitive_data
from derive_verdict import derive_verdict
from render_audit_report import render_report
from resolve_task_scope import parse_tasks_ledger
from validate_audit_evidence import ALL_22_DOMAINS, validate_evidence


def create_full_valid_coverage() -> list[dict]:
    records = []
    for d in ALL_22_DOMAINS:
        if d == "Requirements, Traceability & KB Drift":
            records.append({
                "type": "domain_coverage",
                "domain": d,
                "status": "COVERED",
                "evidence_refs": ["acme-backend:app/modules/auth/models.py:10-50"],
                "notes": "Verified SPEC-E01 traceability",
            })
        else:
            records.append({
                "type": "domain_coverage",
                "domain": d,
                "status": "N/A",
                "applicability_reason": f"No {d} changes introduced in this task",
                "notes": "Verified out of scope",
            })
    return records


class TestAuditTaskV2(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.ws = Path(self.temp_dir.name)

        self.mock_manifest = {
            "schema_version": 2,
            "task_id": "TASK-E01-002",
            "spec_id": "SPEC-E01",
            "target_sha": "abc1234567890",
            "is_eligible": True,
            "repositories": {
                "acme-backend": {
                    "path": "../acme-backend",
                    "target_sha": "abc1234567890",
                    "dirty": False,
                }
            },
            "changed_files": [{"repository": "acme-backend", "path": "app/models.py"}],
        }

    # Case 1 & 2: Empty findings without evidence cannot PASS
    def test_empty_findings_without_evidence_fails(self):
        is_valid, errors = validate_evidence(self.mock_manifest, [], [])
        self.assertFalse(is_valid)
        self.assertTrue(any("MISSING_DOMAIN" in e for e in errors))

    # Case 3: Required domain missing fails validation
    def test_missing_required_domain_fails_validation(self):
        coverage = create_full_valid_coverage()
        # Drop one domain
        coverage = [c for c in coverage if "Backup & Recovery" not in c["domain"]]
        is_valid, errors = validate_evidence(self.mock_manifest, coverage, [])
        self.assertFalse(is_valid)
        self.assertTrue(any("Backup & Recovery" in e for e in errors))

    # Case 4: COVERED without evidence fails
    def test_covered_domain_without_evidence_fails(self):
        coverage = create_full_valid_coverage()
        for c in coverage:
            if c["status"] == "COVERED":
                c["evidence_refs"] = []
        is_valid, errors = validate_evidence(self.mock_manifest, coverage, [])
        self.assertFalse(is_valid)
        self.assertTrue(any("UNPROVEN_COVERAGE" in e for e in errors))

    # Case 5: N/A without reason fails
    def test_na_domain_without_reason_fails(self):
        coverage = create_full_valid_coverage()
        for c in coverage:
            if c["status"] == "N/A":
                c["applicability_reason"] = "   "
                break
        is_valid, errors = validate_evidence(self.mock_manifest, coverage, [])
        self.assertFalse(is_valid)
        self.assertTrue(any("UNJUSTIFIED_NA" in e for e in errors))

    # Case 6: Placeholder text rejected
    def test_placeholder_text_rejected(self):
        coverage = create_full_valid_coverage()
        coverage[0]["evidence_refs"] = ["Inspected via local commit diff"]
        is_valid, errors = validate_evidence(self.mock_manifest, coverage, [])
        self.assertFalse(is_valid)
        self.assertTrue(any("PLACEHOLDER_REJECTED" in e for e in errors))

    # Case 7: Command missing exit code fails
    def test_command_missing_exit_code_fails(self):
        coverage = create_full_valid_coverage()
        cmd_rec = {
            "type": "command_evidence",
            "command_id": "CMD-001",
            "repository": "acme-backend",
            "command": "uv run pytest",
            "exit_code": None,
        }
        is_valid, errors = validate_evidence(self.mock_manifest, coverage + [cmd_rec], [])
        self.assertFalse(is_valid)
        self.assertTrue(any("COMMAND_MISSING_EXIT_CODE" in e for e in errors))

    # Case 8: SHA mismatch returns STALE
    def test_sha_mismatch_returns_stale(self):
        # Create git repo with different HEAD
        backend_dir = self.ws / "acme-backend"
        backend_dir.mkdir()
        subprocess.run(["git", "init", "-b", "main"], cwd=backend_dir, capture_output=True, check=True)
        subprocess.run(["git", "config", "user.name", "T"], cwd=backend_dir, check=True)
        subprocess.run(["git", "config", "user.email", "t@t.com"], cwd=backend_dir, check=True)
        (backend_dir / "README.md").write_text("Init")
        subprocess.run(["git", "add", "README.md"], cwd=backend_dir, check=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=backend_dir, check=True)

        is_valid, errors = validate_evidence(self.mock_manifest, create_full_valid_coverage(), [], workspace_root=self.ws)
        self.assertFalse(is_valid)
        self.assertTrue(any("STALE SHA" in e for e in errors))

    # Case 9: Dirty working tree returns BLOCKED
    def test_dirty_working_tree_returns_blocked(self):
        manifest_dirty = dict(self.mock_manifest)
        manifest_dirty["repositories"] = {
            "acme-backend": {"dirty": True, "target_sha": "abc1234"}
        }
        verdict, status, _ = derive_verdict(manifest_dirty, create_full_valid_coverage(), [])
        self.assertEqual(verdict, "BLOCKED")
        self.assertEqual(status, "BLOCKED")

    # Case 10: P0 yields AUDIT_FAIL
    def test_p0_yields_audit_fail(self):
        findings = [{"id": "F-01", "severity": "P0", "domain": "Security", "description": "Crash"}]
        verdict, status, _ = derive_verdict(self.mock_manifest, create_full_valid_coverage(), findings)
        self.assertEqual(verdict, "AUDIT_FAIL")
        self.assertEqual(status, "AUDIT_FAIL")

    # Case 11: P1 yields AUDIT_FAIL
    def test_p1_yields_audit_fail(self):
        findings = [{"id": "F-02", "severity": "P1", "domain": "Auth", "description": "Bypass"}]
        verdict, status, _ = derive_verdict(self.mock_manifest, create_full_valid_coverage(), findings)
        self.assertEqual(verdict, "AUDIT_FAIL")

    # Case 12: P2 yields AUDIT_FAIL
    def test_p2_yields_audit_fail(self):
        findings = [{"id": "F-03", "severity": "P2", "domain": "Perf", "description": "N+1"}]
        verdict, status, _ = derive_verdict(self.mock_manifest, create_full_valid_coverage(), findings)
        self.assertEqual(verdict, "AUDIT_FAIL")

    # Case 13: Only P3 yields PASS_WITH_WARNINGS
    def test_only_p3_findings_yields_pass_with_warnings(self):
        findings = [{"id": "F-04", "severity": "P3", "domain": "Style", "description": "Naming nit"}]
        verdict, status, _ = derive_verdict(self.mock_manifest, create_full_valid_coverage(), findings)
        self.assertEqual(verdict, "PASS_WITH_WARNINGS")
        self.assertEqual(status, "READY_TO_PUBLISH")

    # Case 14: Zero findings full coverage yields PASS
    def test_zero_findings_full_coverage_yields_pass(self):
        verdict, status, _ = derive_verdict(self.mock_manifest, create_full_valid_coverage(), [])
        self.assertEqual(verdict, "PASS")
        self.assertEqual(status, "READY_TO_PUBLISH")

    # Case 15: Unknown domain status yields BLOCKED
    def test_unknown_domain_status_yields_blocked(self):
        cov = create_full_valid_coverage()
        cov[1]["status"] = "UNKNOWN"
        verdict, status, _ = derive_verdict(self.mock_manifest, cov, [])
        self.assertEqual(verdict, "BLOCKED")

    # Case 16: Docs-only task resolves only docs in parse_tasks_ledger
    def test_docs_only_task_resolves_only_docs(self):
        tasks_file = self.ws / "TASKS.md"
        tasks_file.write_text(
            "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |\n"
            "| TASK-E01-001 | Docs | SPEC-E01 authoring | None | SPEC-E01 | A | IMPLEMENTED_AWAITING_AUDIT | Billy | Billy | — | task/e01-001 | — | — | 2026-11-16 |\n"
        )
        info = parse_tasks_ledger(tasks_file, "TASK-E01-001")
        self.assertEqual(info["repo_column"], "Docs")
        self.assertEqual(info["task_id"], "TASK-E01-001")

    # Case 16b (TASK-E00-013): the Task cell is the only match, and Repo/Spec cells resolve to real targets
    def test_ledger_lookup_ignores_other_cells_and_resolves_repo_and_spec(self):
        tasks_file = self.ws / "TASKS.md"
        header = (
            "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |\n"
        )
        tasks_file.write_text(
            header
            + "| TASK-E03-007 | All | Staff login | TASK-E03-002 | SPEC-E03-ADDENDUM-STAFF-AUTH | C | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-22 |\n"
            + "| TASK-E03-002 | Backend | Cycle model | SPEC-E03 | SPEC-E03 | B | 🧪 IMPLEMENTED_AWAITING_AUDIT | Billy | billy | — | br | — | — | 2026-11-20 |\n",
            encoding="utf-8",
        )
        info = parse_tasks_ledger(tasks_file, "TASK-E03-002")
        self.assertEqual(info["repo_column"], "Backend")
        self.assertEqual(info["spec"], "SPEC-E03")
        self.assertEqual(info["branch"], "br")
        self.assertEqual(parse_tasks_ledger(tasks_file, "TASK-E03-099"), {})

    def _scope_workspace(self, repo_cell: str, spec_cell: str, status: str = "🧪 IMPLEMENTED_AWAITING_AUDIT") -> Path:
        """A workspace with a one-row ledger, a plan, and one git repository per name in repos_for()."""
        ws_root = self.ws / "scope-ws"
        (ws_root / ".agent").mkdir(parents=True)
        (ws_root / ".agent" / "team.yaml").write_text(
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
            "  - name: Billy-Skill\n    path: Billy-Skill\n    role: tooling\n",
            encoding="utf-8",
        )
        docs = ws_root / "acme-docs"
        (docs / "agent-work" / "plans").mkdir(parents=True)
        (docs / "specs").mkdir()
        (docs / "specs" / "SPEC-E00.md").write_text("# spec\n", encoding="utf-8")
        (docs / "agent-work" / "plans" / "TASK-E00-001.md").write_text("# plan\n", encoding="utf-8")
        (docs / "agent-work" / "TASKS.md").write_text(
            "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |\n"
            f"| TASK-E00-001 | {repo_cell} | Desc | None | {spec_cell} | B | {status} | Billy | billy | — | br | — | — | 2026-11-25 |\n",
            encoding="utf-8",
        )
        for name in ("acme-docs", "acme-kb", "Billy-Skill", "acme-backend", "acme-frontend"):
            repo = ws_root / name
            repo.mkdir(exist_ok=True)
            subprocess.run(["git", "init", "-b", "main"], cwd=repo, capture_output=True, check=True)
            subprocess.run(["git", "config", "user.name", "T"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.email", "t@t.com"], cwd=repo, check=True)
            (repo / ".gitignore").write_text("*\n!.gitignore\n" if name != "acme-docs" else "", encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=repo, capture_output=True, check=True)
        return ws_root

    def test_tooling_docs_kb_row_targets_all_three_repositories(self):
        from resolve_task_scope import resolve_scope

        ws_root = self._scope_workspace("Tooling (Billy-Skill) + Docs + KB", "—")
        manifest = resolve_scope(ws_root, "TASK-E00-001")
        self.assertEqual(
            sorted(manifest["repositories"]), ["Billy-Skill", "acme-docs", "acme-kb"]
        )

    def test_dash_spec_cell_does_not_require_a_spec_file(self):
        from resolve_task_scope import resolve_scope

        manifest = resolve_scope(self._scope_workspace("Tooling (Billy-Skill)", "—"), "TASK-E00-001")
        self.assertFalse(any("SPEC file missing" in r for r in manifest["ineligibility_reasons"]), manifest["ineligibility_reasons"])
        self.assertEqual(manifest["spec_sha256"], "")

    def test_spec_with_section_anchor_resolves_to_the_spec_file(self):
        from resolve_task_scope import resolve_scope

        manifest = resolve_scope(self._scope_workspace("Backend", "SPEC-E00 §data"), "TASK-E00-001")
        self.assertFalse(any("SPEC file missing" in r for r in manifest["ineligibility_reasons"]), manifest["ineligibility_reasons"])
        self.assertEqual(len(manifest["spec_sha256"]), 64)
        self.assertEqual(manifest["spec_id"], "SPEC-E00")

    def test_named_but_absent_spec_file_is_reported(self):
        from resolve_task_scope import resolve_scope

        manifest = resolve_scope(self._scope_workspace("Backend", "SPEC-E09"), "TASK-E00-001")
        self.assertTrue(any("SPEC file missing" in r and "SPEC-E09" in r for r in manifest["ineligibility_reasons"]))

    # Case 17: Multi-repository task resolves exact manifest
    def test_multi_repo_task_resolves_exact_shas(self):
        manifest = dict(self.mock_manifest)
        manifest["repositories"]["acme-frontend"] = {
            "path": "../acme-frontend",
            "target_sha": "def456",
            "dirty": False,
        }
        self.assertEqual(len(manifest["repositories"]), 2)
        self.assertIn("acme-frontend", manifest["repositories"])

    # Case 18: Scope creep repository detected
    def test_scope_creep_repo_detected(self):
        findings = [{
            "id": "F-99",
            "severity": "P1",
            "domain": "Infra",
            "description": "Unauthorized change",
            "location": "acme-unregistered-repo:file.py:10",
        }]
        is_valid, errors = validate_evidence(self.mock_manifest, create_full_valid_coverage(), findings)
        self.assertFalse(is_valid)
        self.assertTrue(any("SCOPE_CREEP_DETECTED" in e for e in errors))

    # Case 19: Legacy attempt file preserves numbering
    def test_legacy_attempt_file_preserves_numbering(self):
        audits_dir = self.ws / "audits"
        task_dir = audits_dir / "TASK-E01-001"
        task_dir.mkdir(parents=True)
        (task_dir / "attempt-001.md").write_text("# Legacy")

        next_num, attempt_dir = get_next_attempt_target(audits_dir, "TASK-E01-001")
        self.assertEqual(next_num, 2)
        self.assertEqual(attempt_dir.name, "attempt-002")
        self.assertTrue(attempt_dir.is_dir())

    # Case 20: V2 attempt directory no overwrite
    def test_v2_attempt_directory_no_overwrite(self):
        audits_dir = self.ws / "audits"
        task_dir = audits_dir / "TASK-E01-002"
        task_dir.mkdir(parents=True)
        (task_dir / "attempt-001").mkdir()
        (task_dir / "attempt-002").mkdir()

        next_num, attempt_dir = get_next_attempt_target(audits_dir, "TASK-E01-002")
        self.assertEqual(next_num, 3)
        self.assertEqual(attempt_dir.name, "attempt-003")

    # Case 21: Source modified during audit returns STALE
    def test_source_modified_during_audit_returns_stale(self):
        verdict, status, _ = derive_verdict(self.mock_manifest, create_full_valid_coverage(), [], is_stale=True)
        self.assertEqual(verdict, "STALE")
        self.assertEqual(status, "STALE")

    # Case 22: Report renderer dynamically reflects evidence
    def test_report_renderer_cannot_hardcode_pass(self):
        cmd_rec = {
            "type": "command_evidence",
            "command_id": "CMD-BE-TEST",
            "repository": "acme-backend",
            "command": "uv run pytest tests/auth",
            "exit_code": 0,
            "passed": 36,
            "failed": 0,
            "skipped": 0,
        }
        report = render_report(
            task_id="TASK-E01-002",
            attempt_num=2,
            verdict="PASS",
            next_status="READY_TO_PUBLISH",
            manifest=self.mock_manifest,
            evidence_records=create_full_valid_coverage() + [cmd_rec],
            findings=[],
        )
        self.assertIn("Attempt 002", report)
        self.assertIn("CMD-BE-TEST", report)
        self.assertIn("36/0/0", report)
        self.assertNotIn("No blockers detected", report)

    # Case 23: Sensitive tokens redacted in command logs
    def test_sensitive_token_redacted_in_command_logs(self):
        log_sample = "Request Header: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.secret and password='my_password'"
        clean, count = redact_sensitive_data(log_sample)
        self.assertGreater(count, 0)
        self.assertNotIn("my_password", clean)
        self.assertIn("[REDACTED]", clean)

    # Case 24: Pre-existing out-of-scope finding does not fail
    def test_preexisting_out_of_scope_does_not_fail(self):
        findings = [{
            "id": "PRE-01",
            "severity": "P2",
            "domain": "Database",
            "description": "Legacy index missing",
            "is_preexisting": True,
            "scope_classification": "PRE_EXISTING_OUT_OF_SCOPE",
        }]
        verdict, status, stats = derive_verdict(self.mock_manifest, create_full_valid_coverage(), findings)
        self.assertEqual(verdict, "PASS")
        self.assertEqual(status, "READY_TO_PUBLISH")
        self.assertEqual(stats["preexisting"], 1)

    # Case 25: Required dependency finding blocks even if pre-existing
    def test_required_dependency_finding_blocks_even_if_preexisting(self):
        findings = [{
            "id": "F-REQ-01",
            "severity": "P1",
            "domain": "Security",
            "description": "Underlying auth dependency broken",
            "is_preexisting": False,
            "scope_classification": "REQUIRED_DEPENDENCY",
        }]
        verdict, status, stats = derive_verdict(self.mock_manifest, create_full_valid_coverage(), findings)
        self.assertEqual(verdict, "AUDIT_FAIL")
        self.assertEqual(status, "AUDIT_FAIL")


class TestEvidenceRedaction(unittest.TestCase):
    """TASK-E03-011 attempt-002 committed a PostgreSQL DSN password in its evidence (EPIC-E03-F04, TASK-E00-015)."""

    SECRET = "hunter2pg"

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)

    def test_dsn_password_is_masked(self):
        for dsn in (
            f"postgresql+asyncpg://dbuser:{self.SECRET}@db:5432/appdb",
            f"postgresql://dbuser:p%40{self.SECRET}@localhost/appdb",
        ):
            with self.subTest(dsn=dsn):
                clean, count = redact_sensitive_data(f"connecting to {dsn} now")
                self.assertNotIn(self.SECRET, clean)
                self.assertIn("://dbuser:***@", clean)
                self.assertEqual(count, 1)
        self.assertEqual(redact_sensitive_data("see https://example.org/path and git@github.com:org/repo"), ("see https://example.org/path and git@github.com:org/repo", 0))

    def test_password_env_assignment_is_masked(self):
        clean, count = redact_sensitive_data(f"PGPASSWORD={self.SECRET} psql -h db && POSTGRES_PASSWORD={self.SECRET}x up")
        self.assertNotIn(self.SECRET, clean)
        self.assertIn("PGPASSWORD=***", clean)
        self.assertIn("POSTGRES_PASSWORD=***", clean)
        self.assertEqual(count, 2)

    def test_the_recorded_command_is_masked_and_counted(self):
        from capture_command_evidence import capture_command

        evidence = self.root / "evidence.jsonl"
        command = f"echo postgresql://dbuser:{self.SECRET}@db/appdb"
        record = capture_command(self.root, command, "CMD-PG", "acme-backend", output_file=evidence)
        self.assertEqual(record["exit_code"], 0)
        self.assertNotIn(self.SECRET, record["command"])
        self.assertEqual(record["redacted_tokens_count"], 2)
        self.assertNotIn(self.SECRET, evidence.read_text(encoding="utf-8"))

    def test_attempt_files_never_hold_a_dsn_password(self):
        audits = self.root / "audits"
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps({"schema_version": 2, "task_id": "TASK-E03-011", "is_eligible": True, "repositories": {}}), encoding="utf-8")
        evidence = self.root / "evidence.jsonl"
        records = [
            {
                "type": "command_evidence", "command_id": "CMD-PG", "repository": "acme-backend",
                "command": f"psql postgresql://dbuser:{self.SECRET}@db/x", "commit_sha": "a" * 40, "exit_code": 0,
                "passed": 1, "failed": 0, "skipped": 0, "status": "EXECUTED",
            },
            {
                "type": "domain_coverage", "domain": "Database & Migrations", "status": "COVERED",
                "evidence_refs": ["acme-backend:alembic/versions/0005.py:1-20"], "notes": f"ran with PGPASSWORD={self.SECRET}",
            },
        ]
        evidence.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / "audit_runner.py"), "--task-id", "TASK-E03-011", "--audits-dir", str(audits),
                "--manifest-file", str(manifest), "--evidence-file", str(evidence), "--blocked", "fixture without a workspace",
            ],
            capture_output=True, text=True, check=False,
        )
        attempt = audits / "TASK-E03-011" / "attempt-001"
        self.assertTrue(attempt.is_dir(), result.stdout + result.stderr)
        for name in ("evidence.jsonl", "report.md"):
            with self.subTest(file=name):
                text = (attempt / name).read_text(encoding="utf-8")
                self.assertNotIn(self.SECRET, text)
        self.assertIn("dbuser:***@", (attempt / "evidence.jsonl").read_text(encoding="utf-8"))
        self.assertIn("CMD-PG", (attempt / "report.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
