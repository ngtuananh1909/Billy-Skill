"""Unit tests for status icon lifecycle, automated branch setup, and DONE transition before PR."""

from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "core-skills" / "common"))
sys.path.insert(0, str(REPO_ROOT / "core-skills" / "pick-task" / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "core-skills" / "safe-git-pr" / "scripts"))

from status_helper import format_status, is_done, normalize_status
from sync_main import resolve_task_metadata, setup_task_branch
from task_validator import validate_task_claim
from mark_task_done import mark_task_done


def git(*args, cwd=None):
    res = subprocess.run(["git", *args], cwd=cwd, text=True, capture_output=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Git command failed: {res.stderr}")
    return res.stdout.strip()


class TestStatusAndBranchFlow(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.ws = Path(self.temp_dir.name) / "workspace"
        self.ws.mkdir()

        # Create mock docs repo and .agent/team.yaml
        (self.ws / ".agent").mkdir()
        (self.ws / ".agent" / "team.yaml").write_text(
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
            "members:\n"
            "  - member_id: alice\n    display_name: Alice\n    role: backend\n"
            "  - member_id: carol\n    display_name: Carol\n    role: frontend\n",
            encoding="utf-8",
        )
        self.docs_dir = self.ws / "acme-docs"
        self.docs_dir.mkdir()
        self.agent_work = self.docs_dir / "agent-work"
        self.agent_work.mkdir(parents=True)

        # Mock TASKS.md
        self.tasks_file = self.agent_work / "TASKS.md"
        self.tasks_file.write_text(
            "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
            "| TASK-E01-002 | Backend | Auth models | None | SPEC-E01 | B | ✅ DONE | Billy | billy | — | task/e01-002 | PASS | sha123 | 2026-11-17 |\n"
            "| TASK-E01-004 | Backend | OTP service | None | SPEC-E01 | B | 🚀 READY_TO_PUBLISH | Billy | billy | — | task/e01-004-existing | PASS | sha456 | 2026-11-17 |\n"
            "| TASK-E01-006 | Frontend | Login screens | None | SPEC-E01 | B | 📥 BACKLOG | Carol | Carol | Billy | — | — | — | 2026-11-14 |\n"
            "| TASK-E01-008 | Backend | Blocked item | None | SPEC-E01 | B | ⛔ BLOCKED | Billy | Billy | — | — | — | — | 2026-11-14 |\n",
            encoding="utf-8",
        )

        # Mock CURRENT.md
        self.current_file = self.agent_work / "CURRENT.md"
        self.current_file.write_text(
            "```yaml\n"
            "task: TASK-E01-004\n"
            "status: READY_TO_PUBLISH\n"
            "assignee: billy\n"
            "branch: task/e01-004-existing\n"
            "updated_at_utc: 2026-11-17T00:00:00Z\n"
            "```\n",
            encoding="utf-8",
        )

        # Create mock backend repo
        self.backend = self.ws / "acme-backend"
        self.backend.mkdir()
        git("init", "-b", "main", cwd=self.backend)
        git("config", "user.name", "Tester", cwd=self.backend)
        git("config", "user.email", "tester@test.local", cwd=self.backend)
        (self.backend / "README.md").write_text("# Backend\n")
        git("add", "README.md", cwd=self.backend)
        git("commit", "-m", "chore: initial commit", cwd=self.backend)

        # Create existing branch in backend
        git("branch", "task/e01-004-existing", cwd=self.backend)

        # Create mock frontend repo
        self.frontend = self.ws / "acme-frontend"
        self.frontend.mkdir()
        git("init", "-b", "main", cwd=self.frontend)
        git("config", "user.name", "Tester", cwd=self.frontend)
        git("config", "user.email", "tester@test.local", cwd=self.frontend)
        (self.frontend / "README.md").write_text("# Frontend\n")
        git("add", "README.md", cwd=self.frontend)
        git("commit", "-m", "chore: initial commit", cwd=self.frontend)

    def test_status_normalization_and_formatting(self):
        """Test bidirectional status normalization and emoji formatting."""
        # Icon -> Canonical
        self.assertEqual(normalize_status("✅ DONE"), "DONE")
        self.assertEqual(normalize_status("🚀 READY_TO_PUBLISH"), "READY_TO_PUBLISH")
        self.assertEqual(normalize_status("🔄 IN_PROGRESS"), "IN_PROGRESS")
        self.assertEqual(normalize_status("📥 BACKLOG"), "BACKLOG")
        self.assertEqual(normalize_status("⛔ BLOCKED"), "BLOCKED")
        self.assertEqual(normalize_status("🧪 IMPLEMENTED_AWAITING_AUDIT"), "IMPLEMENTED_AWAITING_AUDIT")
        self.assertEqual(normalize_status("❌ AUDIT_FAIL"), "AUDIT_FAIL")
        self.assertEqual(normalize_status("⏳ AWAITING_APPROVAL"), "AWAITING_APPROVAL")
        self.assertEqual(normalize_status("`✅ DONE`"), "DONE")

        # Canonical -> Icon formatted
        self.assertEqual(format_status("DONE"), "✅ DONE")
        self.assertEqual(format_status("IN_PROGRESS"), "🔄 IN_PROGRESS")
        self.assertEqual(format_status("READY_TO_PUBLISH"), "🚀 READY_TO_PUBLISH")
        self.assertEqual(format_status("BACKLOG"), "📥 BACKLOG")

        # is_done check
        self.assertTrue(is_done("✅ DONE"))
        self.assertTrue(is_done("DONE"))
        self.assertFalse(is_done("🔄 IN_PROGRESS"))

    def test_task_validator_with_icon_statuses(self):
        """Test task validator correctly recognizes icon-prefixed statuses."""
        # Already DONE task
        res_done = validate_task_claim("TASK-E01-002", self.tasks_file, "billy")
        self.assertFalse(res_done["valid"])
        self.assertEqual(res_done["verdict"], "ALREADY_DONE")

        # BLOCKED task
        res_blocked = validate_task_claim("TASK-E01-008", self.tasks_file, "billy")
        self.assertFalse(res_blocked["valid"])
        self.assertEqual(res_blocked["verdict"], "BLOCKED")

        # BACKLOG task is eligible
        res_backlog = validate_task_claim("TASK-E01-006", self.tasks_file, "Carol")
        self.assertTrue(res_backlog["valid"])

    def test_setup_task_branch_from_main(self):
        """Test setting up a fresh task branch from main when no prior branch exists."""
        today_str = datetime.now().strftime("%Y%m%d")
        expected_branch = f"carol-{today_str}-task-e01-006"

        res = setup_task_branch(self.ws, "TASK-E01-006", "carol")
        self.assertEqual(res["status"], "SUCCESS")
        self.assertEqual(res["branch"], expected_branch)

        # Check frontend repo current branch
        current_branch = git("branch", "--show-current", cwd=self.frontend)
        self.assertEqual(current_branch, expected_branch)

        # Check TASKS.md updated with branch and IN_PROGRESS
        tasks_text = self.tasks_file.read_text(encoding="utf-8")
        self.assertIn(expected_branch, tasks_text)
        self.assertIn("🔄 IN_PROGRESS", tasks_text)

    def test_setup_task_branch_from_existing_branch(self):
        """Test setting up task branch when task already has an existing branch."""
        today_str = datetime.now().strftime("%Y%m%d")
        expected_branch = f"billy-{today_str}-task-e01-004"

        res = setup_task_branch(self.ws, "TASK-E01-004", "billy")
        self.assertEqual(res["status"], "SUCCESS")
        self.assertEqual(res["branch"], expected_branch)

        # Check backend repo current branch
        current_branch = git("branch", "--show-current", cwd=self.backend)
        self.assertEqual(current_branch, expected_branch)

    def test_mark_task_done_before_publish(self):
        """Test mark_task_done transitions task to ✅ DONE in TASKS.md and CURRENT.md."""
        res = mark_task_done(self.ws, "TASK-E01-004")
        self.assertEqual(res["status"], "SUCCESS")
        self.assertEqual(res["new_status"], "✅ DONE")

        # Check TASKS.md
        tasks_text = self.tasks_file.read_text(encoding="utf-8")
        for line in tasks_text.splitlines():
            if "TASK-E01-004" in line:
                self.assertIn("✅ DONE", line)

        # Check CURRENT.md
        current_text = self.current_file.read_text(encoding="utf-8")
        self.assertIn("status: DONE", current_text)

    def _write_dependency_ledger(self) -> None:
        """Ledger where a later task lists the target task in its Depends-on cell."""
        self.tasks_file.write_text(
            "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated | Chi tiết & Đầu ra (VI) |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
            "| TASK-E03-002 | Backend | Cycle model | SPEC-E03 | SPEC-E03 | B | 🚀 READY_TO_PUBLISH | Billy | billy | — | b-e03-002 | PASS | backend=518c2d9; 336 passed | 2026-11-20 | Mô tả |\n"
            "| TASK-E03-007 | All | Staff login | TASK-E03-002 | SPEC-E03-ADDENDUM | C | 📥 BACKLOG | Billy | Billy | Carol | — | — | — | 2026-11-22 | Mô tả |\n",
            encoding="utf-8",
        )

    def _row(self, task_id: str) -> list[str]:
        for line in self.tasks_file.read_text(encoding="utf-8").splitlines():
            cells = [cell.strip() for cell in line.split("|")]
            if len(cells) > 1 and cells[1] == task_id:
                return cells
        self.fail(f"{task_id} row not found")

    def test_mark_task_done_ignores_rows_that_only_depend_on_target(self):
        """A task referencing the target in Depends-on must keep its own status."""
        self._write_dependency_ledger()
        res = mark_task_done(self.ws, "TASK-E03-002")
        self.assertEqual(res["status"], "SUCCESS")
        self.assertEqual(self._row("TASK-E03-002")[7], "✅ DONE")
        dependent = self._row("TASK-E03-007")
        self.assertEqual(dependent[7], "📥 BACKLOG")
        self.assertEqual(dependent[13], "—")
        self.assertEqual(dependent[14], "2026-11-22")

    def test_mark_task_done_updates_date_and_preserves_test_evidence(self):
        """The Updated cell receives the date; Test evidence keeps recorded results."""
        self._write_dependency_ledger()
        mark_task_done(self.ws, "TASK-E03-002")
        target = self._row("TASK-E03-002")
        self.assertEqual(target[13], "backend=518c2d9; 336 passed")
        self.assertEqual(target[14], datetime.now().strftime("%Y-%m-%d"))
        self.assertEqual(target[15], "Mô tả")

    def test_setup_task_branch_and_metadata_ignore_depends_on_mentions(self):
        """resolve_task_metadata and setup_task_branch must match only the Task column."""
        self.tasks_file.write_text(
            "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated | Chi tiết & Đầu ra (VI) |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
            "| TASK-E03-007 | All | Staff login | TASK-E03-002 | SPEC-E03-ADDENDUM | C | 📥 BACKLOG | Billy | Billy | Carol | — | — | — | 2026-11-22 | Mô tả |\n"
            "| TASK-E03-002 | Backend | Cycle model | SPEC-E03 | SPEC-E03 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-20 | Mô tả |\n",
            encoding="utf-8",
        )

        meta = resolve_task_metadata(self.tasks_file, "TASK-E03-002")
        self.assertEqual(meta["task_id"], "TASK-E03-002")
        self.assertEqual(meta["repo_column"], "Backend")

        today_str = datetime.now().strftime("%Y%m%d")
        expected_branch = f"billy-{today_str}-task-e03-002"
        res = setup_task_branch(self.ws, "TASK-E03-002", "billy")
        self.assertEqual(res["status"], "SUCCESS")
        self.assertEqual(res["branch"], expected_branch)

        target = self._row("TASK-E03-002")
        self.assertEqual(target[7], "🔄 IN_PROGRESS")
        self.assertEqual(target[9], "billy")
        self.assertEqual(target[11], expected_branch)

        dependent = self._row("TASK-E03-007")
        self.assertEqual(dependent[7], "📥 BACKLOG")
        self.assertEqual(dependent[9], "Billy")
        self.assertEqual(dependent[11], "—")

    def test_repo_cells_map_to_every_named_repository(self):
        """TASK-E00-013: every keyword counts, so combined, KB and tooling cells reach their repositories."""
        from sync_main import map_repo_column_to_dirs

        self.assertEqual(
            sorted(map_repo_column_to_dirs("Backend+Frontend", workspace_root=self.ws)), ["acme-backend", "acme-frontend"]
        )
        self.assertEqual(map_repo_column_to_dirs("KB (acme-kb)", workspace_root=self.ws), ["acme-kb"])
        self.assertEqual(map_repo_column_to_dirs("Primary repo", workspace_root=self.ws), ["acme-docs"])
        self.assertEqual(
            sorted(map_repo_column_to_dirs("All", workspace_root=self.ws)),
            ["acme-backend", "acme-docs", "acme-frontend"],
        )

    def test_setup_task_branch_switches_every_repository_of_a_combined_cell(self):
        """A Backend+Frontend task must get its branch in both repositories, not only the backend."""
        self.tasks_file.write_text(
            "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated | Chi tiết & Đầu ra (VI) |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
            "| TASK-E01-020 | Backend+Frontend | Both | None | SPEC-E01 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-25 | Mô tả |\n",
            encoding="utf-8",
        )
        expected_branch = f"billy-{datetime.now().strftime('%Y%m%d')}-task-e01-020"
        res = setup_task_branch(self.ws, "TASK-E01-020", "billy")
        self.assertEqual(res["status"], "SUCCESS", res)
        self.assertEqual(git("branch", "--show-current", cwd=self.backend), expected_branch)
        self.assertEqual(git("branch", "--show-current", cwd=self.frontend), expected_branch)

    def test_a_dirty_repository_stops_the_claim_before_any_repository_is_switched(self):
        self.tasks_file.write_text(
            "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated | Chi tiết & Đầu ra (VI) |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
            "| TASK-E01-022 | Backend+Frontend | Both | None | SPEC-E01 | B | 📥 BACKLOG | Billy | Billy | — | — | — | — | 2026-11-25 | Mô tả |\n",
            encoding="utf-8",
        )
        (self.frontend / "README.md").write_text("# Frontend\nlocal edit\n")
        before = self.tasks_file.read_text(encoding="utf-8")
        res = setup_task_branch(self.ws, "TASK-E01-022", "billy")
        self.assertEqual(res["status"], "DIRTY_WORKTREE", res)
        self.assertEqual(res["repo"], "acme-frontend")
        self.assertEqual(git("branch", "--show-current", cwd=self.backend), "main")
        self.assertEqual(self.tasks_file.read_text(encoding="utf-8"), before)

    def test_a_failed_switch_to_an_existing_branch_is_reported_not_claimed(self):
        branch = f"billy-{datetime.now().strftime('%Y%m%d')}-task-e01-006"
        git("branch", branch, cwd=self.frontend)
        other = self.ws.parent / "other-worktree"
        git("worktree", "add", str(other), branch, cwd=self.frontend)
        res = setup_task_branch(self.ws, "TASK-E01-006", "billy")
        self.assertNotEqual(res["status"], "SUCCESS", res)
        self.assertIn(res["status"], ("BRANCH_SWITCH_FAILED", "BRANCH_CREATION_FAILED"))

    def test_setup_task_branch_writes_cells_by_header_when_columns_are_reordered(self):
        """Status, assignee and branch are written where the header says they are."""
        self.tasks_file.write_text(
            "| Task | Status | Repo | Description | Depends on | Spec | Gate | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
            "| TASK-E01-021 | 📥 BACKLOG | Backend | Reordered | None | SPEC-E01 | B | Billy | Billy | — | — | — | — | 2026-11-25 |\n",
            encoding="utf-8",
        )
        expected_branch = f"billy-{datetime.now().strftime('%Y%m%d')}-task-e01-021"
        res = setup_task_branch(self.ws, "TASK-E01-021", "billy")
        self.assertEqual(res["status"], "SUCCESS", res)
        row = self._row("TASK-E01-021")
        self.assertEqual(row[2], "🔄 IN_PROGRESS")
        self.assertEqual(row[3], "Backend")
        self.assertEqual(row[9], "billy")
        self.assertEqual(row[11], expected_branch)

    def test_resolve_task_metadata_reads_the_row_for_a_reordered_header(self):
        self.tasks_file.write_text(
            "| Task | Status | Repo | Description | Depends on | Spec | Gate | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
            "| TASK-E01-021 | ⛔ BLOCKED | Frontend | Reordered | None | SPEC-E01 | B | Billy | Carol | — | task/x | — | — | 2026-11-25 |\n",
            encoding="utf-8",
        )
        meta = resolve_task_metadata(self.tasks_file, "TASK-E01-021")
        self.assertEqual(meta["status"], "BLOCKED")
        self.assertEqual(meta["repo_column"], "Frontend")
        self.assertEqual(meta["assignee"], "Carol")
        self.assertEqual(meta["existing_branch"], "task/x")


    def test_a_missing_current_md_is_reported_and_does_not_fail_the_claim(self):
        """CURRENT.md is local-only state and absent in most clones; sync_main must say so instead of skipping silently."""
        self.current_file.unlink()
        res = setup_task_branch(self.ws, "TASK-E01-006", "carol")
        self.assertEqual(res["status"], "SUCCESS", res)
        self.assertTrue(any("CURRENT.md" in note for note in res.get("notices", [])), res)
        self.assertFalse(self.current_file.exists())

    def test_an_existing_current_md_produces_no_notice(self):
        res = setup_task_branch(self.ws, "TASK-E01-006", "carol")
        self.assertEqual(res.get("notices", []), [])

    def test_the_cli_prints_the_notice(self):
        self.current_file.unlink()
        out = subprocess.run(
            [sys.executable, str(REPO_ROOT / "core-skills" / "pick-task" / "scripts" / "sync_main.py"), "--workspace", str(self.ws), "--repos", "acme-backend", "--task-id", "TASK-E01-006", "--member-id", "carol"],
            capture_output=True, text=True, check=False,
        )
        self.assertIn("CURRENT.md", out.stdout)


if __name__ == "__main__":
    unittest.main()
