"""Unit tests for pick-task Developer Code Review, Risk Audit preflight, and Main Sync."""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
TASK_REVIEWER = REPO_ROOT / "core-skills/pick-task/scripts/task_reviewer.py"
SYNC_MAIN = REPO_ROOT / "core-skills/pick-task/scripts/sync_main.py"


def git(*args, cwd=None):
    res = subprocess.run(["git", *args], cwd=cwd, text=True, capture_output=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Git command failed: {res.stderr}")
    return res.stdout.strip()


class TestPickTaskReviewAndSync(unittest.TestCase):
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
            "repositories:\n"
            "  - name: acme-docs\n    path: acme-docs\n    role: docs\n"
            "  - name: acme-backend\n    path: acme-backend\n    role: backend\n"
            "members:\n"
            "  - member_id: alice\n    display_name: Alice\n    role: backend\n",
            encoding="utf-8",
        )
        self.docs_dir = self.ws / "acme-docs"
        self.docs_dir.mkdir()
        (self.docs_dir / "agent-work" / "reviews").mkdir(parents=True)

        # Create mock backend repo
        self.backend = self.ws / "acme-backend"
        self.backend.mkdir()
        git("init", "-b", "main", cwd=self.backend)
        git("config", "user.name", "Tester", cwd=self.backend)
        git("config", "user.email", "tester@test.local", cwd=self.backend)

        # Initial commit
        (self.backend / "README.md").write_text("# Backend\n")
        git("add", "README.md", cwd=self.backend)
        git("commit", "-m", "chore: initial commit", cwd=self.backend)

    def test_task_reviewer_craftsmanship_violation_ai_attribution(self):
        """Test that AI attribution in source code generates a blocking P1 finding."""
        test_file = self.backend / "app" / "api" / "sample.py"
        test_file.parent.mkdir(parents=True)
        test_file.write_text("# Generated " + "by AI assistant\ndef sample():\n    return True\n")  # split so this file carries no attribution text

        res = subprocess.run(
            [
                "python3",
                str(TASK_REVIEWER),
                "--task-id", "TASK-E00-099",
                "--workspace", str(self.ws),
                "--action", "preflight",
                "--repos", "acme-backend",
            ],
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertIn("NO_AI_ATTRIBUTION", res.stdout)
        self.assertEqual(res.returncode, 1)

    def test_task_reviewer_craftsmanship_violation_strict_typing(self):
        """Test that 'Any' type annotation in Python code generates a blocking P1 finding."""
        test_file = self.backend / "app" / "modules" / "service.py"
        test_file.parent.mkdir(parents=True)
        test_file.write_text("def get_data(x: Any) -> Any:\n    return x\n")

        res = subprocess.run(
            [
                "python3",
                str(TASK_REVIEWER),
                "--task-id", "TASK-E00-099",
                "--workspace", str(self.ws),
                "--action", "preflight",
                "--repos", "acme-backend",
            ],
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertIn("STRICT_TYPING_NO_ANY", res.stdout)
        self.assertEqual(res.returncode, 1)

    def test_task_reviewer_clean_code_approves(self):
        """Test that clean code without violations achieves APPROVED_TO_COMMIT."""
        test_file = self.backend / "app" / "modules" / "clean_service.py"
        test_file.parent.mkdir(parents=True)
        test_file.write_text("def add(a: int, b: int) -> int:\n    return a + b\n")

        reviews_dir = self.docs_dir / "agent-work" / "reviews"
        # evaluate fails closed: it needs the classification, which classify_change.py prints.
        classification = Path(self.temp_dir.name) / "classification.json"
        classification.write_text(json.dumps({"classification": "MEDIUM"}), encoding="utf-8")
        res = subprocess.run(
            [
                "python3",
                str(TASK_REVIEWER),
                "--task-id", "TASK-E00-099",
                "--workspace", str(self.ws),
                "--reviews-dir", str(reviews_dir),
                "--repos", "acme-backend",
                "--classification-json", str(classification),
                "--action", "evaluate",
            ],
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(res.returncode, 0)
        self.assertIn("APPROVED_TO_COMMIT", res.stdout)

        # Check generated review report
        report_file = reviews_dir / "TASK-E00-099" / "review-attempt-001.md"
        self.assertTrue(report_file.is_file())
        content = report_file.read_text(encoding="utf-8")
        self.assertIn("APPROVED_TO_COMMIT", content)
        self.assertIn("PERMITTED", content)
        self.assertIn("TDD Micro-Review Log", content)
        self.assertTrue((reviews_dir / "TASK-E00-099" / "review-attempt-001.json").is_file())

    def test_sync_main_no_remote_handles_gracefully(self):
        """Test that sync_main handles local repo with no remote gracefully."""
        res = subprocess.run(
            [
                "python3",
                str(SYNC_MAIN),
                "--workspace", str(self.ws),
                "--repos", "acme-backend",
                "--check-only",
            ],
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertIn("NO_REMOTE", res.stdout)
        self.assertEqual(res.returncode, 0)


if __name__ == "__main__":
    unittest.main()
