"""Unit tests for Conventional Commit/PR title validation in safe_push.py and safe_pr.py."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "core-skills" / "safe-git-pr" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import safe_pr  # noqa: E402
import safe_push  # noqa: E402


class TestValidateCommitTitle(unittest.TestCase):
    def test_valid_titles(self):
        valid = [
            "feat(auth): add otp endpoint",
            "feat(auth): add otp endpoint [AI]",
            "feat(api)!: drop v1 login",
            "chore: clean unused logs",
        ]
        for title in valid:
            with self.subTest(title=title):
                safe_push.validate_commit_title(title)
                safe_push.validate_commit_title(title, allow_git_auto=False)

    def test_invalid_titles(self):
        invalid = [
            ("trailing period", "feat(auth): add otp."),
            ("wrong [AI] position", "[AI] feat(auth): add otp"),
            ("lowercase [ai]", "feat(auth): add otp [ai]"),
            ("duplicate/misplaced [ai] and [AI]", "feat(auth): [ai] add otp [AI]"),
            ("length > 72 chars", "feat(auth): " + "a" * 61),
            ("missing type", "add otp endpoint"),
            ("missing colon", "feat(auth) add otp endpoint"),
            ("missing space after colon", "feat(auth):add otp endpoint"),
        ]
        for label, title in invalid:
            with self.subTest(label=label, title=title):
                with self.assertRaises(safe_push.GuardError):
                    safe_push.validate_commit_title(title)

    def test_auto_generated_titles(self):
        auto_titles = [
            "Merge pull request #12 from feat/foo",
            'Revert "feat(auth): add otp"',
        ]
        for title in auto_titles:
            with self.subTest(title=title, allow_git_auto=True):
                safe_push.validate_commit_title(title, allow_git_auto=True)
            with self.subTest(title=title, allow_git_auto=False):
                with self.assertRaises(safe_push.GuardError):
                    safe_push.validate_commit_title(title, allow_git_auto=False)


class TestSafePrAiPropagation(unittest.TestCase):
    def _run_safe_pr(self, title, *, has_ai_commits):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            receipt_path = tmp_path / "receipt.json"
            body_path = tmp_path / "pr_body.md"
            body_path.write_text("PR body\n", encoding="utf-8")
            receipt_path.write_text(
                json.dumps(
                    {
                        "version": 2,
                        "status": "PUSHED_AWAITING_EXPLICIT_PR_APPROVAL",
                        "repository": str(tmp_path),
                        "source_branch": "feat/otp",
                        "base_branch": "main",
                        "remote": "origin",
                        "remote_default": "main",
                        "remote_url_sha256": "0" * 64,
                        "commit_sha": "a" * 40,
                        "has_ai_commits": has_ai_commits,
                    }
                ),
                encoding="utf-8",
            )
            fake_verified = (tmp_path, "origin", "feat/otp", "main", "a" * 40)
            mock_list = mock.Mock(stdout="[]")
            mock_create = mock.Mock(stdout="https://github.com/org/repo/pull/1\n")
            with (
                mock.patch.object(safe_pr, "verify", return_value=fake_verified),
                mock.patch.object(safe_pr, "github_repo", return_value="org/repo"),
                mock.patch.object(safe_pr, "remote_head_sha", return_value="a" * 40),
                mock.patch.object(
                    safe_pr,
                    "command",
                    side_effect=[mock.Mock(stdout=""), mock_list, mock_create],
                ) as mock_cmd,
            ):
                rc = safe_pr.main(
                    [
                        "--receipt",
                        str(receipt_path),
                        "--approved",
                        "--title",
                        title,
                        "--body-file",
                        str(body_path),
                    ]
                )
            return rc, mock_cmd

    def test_pr_title_without_ai_blocked_when_receipt_has_ai_commits(self):
        rc, mock_cmd = self._run_safe_pr("feat(auth): add otp endpoint", has_ai_commits=True)
        self.assertEqual(rc, 2)
        mock_cmd.assert_not_called()

    def test_pr_title_with_ai_accepted_when_receipt_has_ai_commits(self):
        rc, mock_cmd = self._run_safe_pr("feat(auth): add otp endpoint [AI]", has_ai_commits=True)
        self.assertEqual(rc, 0)
        self.assertEqual(mock_cmd.call_count, 3)


if __name__ == "__main__":
    unittest.main()
