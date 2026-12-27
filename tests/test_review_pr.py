"""Hermetic unit tests for review-pr scripts (fetch_pr.py and post_pr_review.py)."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
REVIEW_PR_SCRIPTS = REPO_ROOT / "core-skills" / "review-pr" / "scripts"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fetch_pr = _load_module("_test_fetch_pr_mod", REVIEW_PR_SCRIPTS / "fetch_pr.py")
post_pr_review = _load_module("_test_post_pr_review_mod", REVIEW_PR_SCRIPTS / "post_pr_review.py")


def _completed(stdout: str = "", stderr: str = "", returncode: int = 0) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


def _sample_metadata(
    *,
    number: int = 42,
    head_sha: str = "a" * 40,
    files: list[dict] | None = None,
    additions: int = 10,
    deletions: int = 2,
    state: str = "OPEN",
) -> dict:
    file_list = files if files is not None else [{"path": "docs/guide.md", "additions": additions, "deletions": deletions}]
    return {
        "number": number,
        "title": f"Sample PR {number}",
        "body": "Body text",
        "author": {"login": "dev"},
        "state": state,
        "isDraft": False,
        "baseRefName": "main",
        "headRefName": f"feat/pr-{number}",
        "headRefOid": head_sha,
        "url": f"https://github.com/acme/demo-app/pull/{number}",
        "files": file_list,
        "additions": additions,
        "deletions": deletions,
        "changedFiles": len(file_list),
        "reviews": [{"id": 1, "body": "LGTM?"},],
        "comments": [{"id": 2, "body": "Please check edge case."}],
        "statusCheckRollup": [
            {"name": "ci", "status": "COMPLETED", "conclusion": "SUCCESS", "detailsUrl": "https://example.com/1"},
        ],
    }


class TestFetchPRUrls(unittest.TestCase):
    def test_valid_urls(self):
        self.assertEqual(
            fetch_pr.parse_pr_url("https://github.com/acme/demo-backend/pull/123"),
            ("acme", "demo-backend", 123, "https://github.com/acme/demo-backend/pull/123"),
        )
        self.assertEqual(
            fetch_pr.parse_pr_url("https://GITHUB.COM/org_1/repo.name/pull/7/files/"),
            ("org_1", "repo.name", 7, "https://github.com/org_1/repo.name/pull/7"),
        )

    def test_invalid_urls_rejected(self):
        bad_urls = [
            "",
            "http://github.com/acme/repo/pull/1",
            "https://gitlab.com/acme/repo/pull/1",
            "https://user@github.com/acme/repo/pull/1",
            "https://user:pass@github.com/acme/repo/pull/1",
            "https://github.com:443/acme/repo/pull/1",
            "https://github.com/acme/repo/pull/1?diff=split",
            "https://github.com/acme/repo/pull/1#discussion",
            "https://github.com/acme/repo/pull/1?",
            "https://github.com/acme/repo/issues/1",
            "https://github.com/../repo/pull/1",
            "https://github.com/acme/repo/pull/0",
            "https://github.com/acme/repo/pull/1;rm -rf /",
            "https://github.com/acme/repo/pull/1\nfoo",
        ]
        for url in bad_urls:
            with self.subTest(url=url):
                with self.assertRaises(fetch_pr.FetchPRError) as ctx:
                    fetch_pr.parse_pr_url(url)
                self.assertEqual(ctx.exception.exit_code, 2)


class TestClassificationAndBMAD(unittest.TestCase):
    def test_docs_light(self):
        res = fetch_pr.classify_pr(
            [
                {"path": "docs/README.md", "additions": 10, "deletions": 2},
                {"path": "agent-work/meta.json", "additions": 5, "deletions": 0},
            ],
            additions=15,
            deletions=2,
            changed_files=2,
        )
        self.assertEqual(res["content_type"], "docs")
        self.assertEqual(res["risk_tier"], "LIGHT")
        self.assertEqual(
            res["recommended_bmad"],
            ["bmad-review:lens-structure", "bmad-review:lens-prose", "bmad-review:lens-edge-case-hunter"],
        )

    def test_code_tiers(self):
        light = fetch_pr.classify_pr([{"path": "src/util.py", "additions": 10, "deletions": 5}])
        self.assertEqual((light["content_type"], light["risk_tier"]), ("code", "LIGHT"))
        self.assertEqual(
            light["recommended_bmad"],
            ["bmad-review:lens-edge-case-hunter", "bmad-review:lens-verification-gap"],
        )

        medium = fetch_pr.classify_pr([{"path": "src/util.py", "additions": 90, "deletions": 10}])
        self.assertEqual((medium["content_type"], medium["risk_tier"]), ("code", "MEDIUM"))
        self.assertEqual(
            medium["recommended_bmad"],
            ["bmad-review:lens-edge-case-hunter", "bmad-review:lens-verification-gap"],
        )

        heavy = fetch_pr.classify_pr([{"path": "src/util.py", "additions": 350, "deletions": 60}])
        self.assertEqual((heavy["content_type"], heavy["risk_tier"]), ("code", "HEAVY"))
        self.assertIn("bmad-code-review", heavy["recommended_bmad"])
        self.assertIn("bmad-testarch-nfr", heavy["recommended_bmad"])

        heavy_files = fetch_pr.classify_pr([{"path": f"src/f{i}.py", "additions": 1, "deletions": 0} for i in range(15)])
        self.assertEqual(heavy_files["risk_tier"], "HEAVY")

        heavy_api = fetch_pr.classify_pr([{"path": "app/api/v1/items.py", "additions": 5, "deletions": 0}])
        self.assertEqual(heavy_api["risk_tier"], "HEAVY")

    def test_critical_paths(self):
        for path in (
            "app/modules/auth/service.py",
            "alembic/versions/001.py",
            "docker-compose.yml",
            ".github/workflows/ci.yml",
            "core-skills/safe-git-pr/scripts/safe_push.py",
            "core-skills/audit-task/scripts/ledger_merge_guard.py",
            "src/contracts.ts",
        ):
            with self.subTest(path=path):
                res = fetch_pr.classify_pr([{"path": path, "additions": 1, "deletions": 0}])
                self.assertEqual(res["risk_tier"], "CRITICAL")
                self.assertIn("bmad-code-review", res["recommended_bmad"])
                self.assertIn("bmad-review:lens-adversarial", res["recommended_bmad"])

    def test_mixed_union_bmad(self):
        res = fetch_pr.classify_pr(
            [
                {"path": "docs/api.md", "additions": 5, "deletions": 0},
                {"path": "src/security/check.py", "additions": 3, "deletions": 1},
            ]
        )
        self.assertEqual(res["content_type"], "mixed")
        self.assertEqual(res["risk_tier"], "CRITICAL")
        self.assertEqual(
            res["recommended_bmad"],
            [
                "bmad-review:lens-structure",
                "bmad-review:lens-prose",
                "bmad-review:lens-edge-case-hunter",
                "bmad-code-review",
                "bmad-review:lens-adversarial",
                "bmad-review:lens-verification-gap",
                "bmad-testarch-nfr",
            ],
        )


class TestFetchPRExecutionAndLocalMatch(unittest.TestCase):
    def test_local_repo_matching_ssh_and_https_readonly(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            repo_dir = ws / "demo-app"
            (repo_dir / ".git").mkdir(parents=True)
            sha = "b" * 40
            for remote_url in (
                "git@github.com:acme/demo-app.git",
                "https://github.com/acme/demo-app.git",
                "ssh://git@github.com/ACME/DEMO-APP",
            ):
                calls: list[list[str]] = []

                def fake_run(cmd, **_kwargs):
                    calls.append(cmd)
                    if "get-url" in cmd:
                        return _completed(stdout=remote_url + "\n")
                    if "--show-current" in cmd:
                        return _completed(stdout="feat/local\n")
                    if "rev-parse" in cmd:
                        return _completed(stdout=sha + "\n")
                    raise AssertionError(f"Unexpected git command: {cmd}")

                with self.subTest(remote_url=remote_url):
                    with mock.patch.object(subprocess, "run", side_effect=fake_run):
                        info = fetch_pr.match_local_repo(ws, "acme", "demo-app", sha)
                    self.assertEqual(info["local_repo_path"], str(repo_dir))
                    self.assertEqual(info["local_branch"], "feat/local")
                    self.assertEqual(info["local_head_sha"], sha)
                    self.assertTrue(info["matches_pr_head"])
                    for cmd in calls:
                        self.assertFalse(any(op in cmd for op in ("checkout", "switch", "fetch", "pull")))

    def test_multi_pr_fetch_writes_artifacts_and_cross_pr_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"
            sha1, sha2 = "1" * 40, "2" * 40
            diff1 = "diff --git a/docs/a.md b/docs/a.md\n+hello\n"
            diff2 = "diff --git a/src/auth.py b/src/auth.py\n+check()\n"

            def fake_run(cmd, **_kwargs):
                self.assertEqual(cmd[0], "gh")
                self.assertNotIn("shell", _kwargs)
                if cmd[:3] == ["gh", "pr", "view"]:
                    num = int(cmd[3])
                    meta = _sample_metadata(
                        number=num,
                        head_sha=sha1 if num == 10 else sha2,
                        files=[
                            {"path": "docs/a.md", "additions": 1, "deletions": 0}
                            if num == 10
                            else {"path": "src/auth.py", "additions": 1, "deletions": 0}
                        ],
                    )
                    return _completed(stdout=json.dumps(meta))
                if cmd[:3] == ["gh", "pr", "diff"]:
                    num = int(cmd[3])
                    return _completed(stdout=diff1 if num == 10 else diff2)
                raise AssertionError(f"Unexpected cmd: {cmd}")

            with mock.patch.object(subprocess, "run", side_effect=fake_run):
                code = fetch_pr.main(
                    [
                        "--output-dir",
                        str(out_dir),
                        "--json",
                        "https://github.com/acme/demo-app/pull/10",
                        "https://github.com/acme/demo-app/pull/11",
                    ]
                )
            self.assertEqual(code, 0)
            pr10 = out_dir / "acme-demo-app-pr-10"
            pr11 = out_dir / "acme-demo-app-pr-11"
            for pr_dir in (pr10, pr11):
                for fname in ("metadata.json", "diff.patch", "ci.json", "comments.json", "receipt.json"):
                    self.assertTrue((pr_dir / fname).is_file(), f"missing {pr_dir / fname}")

            r10 = json.loads((pr10 / "receipt.json").read_text(encoding="utf-8"))
            self.assertEqual(r10["head_sha"], sha1)
            self.assertEqual(r10["diff_sha256"], hashlib.sha256(diff1.encode("utf-8")).hexdigest())
            self.assertEqual(r10["content_type"], "docs")
            r11 = json.loads((pr11 / "receipt.json").read_text(encoding="utf-8"))
            self.assertEqual(r11["risk_tier"], "CRITICAL")

            index = json.loads((out_dir / "cross-pr-index.json").read_text(encoding="utf-8"))
            self.assertEqual(index["pr_count"], 2)
            self.assertEqual([p["pr_number"] for p in index["prs"]], [10, 11])

    def test_single_pr_does_not_write_cross_pr_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"

            def fake_run(cmd, **_kwargs):
                if cmd[:3] == ["gh", "pr", "view"]:
                    return _completed(stdout=json.dumps(_sample_metadata(number=5)))
                if cmd[:3] == ["gh", "pr", "diff"]:
                    return _completed(stdout="diff\n")
                raise AssertionError(cmd)

            with mock.patch.object(subprocess, "run", side_effect=fake_run):
                code = fetch_pr.main(["--output-dir", str(out_dir), "https://github.com/acme/demo-app/pull/5"])
            self.assertEqual(code, 0)
            self.assertFalse((out_dir / "cross-pr-index.json").exists())


class TestPostPRReview(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.sha = "c" * 40
        self.receipt_path = self.dir / "receipt.json"
        self.receipt_path.write_text(
            json.dumps(
                {
                    "owner": "acme",
                    "repo": "demo-app",
                    "pr_number": 42,
                    "url": "https://github.com/acme/demo-app/pull/42",
                    "head_sha": self.sha,
                }
            ),
            encoding="utf-8",
        )
        self.body_path = self.dir / "body.md"
        self.body_path.write_text("Review findings here.\n", encoding="utf-8")

    def _mock_live(self, state: str = "OPEN", sha: str | None = None):
        live_sha = self.sha if sha is None else sha
        return _completed(
            stdout=json.dumps(
                {
                    "state": state,
                    "headRefOid": live_sha,
                    "url": "https://github.com/acme/demo-app/pull/42",
                }
            )
        )

    def test_check_passes_when_open_and_sha_matches(self):
        calls: list[list[str]] = []

        def fake_run(cmd, **_kwargs):
            calls.append(cmd)
            return self._mock_live()

        with mock.patch.object(subprocess, "run", side_effect=fake_run):
            code = post_pr_review.main(["--receipt", str(self.receipt_path), "--check"])
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][:3], ["gh", "pr", "view"])
        self.assertEqual(list(self.dir.glob("posted-review-*.json")), [])

    def test_check_fails_on_pr_not_open(self):
        with mock.patch.object(subprocess, "run", return_value=self._mock_live(state="CLOSED")):
            with self.assertRaises(post_pr_review.PostReviewError) as ctx:
                post_pr_review.post_review(self.receipt_path, approved=False, check_only=True)
        self.assertEqual(ctx.exception.reason, "PR_NOT_OPEN")
        self.assertEqual(ctx.exception.exit_code, 1)

    def test_check_fails_on_sha_drift(self):
        with mock.patch.object(subprocess, "run", return_value=self._mock_live(sha="d" * 40)):
            with self.assertRaises(post_pr_review.PostReviewError) as ctx:
                post_pr_review.post_review(self.receipt_path, approved=False, check_only=True)
        self.assertEqual(ctx.exception.reason, "SHA_DRIFT")
        self.assertEqual(ctx.exception.exit_code, 1)

    def test_missing_approved_flag_rejected(self):
        with self.assertRaises(post_pr_review.PostReviewError) as ctx:
            post_pr_review.post_review(
                self.receipt_path,
                approved=False,
                check_only=False,
                event="comment",
                body_file=self.body_path,
            )
        self.assertEqual(ctx.exception.reason, "APPROVAL_REQUIRED")
        self.assertEqual(ctx.exception.exit_code, 2)

    def test_forbidden_events_rejected_by_cli_and_api(self):
        for bad_event in ("approve", "merge", "dismiss"):
            with self.subTest(event=bad_event):
                with self.assertRaises(SystemExit) as ctx:
                    post_pr_review.main(
                        [
                            "--receipt",
                            str(self.receipt_path),
                            "--approved",
                            "--event",
                            bad_event,
                            "--body-file",
                            str(self.body_path),
                        ]
                    )
                self.assertEqual(ctx.exception.code, 2)
                with self.assertRaises(post_pr_review.PostReviewError) as api_ctx:
                    post_pr_review.post_review(
                        self.receipt_path,
                        approved=True,
                        check_only=False,
                        event=bad_event,
                        body_file=self.body_path,
                    )
                self.assertEqual(api_ctx.exception.reason, "FORBIDDEN_EVENT")

    def test_empty_body_file_rejected(self):
        empty = self.dir / "empty.md"
        empty.write_text("   \n", encoding="utf-8")
        with self.assertRaises(post_pr_review.PostReviewError) as ctx:
            post_pr_review.post_review(
                self.receipt_path,
                approved=True,
                check_only=False,
                event="comment",
                body_file=empty,
            )
        self.assertEqual(ctx.exception.reason, "EMPTY_BODY_FILE")

    def test_post_comment_and_request_changes_write_record(self):
        for event, expected_flag in (("comment", "--comment"), ("request-changes", "--request-changes")):
            calls: list[list[str]] = []

            def fake_run(cmd, **_kwargs):
                calls.append(cmd)
                if cmd[:3] == ["gh", "pr", "view"]:
                    return self._mock_live()
                if cmd[:3] == ["gh", "pr", "review"]:
                    return _completed()
                raise AssertionError(cmd)

            with self.subTest(event=event):
                with mock.patch.object(subprocess, "run", side_effect=fake_run):
                    res = post_pr_review.post_review(
                        self.receipt_path,
                        approved=True,
                        check_only=False,
                        event=event,
                        body_file=self.body_path,
                    )
                self.assertTrue(res["ok"])
                self.assertEqual(res["event"], event)
                self.assertEqual(calls[1][:3], ["gh", "pr", "review"])
                self.assertIn(expected_flag, calls[1])
                self.assertIn("--body-file", calls[1])
                record_path = Path(res["record_path"])
                self.assertTrue(record_path.is_file())
                saved = json.loads(record_path.read_text(encoding="utf-8"))
                self.assertEqual(saved["head_sha"], self.sha)
                self.assertEqual(saved["event"], event)
                self.assertEqual(saved["status"], "POSTED")


if __name__ == "__main__":
    unittest.main()
