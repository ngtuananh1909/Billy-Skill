"""Unit tests for the shared workspace_state helpers (TASK-E00-013, Task 1).

Covers ledger row matching, Repo/Spec cell resolution, DECISIONS digest binding,
plan header parsing, git helpers (renames, quoted paths, deletions, untracked files)
and the single is_preexisting predicate.
"""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "core-skills" / "audit-task" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import workspace_state as ws  # noqa: E402

HEADER = (
    "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | "
    "Branch | Audit Status | Test evidence | Updated | Chi tiết & Đầu ra (VI) |"
)
SEPARATOR = "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"


def ledger_row(task_id, repo="Backend", depends="None", spec="SPEC-E01", status="📥 BACKLOG", branch="—"):
    return (
        f"| {task_id} | {repo} | Desc | {depends} | {spec} | B | {status} | Billy | billy | — | "
        f"{branch} | — | — | 2026-11-25 | Mô tả |"
    )


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr}")
    return result.stdout.strip()


def init_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-b", "main")
    git(path, "config", "user.name", "Tester")
    git(path, "config", "user.email", "tester@test.local")
    return path


def commit_all(repo: Path, message: str) -> str:
    git(repo, "add", "-A")
    git(repo, "commit", "-m", message)
    return git(repo, "rev-parse", "HEAD")


class TestLedgerRows(unittest.TestCase):
    def test_find_task_row_matches_only_the_task_cell(self):
        text = "\n".join(
            [
                HEADER,
                SEPARATOR,
                ledger_row("TASK-E03-007", repo="All", depends="TASK-E03-002"),
                ledger_row("TASK-E03-002", repo="Backend"),
            ]
        )
        row = ws.find_task_row(text, "TASK-E03-002")
        self.assertIsNotNone(row)
        self.assertEqual(row.task_id, "TASK-E03-002")
        self.assertEqual(row.repo, "Backend")

    def test_find_task_row_returns_none_when_id_only_appears_in_other_cells(self):
        text = "\n".join([HEADER, SEPARATOR, ledger_row("TASK-E03-007", depends="TASK-E03-002")])
        self.assertIsNone(ws.find_task_row(text, "TASK-E03-002"))

    def test_columns_follow_the_header_not_fixed_positions(self):
        reordered = (
            "| Task | Status | Repo | Description | Depends on | Spec | Gate | Lead | Assignee | "
            "Support | Branch | Audit Status | Test evidence | Updated |"
        )
        line = "| TASK-E01-002 | ✅ DONE | Backend | Desc | None | SPEC-E01 | B | Billy | billy | — | br | — | — | 2026-11-25 |"
        row = ws.find_task_row("\n".join([reordered, SEPARATOR, line]), "TASK-E01-002")
        self.assertEqual(row.status, "DONE")
        self.assertEqual(row.repo, "Backend")
        self.assertEqual(row.columns["status"], 2)
        self.assertEqual(row.columns["repo"], 3)

    def test_headerless_rows_use_the_default_column_order(self):
        row = ws.find_task_row(ledger_row("TASK-E01-002", status="✅ DONE"), "TASK-E01-002")
        self.assertEqual(row.status, "DONE")
        self.assertEqual(row.columns["status"], 7)
        self.assertEqual(row.columns["branch"], 11)

    def test_each_epic_section_header_is_respected(self):
        text = "\n".join(
            [
                HEADER,
                SEPARATOR,
                "## E00 — Foundation",
                HEADER,
                SEPARATOR,
                ledger_row("TASK-E00-001", branch="b-001"),
            ]
        )
        self.assertEqual(ws.find_task_row(text, "TASK-E00-001").branch, "b-001")

    def test_fourteen_column_ledger_without_the_vietnamese_column(self):
        header = HEADER.rsplit("|", 2)[0] + "|"
        line = "| TASK-E01-001 | Docs | Desc | None | SPEC-E01 | A | IMPLEMENTED_AWAITING_AUDIT | Billy | Billy | — | task/e01-001 | — | — | 2026-11-16 |"
        row = ws.find_task_row("\n".join([header, SEPARATOR[:-4], line]), "TASK-E01-001")
        self.assertEqual(row.status, "IMPLEMENTED_AWAITING_AUDIT")
        self.assertEqual(row.branch, "task/e01-001")

    def test_normalize_status_handles_icons_backticks_and_variation_selectors(self):
        self.assertEqual(ws.normalize_status("🧪 IMPLEMENTED_AWAITING_AUDIT"), "IMPLEMENTED_AWAITING_AUDIT")
        self.assertEqual(ws.normalize_status("`✅ DONE`"), "DONE")
        self.assertEqual(ws.normalize_status("⏭️ MERGED"), "MERGED")
        self.assertEqual(ws.normalize_status("⏸️ PAUSED"), "PAUSED")
        self.assertEqual(ws.normalize_status(""), "BACKLOG")
        self.assertEqual(ws.normalize_status("—"), "BACKLOG")

    def test_merged_status_is_rejected_by_task_validator_and_excluded_by_scan_tasks(self):
        import importlib.util

        def load_core_module(module_name: str, path: Path):
            spec = importlib.util.spec_from_file_location(module_name, path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module

        tv = load_core_module(
            "_core_task_validator_merged_test",
            REPO_ROOT / "core-skills" / "pick-task" / "scripts" / "task_validator.py",
        )
        st = load_core_module(
            "_core_scan_tasks_merged_test",
            REPO_ROOT / "core-skills" / "auto-task" / "scripts" / "scan_tasks.py",
        )

        with tempfile.TemporaryDirectory() as tmp:
            ws_dir = Path(tmp) / "ws"
            (ws_dir / ".agent").mkdir(parents=True, exist_ok=True)
            (ws_dir / ".agent" / "member.local.yaml").write_text("member_id: billy\n", encoding="utf-8")
            tasks_file = ws_dir / "acme-docs" / "agent-work" / "TASKS.md"
            tasks_file.parent.mkdir(parents=True)
            (ws_dir / ".agent").mkdir(parents=True, exist_ok=True)
            (ws_dir / ".agent" / "team.yaml").write_text(
                "project_name: Acme\nproject_slug: acme\ntopology: multi-repo\ndocs_root: acme-docs\n"
                "repositories:\n  - name: acme-docs\n    path: acme-docs\n    role: docs\n",
                encoding="utf-8",
            )
            tasks_file.write_text(
                "\n".join(
                    [
                        HEADER,
                        SEPARATOR,
                        ledger_row("TASK-E06-003", status="📥 BACKLOG"),
                        ledger_row("TASK-E06-004", status="⏭️ MERGED"),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            claim = tv.validate_task_claim("TASK-E06-004", tasks_file, member_id="billy")
            self.assertFalse(claim["valid"])
            self.assertEqual(claim["verdict"], "MERGED")
            report = st.scan_workspace(ws_dir, member_id="billy", epic_filter="E06")
            self.assertTrue(report["ok"])
            self.assertEqual(report["summary"]["merged"], 1)
            all_listed = [
                item["task_id"]
                for bucket in ("mid_flight", "eligible", "needs_check", "blocked")
                for item in report[bucket]
            ]
            self.assertEqual(all_listed, ["TASK-E06-003"])

    def test_parse_task_rows_returns_every_row_in_order(self):
        text = "\n".join(
            [HEADER, SEPARATOR, ledger_row("TASK-E00-001"), ledger_row("TASK-E00-002")]
        )
        self.assertEqual([r.task_id for r in ws.parse_task_rows(text)], ["TASK-E00-001", "TASK-E00-002"])

    def test_details_cell_is_exposed_when_the_header_names_it(self):
        row = ws.find_task_row("\n".join([HEADER, SEPARATOR, ledger_row("TASK-E00-001")]), "TASK-E00-001")
        self.assertEqual(row.details, "Mô tả")
        self.assertEqual(row.columns["details"], 15)

    def test_details_is_empty_for_a_ledger_without_that_column(self):
        header = HEADER.rsplit("|", 2)[0] + "|"
        line = "| TASK-E01-001 | Docs | Desc | None | SPEC-E01 | A | IMPLEMENTED_AWAITING_AUDIT | Billy | Billy | — | b | — | — | 2026-11-16 |"
        self.assertEqual(ws.find_task_row("\n".join([header, SEPARATOR[:-4], line]), "TASK-E01-001").details, "")

    def test_find_task_row_reads_a_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "TASKS.md"
            path.write_text("\n".join([HEADER, SEPARATOR, ledger_row("TASK-E00-001")]), encoding="utf-8")
            self.assertEqual(ws.find_task_row(path, "TASK-E00-001").task_id, "TASK-E00-001")

    def test_adhoc_hash_task_ids_are_parsed_and_matched(self):
        valid_ids = [
            "TASK-AD-20261220-a1b2",
            "TASK-BUG-20261220-0f9a",
            "TASK-HF-20261220-dead",
            "TASK-CH-20261220-beef",
        ]
        invalid_ids = [
            "TASK-XX-20261220-a1b2",
            "TASK-AD-20261220-a1b2c",
            "TASK-AD-2026122-a1b2",
        ]
        lines = [HEADER, SEPARATOR, *(ledger_row(tid) for tid in valid_ids + invalid_ids)]
        rows = ws.parse_task_rows("\n".join(lines))
        self.assertEqual([r.task_id for r in rows], valid_ids)
        self.assertEqual(ws.find_task_row("\n".join(lines), "task-bug-20261220-0f9a").task_id, "TASK-BUG-20261220-0f9a")

    def test_eighteen_column_ledger_populates_task_name_sprint_and_manual_test(self):
        header_18 = (
            "| Task | Tên task | Sprint | Repo | Description | Depends on | Spec | Gate | Status | "
            "Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated | "
            "Chi tiết & Đầu ra (VI) | Manual test (VI) |"
        )
        sep_18 = "|" + "---|" * 18
        row_18 = (
            "| TASK-AD-20261220-a1b2 | Sửa lỗi đăng nhập | S2 | Backend | Fix 401 | None | SPEC-E01 | B | "
            "📥 BACKLOG | Billy | billy | — | — | — | — | 2026-12-20 | Chi tiết | Đăng nhập lại |"
        )
        row = ws.find_task_row("\n".join([header_18, sep_18, row_18]), "TASK-AD-20261220-a1b2")
        self.assertIsNotNone(row)
        self.assertEqual(row.task_name, "Sửa lỗi đăng nhập")
        self.assertEqual(row.sprint, "S2")
        self.assertEqual(row.manual_test, "Đăng nhập lại")
        self.assertEqual(row.details, "Chi tiết")
        self.assertEqual(row.repo, "Backend")
        self.assertEqual(row.status, "BACKLOG")
        # English header variants work too.
        header_en = header_18.replace("Tên task", "Task Name").replace("Manual test (VI)", "Manual test")
        row_en = ws.find_task_row("\n".join([header_en, sep_18, row_18]), "TASK-AD-20261220-a1b2")
        self.assertEqual(row_en.task_name, "Sửa lỗi đăng nhập")
        self.assertEqual(row_en.manual_test, "Đăng nhập lại")
        # DEFAULT_COLUMNS 1..15 remain unchanged.
        self.assertEqual(ws.DEFAULT_COLUMNS["task"], 1)
        self.assertEqual(ws.DEFAULT_COLUMNS["status"], 7)
        self.assertEqual(ws.DEFAULT_COLUMNS["updated"], 14)
        self.assertEqual(ws.DEFAULT_COLUMNS["details"], 15)
        self.assertEqual(len(ws.DEFAULT_COLUMNS), 15)


class TestRepoAndSpecCells(unittest.TestCase):
    def _cfg(self) -> ws.ProjectConfig:
        return ws.ProjectConfig(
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
                ws.RepoConfig(name="acme-ai", path="acme-ai", role="ai"),
                ws.RepoConfig(name="acme-docs", path="acme-docs", role="docs"),
                ws.RepoConfig(name="acme-kb", path="acme-kb", role="kb"),
                ws.RepoConfig(name="Billy-Skill", path="Billy-Skill", role="tooling"),
            ],
            source="team_yaml",
        )

    def test_repos_for_real_ledger_values(self):
        cfg = self._cfg()
        cases = {
            "Backend": ["acme-backend"],
            "Frontend": ["acme-frontend"],
            "Gateway": ["acme-gateway"],
            "Backend+Frontend": ["acme-backend", "acme-frontend"],
            "All": ["acme-backend", "acme-frontend", "acme-gateway", "acme-ai", "acme-docs", "Billy-Skill"],
            "Primary repo": ["acme-docs"],
            "KB (acme-kb)": ["acme-kb"],
            "Tooling (Billy-Skill)": ["Billy-Skill"],
            "Tooling (Billy-Skill) + Docs + KB": ["acme-docs", "acme-kb", "Billy-Skill"],
            "AI": ["acme-ai"],
            "Gateway + Backend": ["acme-backend", "acme-gateway"],
            "Primary repo + KB": ["acme-kb"],
            "Email": ["acme-docs"],
            "": ["acme-docs"],
            "Something unknown": ["acme-docs"],
        }
        for cell, expected in cases.items():
            with self.subTest(cell=cell):
                self.assertEqual(sorted(ws.repos_for(cell, config=cfg)), sorted(expected))

    def test_all_is_matched_as_a_word_only(self):
        self.assertEqual(ws.repos_for("Install", config=self._cfg()), ["acme-docs"])

    def test_spec_ids_for_real_ledger_values(self):
        cases = {
            "SPEC-E01": ["SPEC-E01"],
            "SPEC-E00 §data": ["SPEC-E00"],
            "SPEC-E03-ADDENDUM-ACCOUNT-PURGE": ["SPEC-E03-ADDENDUM-ACCOUNT-PURGE"],
            "SPEC-E02-ADDENDUM-LAST-ADMIN-CONTINUITY": ["SPEC-E02-ADDENDUM-LAST-ADMIN-CONTINUITY"],
            "SPEC-E01; SPEC-E02": ["SPEC-E01", "SPEC-E02"],
            "—": [],
            "-": [],
            "None": [],
            "": [],
            "TBD (SPEC-E15)": [],
        }
        for cell, expected in cases.items():
            with self.subTest(cell=cell):
                self.assertEqual(ws.spec_ids(cell), expected)

    def test_spec_paths_point_into_the_specs_folder(self):
        docs = Path("/tmp/docs")
        self.assertEqual(ws.spec_paths("SPEC-E00 §data", docs), [docs / "specs" / "SPEC-E00.md"])
        self.assertEqual(ws.spec_paths("—", docs), [])


class TestDigestBinding(unittest.TestCase):
    DIGEST_A = "a" * 64
    DIGEST_B = "b" * 64
    DECISIONS = (
        "### DEC-AW-016 — Approval of Implementation Plan TASK-E02-004 (Gate B)\n"
        "- **Decision**: APPROVED with exact byte-verified `plan_content_sha256: " + "a" * 64 + "` (bound externally).\n"
        "\n"
        "### DEC-AW-017 — Approval of SPEC\n"
        "- **Decision**: APPROVED with `spec_content_sha256: " + "B" * 64 + "`.\n"
        "\n"
        "### DEC-AW-042 — Batch\n"
        "    - `TASK-E00-009`: `plan_content_sha256: " + "c" * 64 + "`\n"
    )

    def test_finds_the_plan_binding_and_returns_the_dec_id(self):
        self.assertEqual(ws.find_digest_binding(self.DECISIONS, "plan", self.DIGEST_A), "DEC-AW-016")

    def test_digest_comparison_ignores_case(self):
        self.assertEqual(ws.find_digest_binding(self.DECISIONS, "spec", self.DIGEST_B), "DEC-AW-017")

    def test_kind_must_match(self):
        self.assertIsNone(ws.find_digest_binding(self.DECISIONS, "spec", self.DIGEST_A))

    def test_binding_inside_a_batch_entry(self):
        self.assertEqual(ws.find_digest_binding(self.DECISIONS, "plan", "c" * 64), "DEC-AW-042")

    def test_unknown_digest_returns_none(self):
        self.assertIsNone(ws.find_digest_binding(self.DECISIONS, "plan", "d" * 64))

    def test_empty_digest_never_matches(self):
        self.assertIsNone(ws.find_digest_binding(self.DECISIONS, "plan", ""))

    def test_duplicate_heading_ids_are_both_searched(self):
        text = (
            "### DEC-AW-030 — first\n- `plan_content_sha256: " + "a" * 64 + "`\n\n"
            "### DEC-AW-030 — second\n- `plan_content_sha256: " + "e" * 64 + "`\n"
        )
        self.assertEqual(ws.find_digest_binding(text, "plan", "e" * 64), "DEC-AW-030")


class TestSpecApprovalState(unittest.TestCase):
    DIGEST = "1" * 64
    OTHER = "2" * 64
    DECISIONS = (
        "### DEC-AW-003 — SPEC-E00 approved (Gate A)\n"
        "- **Decision**: APPROVED as written.\n\n"
        "### DEC-AW-007 — Approval of SPEC-E01 (Gate A)\n"
        "- **Decision**: APPROVED by Billy.\n\n"
        "### DEC-AW-008 — Approval of SPEC-E02 (Gate A — Re-confirmed with External Digest Binding)\n"
        "- **Decision**: APPROVED with `spec_content_sha256: " + "1" * 64 + "`.\n\n"
        "### DEC-AW-042 — Remediation batch\n"
        "- `spec_content_sha256: " + "3" * 64 + "` binds specs/SPEC-E02-ADDENDUM-LAST-ADMIN-CONTINUITY.md\n\n"
        "### DEC-AW-044 — Approval of SPEC-E03-ADDENDUM-ACCOUNT-PURGE (Gate A)\n"
        "- `spec_content_sha256: " + "4" * 64 + "`\n"
    )

    def test_exact_digest_is_bound_even_when_the_heading_names_another_spec(self):
        self.assertEqual(
            ws.spec_approval_state(self.DECISIONS, "SPEC-E02-ADDENDUM-LAST-ADMIN-CONTINUITY", "3" * 64),
            ("BOUND", "DEC-AW-042"),
        )

    def test_current_digest_matching_the_recorded_one_is_bound(self):
        self.assertEqual(ws.spec_approval_state(self.DECISIONS, "SPEC-E02", self.DIGEST), ("BOUND", "DEC-AW-008"))

    def test_spec_changed_after_approval_is_not_confused_with_a_legacy_spec(self):
        state, dec = ws.spec_approval_state(self.DECISIONS, "SPEC-E02", self.OTHER)
        self.assertEqual((state, dec), ("CHANGED_AFTER_APPROVAL", "DEC-AW-008"))

    def test_spec_approved_before_digest_binding_is_legacy(self):
        self.assertEqual(ws.spec_approval_state(self.DECISIONS, "SPEC-E00", self.OTHER), ("LEGACY_UNBOUND", "DEC-AW-003"))
        self.assertEqual(ws.spec_approval_state(self.DECISIONS, "SPEC-E01", self.OTHER), ("LEGACY_UNBOUND", "DEC-AW-007"))

    def test_spec_without_any_approval_entry_is_not_approved(self):
        self.assertEqual(ws.spec_approval_state(self.DECISIONS, "SPEC-E09", self.OTHER), ("NOT_APPROVED", ""))

    def test_a_longer_spec_id_does_not_count_for_its_prefix(self):
        state, _ = ws.spec_approval_state(self.DECISIONS, "SPEC-E03", self.OTHER)
        self.assertEqual(state, "NOT_APPROVED")

    def test_missing_spec_file_has_no_digest_and_is_not_approved(self):
        self.assertEqual(ws.spec_approval_state(self.DECISIONS, "SPEC-E02", "")[0], "CHANGED_AFTER_APPROVAL")

    def test_hash_decision_id_requires_digest_and_never_counts_as_legacy(self):
        text = (
            "### DEC-AW-20261220-a1b2 — Approval of SPEC-E10 (Gate A)\n"
            "- **Decision**: APPROVED with `spec_content_sha256: " + "5" * 64 + "`.\n\n"
            "### DEC-AW-20261220-0001 — Approval of SPEC-E11 (Gate A)\n"
            "- **Decision**: APPROVED without digest.\n\n"
            "### DEC-AW-20261220-a1b2c — Approval of SPEC-E12 (Gate A)\n"
            "- **Decision**: malformed 5-hex id should be ignored.\n"
        )
        self.assertEqual(ws.spec_approval_state(text, "SPEC-E10", "5" * 64), ("BOUND", "DEC-AW-20261220-a1b2"))
        self.assertEqual(ws.spec_approval_state(text, "SPEC-E10", self.OTHER), ("CHANGED_AFTER_APPROVAL", "DEC-AW-20261220-a1b2"))
        self.assertEqual(ws.spec_approval_state(text, "SPEC-E11", self.OTHER), ("UNBOUND_AFTER_BINDING", "DEC-AW-20261220-0001"))
        self.assertEqual(ws.spec_approval_state(text, "SPEC-E12", self.OTHER), ("NOT_APPROVED", ""))
        self.assertEqual(ws.find_digest_binding(text, "spec", "5" * 64), "DEC-AW-20261220-a1b2")


class TestPlanHeader(unittest.TestCase):
    def test_front_matter_is_parsed_into_typed_fields(self):
        text = (
            "---\n"
            "task_id: TASK-E00-013\n"
            "classification: HEAVY\n"
            "repos: Billy-Skill, acme-docs\n"
            "declared_files: Billy-Skill:core-skills/**, acme-docs:AGENTS.md\n"
            "kb_impact: UPDATE_REQUIRED\n"
            "kb_files: acme-kb:GLOSSARY.md\n"
            "new_dependencies: none\n"
            "pg_container: not_needed\n"
            "---\n\n# Plan\n"
        )
        header = ws.read_plan_header(text)
        self.assertTrue(header.has_header)
        self.assertEqual(header.task_id, "TASK-E00-013")
        self.assertEqual(header.classification, "HEAVY")
        self.assertEqual(header.repos, ["Billy-Skill", "acme-docs"])
        self.assertEqual(header.declared_files, ["Billy-Skill:core-skills/**", "acme-docs:AGENTS.md"])
        self.assertEqual(header.kb_impact, "UPDATE_REQUIRED")
        self.assertEqual(header.kb_files, ["acme-kb:GLOSSARY.md"])
        self.assertEqual(header.new_dependencies, "none")
        self.assertEqual(header.pg_container, "not_needed")

    def test_legacy_plan_falls_back_to_the_kb_impact_line(self):
        text = "# Implementation Plan\n\n```text\nKB Impact: VERIFY_ONLY\nAffected KB IDs/files: none\n```\n"
        header = ws.read_plan_header(text)
        self.assertFalse(header.has_header)
        self.assertEqual(header.kb_impact, "VERIFY_ONLY")
        self.assertEqual(header.declared_files, [])
        self.assertEqual(header.classification, "")

    def test_plan_without_any_kb_impact_returns_empty(self):
        header = ws.read_plan_header("# Plan\nNo header here.\n")
        self.assertEqual(header.kb_impact, "")

    def test_unterminated_front_matter_is_treated_as_no_header(self):
        header = ws.read_plan_header("---\ntask_id: TASK-X\nno closing marker\n")
        self.assertFalse(header.has_header)

    def test_dash_rule_later_in_the_file_is_not_front_matter(self):
        header = ws.read_plan_header("# Title\n\n---\nclassification: HEAVY\n---\n")
        self.assertFalse(header.has_header)


class TestGitHelpers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = init_repo(Path(self.tmp.name) / "repo")
        (self.repo / "a.txt").write_text("a\n", encoding="utf-8")
        (self.repo / "keep.py").write_text("x = 1\n", encoding="utf-8")
        self.base = commit_all(self.repo, "base")

    def test_head_sha_and_clean_tree(self):
        self.assertEqual(ws.head_sha(self.repo), self.base)
        self.assertTrue(ws.is_clean(self.repo))

    def test_untracked_file_makes_tree_dirty_unless_ignored(self):
        claims = self.repo / "agent-work" / "claims"
        claims.mkdir(parents=True)
        (claims / "TASK-X.json").write_text("{}", encoding="utf-8")
        self.assertFalse(ws.is_clean(self.repo))
        self.assertTrue(ws.is_clean(self.repo, ignore=["agent-work/claims/*.json"]))

    def test_dirty_paths_lists_changes_outside_the_ignore_patterns(self):
        (self.repo / "a.txt").write_text("changed\n", encoding="utf-8")
        claims = self.repo / "agent-work" / "claims"
        claims.mkdir(parents=True)
        (claims / "TASK-X.json").write_text("{}", encoding="utf-8")
        self.assertEqual(
            sorted(ws.dirty_paths(self.repo, ignore=["agent-work/claims/*.json"])), ["a.txt"]
        )
        self.assertEqual(
            sorted(ws.dirty_paths(self.repo)), ["a.txt", "agent-work/claims/TASK-X.json"]
        )

    def test_head_sha_of_a_non_repository_is_empty(self):
        with tempfile.TemporaryDirectory() as other:
            self.assertEqual(ws.head_sha(Path(other)), "")

    def test_committed_changes_cover_add_modify_delete_and_rename(self):
        git(self.repo, "switch", "-c", "task")
        (self.repo / "a.txt").write_text("a changed\n", encoding="utf-8")
        (self.repo / "keep.py").unlink()
        (self.repo / "new file.md").write_text("new\n", encoding="utf-8")
        (self.repo / "Tiếng Việt.md").write_text("xin chào\n", encoding="utf-8")
        head = commit_all(self.repo, "task work")
        changes = {c.path: c for c in ws.committed_changes(self.repo, self.base, head)}
        self.assertEqual(changes["a.txt"].change_type, "M")
        self.assertEqual(changes["keep.py"].change_type, "D")
        self.assertEqual(changes["new file.md"].change_type, "A")
        self.assertEqual(changes["Tiếng Việt.md"].change_type, "A")
        self.assertTrue(all(c.repo == self.repo.name for c in changes.values()))

    def test_committed_rename_reports_old_and_new_path(self):
        (self.repo / "keep.py").write_text("x = 1\n" * 40, encoding="utf-8")
        base = commit_all(self.repo, "grow")
        git(self.repo, "mv", "keep.py", "kept.py")
        head = commit_all(self.repo, "rename")
        change = [c for c in ws.committed_changes(self.repo, base, head)][0]
        self.assertEqual(change.change_type, "R")
        self.assertEqual(change.path, "kept.py")
        self.assertEqual(change.old_path, "keep.py")

    def test_worktree_changes_cover_modified_untracked_deleted_and_staged_rename(self):
        (self.repo / "a.txt").write_text("a changed\n", encoding="utf-8")
        (self.repo / "untracked dir").mkdir()
        (self.repo / "untracked dir" / "x y.txt").write_text("u\n", encoding="utf-8")
        git(self.repo, "rm", "-q", "keep.py")
        changes = {c.path: c.change_type for c in ws.worktree_changes(self.repo)}
        self.assertEqual(changes["a.txt"], "M")
        self.assertEqual(changes["untracked dir/x y.txt"], "A")
        self.assertEqual(changes["keep.py"], "D")

    def test_worktree_rename_is_one_change(self):
        (self.repo / "keep.py").write_text("x = 1\n" * 40, encoding="utf-8")
        commit_all(self.repo, "grow")
        git(self.repo, "mv", "keep.py", "kept.py")
        changes = ws.worktree_changes(self.repo)
        self.assertEqual(len(changes), 1)
        self.assertEqual((changes[0].change_type, changes[0].path, changes[0].old_path), ("R", "kept.py", "keep.py"))

    def test_merge_base_prefers_the_first_resolvable_candidate(self):
        git(self.repo, "switch", "-c", "task")
        (self.repo / "a.txt").write_text("changed\n", encoding="utf-8")
        commit_all(self.repo, "work")
        self.assertEqual(ws.merge_base(self.repo, "origin/main", "main"), self.base)

    def test_fingerprint_is_stable_between_worktree_and_commit(self):
        (self.repo / "a.txt").write_text("a changed\n", encoding="utf-8")
        (self.repo / "keep.py").unlink()
        before = ws.content_fingerprint(self.repo, ["a.txt", "keep.py"], rev=None)
        commit_all(self.repo, "work")
        after = ws.content_fingerprint(self.repo, ["a.txt", "keep.py"], rev="HEAD")
        self.assertEqual(before, after)
        self.assertEqual(len(before), 64)

    def test_fingerprint_changes_when_content_changes(self):
        first = ws.content_fingerprint(self.repo, ["a.txt"], rev="HEAD")
        (self.repo / "a.txt").write_text("different\n", encoding="utf-8")
        commit_all(self.repo, "edit")
        self.assertNotEqual(first, ws.content_fingerprint(self.repo, ["a.txt"], rev="HEAD"))

    def test_fingerprint_ignores_path_order_and_duplicates(self):
        one = ws.content_fingerprint(self.repo, ["a.txt", "keep.py"], rev="HEAD")
        two = ws.content_fingerprint(self.repo, ["keep.py", "a.txt", "a.txt"], rev="HEAD")
        self.assertEqual(one, two)


class TestSha256AndPredicate(unittest.TestCase):
    def test_sha256_file_hashes_bytes_and_returns_empty_for_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "f.md"
            path.write_bytes(b"abc")
            self.assertEqual(
                ws.sha256_file(path),
                "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
            )
            self.assertEqual(ws.sha256_file(Path(tmp) / "missing.md"), "")

    def test_is_preexisting_predicate(self):
        self.assertTrue(ws.is_preexisting({"is_preexisting": True}))
        self.assertTrue(ws.is_preexisting({"scope_classification": "PRE_EXISTING_OUT_OF_SCOPE"}))
        self.assertFalse(ws.is_preexisting({"scope_classification": "INTRODUCED_BY_TASK"}))
        self.assertFalse(ws.is_preexisting({"scope_classification": "EXPOSED_BY_TASK"}))
        self.assertFalse(ws.is_preexisting({}))

    def test_required_dependency_blocks_even_when_marked_pre_existing(self):
        finding = {"is_preexisting": True, "scope_classification": "REQUIRED_DEPENDENCY"}
        self.assertFalse(ws.is_preexisting(finding))


class TestSemanticReviewFixes(unittest.TestCase):
    """Defects an independent review found in the first version of these helpers."""

    def test_spec_approved_after_digest_binding_without_a_digest_is_not_legacy(self):
        late = "### DEC-AW-020 — Approval of SPEC-E02 (Gate A)\n- **Decision**: APPROVED as written.\n\n"
        state, dec_id = ws.spec_approval_state(late, "SPEC-E02", "a" * 64)
        self.assertEqual((state, dec_id), ("UNBOUND_AFTER_BINDING", "DEC-AW-020"))

    def test_spec_approved_before_digest_binding_stays_legacy(self):
        early = "### DEC-AW-003 — SPEC-E02 approved (Gate A)\n- **Decision**: APPROVED.\n\n"
        self.assertEqual(ws.spec_approval_state(early, "SPEC-E02", "a" * 64), ("LEGACY_UNBOUND", "DEC-AW-003"))

    def test_kb_impact_is_found_in_the_markdown_forms_real_plans_use(self):
        forms = [
            "KB Impact: NONE",
            "- KB Impact: NONE",
            "- **KB Impact**: `NONE`",
            "- **`KB Impact`**: `NONE`",
            "**KB Impact:** NONE",
            "> KB Impact: NONE",
        ]
        for form in forms:
            with self.subTest(form=form):
                self.assertEqual(ws.read_plan_header(f"# plan\n\n{form}\n").kb_impact, "NONE")

    def test_inline_comments_and_flow_brackets_in_the_header_are_ignored(self):
        text = (
            "---\n"
            "task_id: TASK-E00-001\n"
            "classification: MEDIUM   # from classify_change.py, never lower than the computed class\n"
            "declared_files: [acme-backend:app/a/**, acme-backend:app/b.py]  # exact list\n"
            "---\n# plan\n"
        )
        header = ws.read_plan_header(text)
        self.assertEqual(header.classification, "MEDIUM")
        self.assertEqual(header.declared_files, ["acme-backend:app/a/**", "acme-backend:app/b.py"])

    def test_a_hash_inside_a_value_without_leading_space_is_kept(self):
        header = ws.read_plan_header("---\ntask_id: T\ndeclared_files: a/b#c.py\n---\n")
        self.assertEqual(header.declared_files, ["a/b#c.py"])

    def test_merge_plan_headers_unions_scope_and_keeps_the_higher_class_and_impact(self):
        main = ws.read_plan_header("---\ntask_id: T\nclassification: MEDIUM\ndeclared_files: a/**\nkb_impact: NONE\n---\n")
        extra = ws.read_plan_header("---\ntask_id: T\nclassification: HEAVY\ndeclared_files: b/**\nkb_files: acme-kb:X.md\nkb_impact: UPDATE_REQUIRED\n---\n")
        merged = ws.merge_plan_headers([main, extra])
        self.assertEqual(merged.classification, "HEAVY")
        self.assertEqual(merged.declared_files, ["a/**", "b/**"])
        self.assertEqual(merged.kb_files, ["acme-kb:X.md"])
        self.assertEqual(merged.kb_impact, "UPDATE_REQUIRED")
        self.assertTrue(merged.has_header)

    def test_merge_plan_headers_of_nothing_is_an_empty_header(self):
        self.assertFalse(ws.merge_plan_headers([]).has_header)

    def test_predicate_ignores_is_preexisting_when_the_scope_says_the_task_caused_it(self):
        for scope in ("INTRODUCED_BY_TASK", "EXPOSED_BY_TASK", "REQUIRED_DEPENDENCY"):
            with self.subTest(scope=scope):
                self.assertFalse(ws.is_preexisting({"scope_classification": scope, "is_preexisting": True}))

    def test_predicate_is_case_and_whitespace_tolerant_for_the_blocking_scopes(self):
        self.assertFalse(ws.is_preexisting({"scope_classification": " required_dependency ", "is_preexisting": True}))
        self.assertTrue(ws.is_preexisting({"scope_classification": " pre_existing_out_of_scope "}))

    def test_predicate_accepts_only_a_real_boolean_flag_when_no_scope_is_given(self):
        self.assertTrue(ws.is_preexisting({"is_preexisting": True}))
        self.assertFalse(ws.is_preexisting({"is_preexisting": "false"}))
        self.assertFalse(ws.is_preexisting({"is_preexisting": "true"}))
        self.assertFalse(ws.is_preexisting({"is_preexisting": 1}))

    def test_a_scope_value_the_predicate_does_not_know_leaves_the_decision_to_the_flag(self):
        """Auditors have written PRE_EXISTING_GOVERNANCE, IN_RANGE and other values; only the flag can say."""
        self.assertTrue(ws.is_preexisting({"scope_classification": "PRE_EXISTING_GOVERNANCE", "is_preexisting": True}))
        self.assertFalse(ws.is_preexisting({"scope_classification": "IN_RANGE"}))
        self.assertFalse(ws.is_preexisting({"scope_classification": "WHATEVER", "is_preexisting": "yes"}))

    def test_a_legacy_main_plan_keeps_the_whole_task_legacy_when_a_remediation_has_a_header(self):
        legacy = ws.read_plan_header("# plan\n\nKB Impact: UPDATE_REQUIRED\n")
        remediation = ws.read_plan_header("---\ntask_id: T\nclassification: MEDIUM\ndeclared_files: a/**\nkb_impact: VERIFY_ONLY\n---\n")
        merged = ws.merge_plan_headers([legacy, remediation])
        self.assertFalse(merged.has_header, "declared files of a legacy plan are unknown, so the scope cannot be compared")
        self.assertEqual(merged.kb_impact, "UPDATE_REQUIRED")
        self.assertEqual(merged.declared_files, ["a/**"])

    def test_a_headerless_remediation_cannot_switch_off_the_scope_of_a_headed_main_plan(self):
        main = ws.read_plan_header("---\ntask_id: T\nclassification: MEDIUM\ndeclared_files: a/**\n---\n")
        remediation = ws.read_plan_header("# remediation without front matter\n")
        merged = ws.merge_plan_headers([main, remediation])
        self.assertTrue(merged.has_header)
        self.assertEqual(merged.declared_files, ["a/**"])

    def test_a_headerless_remediation_keeps_its_kb_impact(self):
        main = ws.read_plan_header("---\ntask_id: T\nkb_impact: NONE\n---\n")
        remediation = ws.read_plan_header("# remediation\n\nKB Impact: UPDATE_REQUIRED\n")
        self.assertEqual(ws.merge_plan_headers([main, remediation]).kb_impact, "UPDATE_REQUIRED")

    def test_read_evidence_file_reports_every_bad_line_with_its_number(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "evidence.jsonl"
            path.write_text('{"type": "x"}\n\n{"type": "y"\n[1, 2]\n{"type": "z"}\n', encoding="utf-8")
            records, errors = ws.read_evidence_file(path)
        self.assertEqual([r["type"] for r in records], ["x", "z"])
        self.assertEqual(len(errors), 2)
        self.assertIn("line 3", errors[0])
        self.assertIn("line 4", errors[1])
        self.assertTrue(all(e.startswith("INVALID_EVIDENCE_LINE") for e in errors))


if __name__ == "__main__":
    unittest.main()
