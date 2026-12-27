"""Tests for the governance-ledger merge guard (TASK-E00-015).

Merges on smart5-docs main silently dropped `### DEC-AW-*` records of agent-work/DECISIONS.md (E03 Gate D,
EPIC-E03-F13): two branches appended records under one id and a conflict resolution kept only one side. The
guard compares each merge with its parents and its merge base; sync_main.py and safe_push.py run it.

The guard module is imported inside the tests, so the sync and push tests run (and fail on behaviour) even
before the module exists. Every repository is a temporary one; nothing here reads the live workspace.
"""

from __future__ import annotations

import importlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
GUARD_DIR = REPO_ROOT / "core-skills" / "audit-task" / "scripts"
GUARD_SCRIPT = GUARD_DIR / "ledger_merge_guard.py"
PICK_DIR = REPO_ROOT / "core-skills" / "pick-task" / "scripts"
SYNC_SCRIPT = PICK_DIR / "sync_main.py"
PUSH_SCRIPT = REPO_ROOT / "core-skills" / "safe-git-pr" / "scripts" / "safe_push.py"
LEDGER = "agent-work/DECISIONS.md"


def load_guard():
    if str(GUARD_DIR) not in sys.path:
        sys.path.insert(0, str(GUARD_DIR))
    return importlib.import_module("ledger_merge_guard")


def load_sync_main():
    if str(PICK_DIR) not in sys.path:
        sys.path.insert(0, str(PICK_DIR))
    return importlib.import_module("sync_main")


def git(repo: Path, *args: str, check: bool = True) -> str:
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)
    if check and result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {result.stderr}")
    return result.stdout.strip()


def configure(repo: Path) -> None:
    git(repo, "config", "user.name", "Tester")
    git(repo, "config", "user.email", "tester@test.local")
    git(repo, "config", "commit.gpgsign", "false")


def init_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q", "-b", "main")
    configure(path)


def record(dec_id: str, title: str, *body: str) -> str:
    return f"### {dec_id} — {title}\n" + "".join(f"- {line}\n" for line in body) + "\n"


def ledger(*records: str) -> str:
    return "# DECISIONS.md\n\n## Agent-work decisions\n\n" + "".join(records)


BASE_RECORD = record("DEC-AW-001", "Base decision", "**Decision**: keep the base.", "**Approver**: Billy.")
ALPHA = record("DEC-AW-002", "Alpha approval", "**Decision**: alpha is approved.", "**Approver**: Billy.")
BETA = record("DEC-AW-002", "Beta approval", "**Decision**: beta is approved.", "**Approver**: Billy.")


def write_ledger(repo: Path, text: str) -> None:
    target = repo / LEDGER
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def commit_ledger(repo: Path, text: str, message: str) -> str:
    write_ledger(repo, text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def merge(repo: Path, branch: str, resolved: str | None = None, *, strategy: str | None = None) -> str:
    """Merge `branch` into the current branch with a real merge commit; `resolved` is the ledger the resolution keeps."""
    args = ["merge", "--no-ff", "--no-commit", "-q"]
    if strategy:
        args += ["-s", strategy]
    git(repo, *args, branch, check=False)
    if resolved is not None:
        write_ledger(repo, resolved)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--no-edit", "-m", f"Merge branch '{branch}'")
    return git(repo, "rev-parse", "HEAD")


def run_guard(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(GUARD_SCRIPT), *args], capture_output=True, text=True, check=False)


class GuardFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.repo = self.root / "smart5-docs"
        init_repo(self.repo)
        self.base = commit_ledger(self.repo, ledger(BASE_RECORD), "base ledger")

    def two_branches(self, alpha_text: str, beta_text: str) -> None:
        """Branch `alpha` holds `alpha_text`, branch `beta` holds `beta_text`; both start at the base."""
        git(self.repo, "switch", "-q", "-c", "beta")
        commit_ledger(self.repo, beta_text, "beta")
        git(self.repo, "switch", "-q", "main")
        git(self.repo, "switch", "-q", "-c", "alpha")
        commit_ledger(self.repo, alpha_text, "alpha")


class TestMergeCheck(GuardFixture):
    def test_a_merge_that_drops_a_record_fails(self):
        """Two branches append DEC-AW-002; the resolution keeps alpha only, so beta's record is lost."""
        self.two_branches(ledger(BASE_RECORD, ALPHA), ledger(BASE_RECORD, BETA))
        beta_tip = git(self.repo, "rev-parse", "beta")
        merged = merge(self.repo, "beta", ledger(BASE_RECORD, ALPHA))
        report = load_guard().check_merge(self.repo, merged)
        self.assertFalse(report.ok)
        self.assertEqual([(f.kind, f.record.dec_id, f.parent) for f in report.findings], [("DROPPED", "DEC-AW-002", beta_tip)])
        self.assertIn("Beta approval", report.findings[0].record.title)
        result = run_guard("--repo", str(self.repo), "--commit", merged)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("DROPPED", result.stdout)
        self.assertIn("DEC-AW-002", result.stdout)
        self.assertIn(beta_tip[:7], result.stdout)
        self.assertIn("LEDGER_GUARD: FAIL", result.stdout)

    def test_keeping_every_record_passes(self):
        self.two_branches(ledger(BASE_RECORD, ALPHA), ledger(BASE_RECORD, BETA))
        merged = merge(self.repo, "beta", ledger(BASE_RECORD, ALPHA, BETA))
        report = load_guard().check_merge(self.repo, merged)
        self.assertTrue(report.ok, report.findings)
        self.assertEqual(report.findings, [])
        result = run_guard("--repo", str(self.repo), "--commit", merged)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("LEDGER_GUARD: PASS", result.stdout)

    def test_an_edit_made_on_one_side_is_not_a_drop(self):
        """Alpha edits DEC-AW-001 on purpose; beta still holds the old text, which is therefore not required."""
        edited = record("DEC-AW-001", "Base decision", "**Decision**: keep the base, revised.", "**Approver**: Billy.")
        self.two_branches(ledger(edited), ledger(BASE_RECORD, BETA))
        merged = merge(self.repo, "beta", ledger(edited, BETA))
        report = load_guard().check_merge(self.repo, merged)
        self.assertTrue(report.ok, report.findings)
        self.assertEqual(report.findings, [])

    def test_a_renumbered_record_with_an_added_note_is_kept(self):
        """The resolution renumbers beta to DEC-AW-003, keeps its lines verbatim and adds a note line."""
        renumbered = record(
            "DEC-AW-003", "Beta approval", "**Decision**: beta is approved.", "**Approver**: Billy.",
            "**Note**: renumbered from a duplicate id during the merge.",
        )
        self.two_branches(ledger(BASE_RECORD, ALPHA), ledger(BASE_RECORD, BETA))
        merged = merge(self.repo, "beta", ledger(BASE_RECORD, ALPHA, renumbered))
        report = load_guard().check_merge(self.repo, merged)
        self.assertTrue(report.ok, report.findings)
        self.assertEqual([(f.kind, f.record.dec_id) for f in report.findings], [("KEPT_WITH_ADDITIONS", "DEC-AW-002")])

    def test_a_renumbered_record_whose_line_was_rewritten_fails(self):
        """Review focus 2: rewriting a line of the record during renumbering loses the original text."""
        rewritten = record("DEC-AW-003", "Beta approval", "**Decision**: beta is approved (renumbered).", "**Approver**: Billy.")
        self.two_branches(ledger(BASE_RECORD, ALPHA), ledger(BASE_RECORD, BETA))
        merged = merge(self.repo, "beta", ledger(BASE_RECORD, ALPHA, rewritten))
        report = load_guard().check_merge(self.repo, merged)
        self.assertFalse(report.ok)
        self.assertEqual([f.kind for f in report.findings], ["DROPPED"])

    def test_duplicate_ids_count_as_separate_records(self):
        """DEC-AW-030 exists twice on main; each copy is its own record."""
        first = record("DEC-AW-030", "First thirty", "**Decision**: one.")
        second = record("DEC-AW-030", "Second thirty", "**Decision**: two.")
        guard = load_guard()
        records = guard.parse_records(ledger(BASE_RECORD, first, second))
        self.assertEqual([r.dec_id for r in records], ["DEC-AW-001", "DEC-AW-030", "DEC-AW-030"])
        self.assertNotEqual(records[1].digest, records[2].digest)
        self.two_branches(ledger(BASE_RECORD, ALPHA), ledger(BASE_RECORD, first, second))
        merged = merge(self.repo, "beta", ledger(BASE_RECORD, ALPHA, first))
        report = guard.check_merge(self.repo, merged)
        self.assertFalse(report.ok)
        self.assertEqual([(f.record.dec_id, f.record.title) for f in report.dropped], [("DEC-AW-030", "Second thirty")])

    def test_a_non_merge_commit_passes(self):
        head = commit_ledger(self.repo, ledger(BASE_RECORD, ALPHA), "append")
        report = load_guard().check_merge(self.repo, head)
        self.assertTrue(report.ok)
        result = run_guard("--repo", str(self.repo), "--commit", head)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("not a merge commit", result.stdout)
        self.assertIn("LEDGER_GUARD: PASS", result.stdout)

    def test_without_a_merge_base_every_parent_record_is_required(self):
        """Review focus 6: unrelated histories have no merge base, so nothing counts as removed on purpose."""
        git(self.repo, "switch", "-q", "--orphan", "other")
        commit_ledger(self.repo, ledger(BETA), "unrelated ledger")
        git(self.repo, "switch", "-q", "main")
        git(self.repo, "merge", "--no-ff", "--no-commit", "-q", "--allow-unrelated-histories", "other", check=False)
        write_ledger(self.repo, ledger(BASE_RECORD))
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "--no-edit", "-m", "merge unrelated")
        report = load_guard().check_merge(self.repo, "HEAD")
        self.assertEqual([(f.kind, f.record.title) for f in report.findings], [("DROPPED", "Beta approval")])

    def test_an_octopus_merge_requires_the_records_of_every_parent(self):
        """Review focus 6: three parents, one base; a merge tree that kept only the base loses both appended records."""
        self.two_branches(ledger(BASE_RECORD, ALPHA), ledger(BASE_RECORD, BETA))
        tree = git(self.repo, "rev-parse", f"{self.base}^{{tree}}")
        octopus = git(self.repo, "commit-tree", tree, "-p", "main", "-p", "alpha", "-p", "beta", "-m", "octopus")
        report = load_guard().check_merge(self.repo, octopus)
        self.assertEqual(
            sorted((f.kind, f.record.title, f.parent) for f in report.findings),
            [("DROPPED", "Alpha approval", git(self.repo, "rev-parse", "alpha")), ("DROPPED", "Beta approval", git(self.repo, "rev-parse", "beta"))],
        )

    def test_removed_records_lists_only_records_that_left_or_changed(self):
        guard = load_guard()
        old = ledger(BASE_RECORD, ALPHA)
        self.assertEqual(guard.removed_records(old, ledger(BASE_RECORD, ALPHA, BETA)), [])
        edited = record("DEC-AW-002", "Alpha approval", "**Decision**: alpha is approved, edited.", "**Approver**: Billy.")
        self.assertEqual([r.title for r in guard.removed_records(old, ledger(BASE_RECORD, edited))], ["Alpha approval"])
        self.assertEqual(guard.removed_records("", ledger(BASE_RECORD)), [])

    def test_hash_decision_ids_are_parsed_and_guarded(self):
        guard = load_guard()
        hash_a = record("DEC-AW-20261220-a1b2", "Hash alpha", "**Decision**: alpha hash.", "**Ref**: DEC-AW-20261220-a1b2c.")
        hash_b = record("DEC-AW-20261220-dead", "Hash beta", "**Decision**: beta hash.")
        malformed = record("DEC-AW-20261220-a1b2c", "Malformed five hex", "**Decision**: ignored.")
        parsed = guard.parse_records(ledger(BASE_RECORD, hash_a, hash_b, malformed))
        self.assertEqual([r.dec_id for r in parsed], ["DEC-AW-001", "DEC-AW-20261220-a1b2", "DEC-AW-20261220-dead"])
        self.assertIn("DEC-AW-20261220-a1b2c", "\n".join(parsed[1].lines))
        self.two_branches(ledger(BASE_RECORD, hash_a), ledger(BASE_RECORD, hash_b))
        merged = merge(self.repo, "beta", ledger(BASE_RECORD, hash_a))
        report = guard.check_merge(self.repo, merged)
        self.assertFalse(report.ok)
        self.assertEqual([(f.kind, f.record.dec_id) for f in report.dropped], [("DROPPED", "DEC-AW-20261220-dead")])

    def test_renumbering_between_legacy_and_hash_id_keeps_content(self):
        guard = load_guard()
        hash_beta = record(
            "DEC-AW-20261220-beef", "Beta approval", "**Decision**: beta is approved.", "**Approver**: Billy.",
            "**Note**: converted to hash id.",
        )
        self.two_branches(ledger(BASE_RECORD, ALPHA), ledger(BASE_RECORD, BETA))
        merged = merge(self.repo, "beta", ledger(BASE_RECORD, ALPHA, hash_beta))
        report = guard.check_merge(self.repo, merged)
        self.assertTrue(report.ok, report.findings)
        self.assertEqual([(f.kind, f.record.dec_id) for f in report.findings], [("KEPT_WITH_ADDITIONS", "DEC-AW-002")])

    def test_hash_id_with_rewritten_line_fails(self):
        guard = load_guard()
        hash_orig = record("DEC-AW-20261220-00ff", "Hash decision", "**Decision**: keep exact text.")
        hash_rewritten = record("DEC-AW-20261220-11ee", "Hash decision", "**Decision**: keep changed text.")
        self.two_branches(ledger(BASE_RECORD, ALPHA), ledger(BASE_RECORD, hash_orig))
        merged = merge(self.repo, "beta", ledger(BASE_RECORD, ALPHA, hash_rewritten))
        report = guard.check_merge(self.repo, merged)
        self.assertFalse(report.ok)
        self.assertEqual([f.kind for f in report.findings], ["DROPPED"])


class TestRangeCheck(GuardFixture):
    def ours_merge_dropping_beta(self) -> str:
        """`main` takes `-s ours` from a branch that appended beta: the merge keeps main's file whole."""
        git(self.repo, "switch", "-q", "-c", "beta")
        commit_ledger(self.repo, ledger(BASE_RECORD, BETA), "beta")
        git(self.repo, "switch", "-q", "main")
        commit_ledger(self.repo, ledger(BASE_RECORD, ALPHA), "alpha")
        return merge(self.repo, "beta", strategy="ours")

    def test_an_ours_merge_is_checked(self):
        merged = self.ours_merge_dropping_beta()
        self.assertEqual(git(self.repo, "rev-parse", f"{merged}:{LEDGER}"), git(self.repo, "rev-parse", f"{merged}^1:{LEDGER}"))
        guard = load_guard()
        report = guard.check_range(self.repo, self.base, "HEAD")
        self.assertFalse(report.ok)
        self.assertEqual([(f.kind, f.record.dec_id, f.merge) for f in report.findings], [("DROPPED", "DEC-AW-002", merged)])
        # A later pull-request style merge of this history passes on its own: only the range scan sees the loss.
        git(self.repo, "switch", "-q", "-c", "release-base", self.base)
        later = merge(self.repo, "main")
        self.assertTrue(guard.check_merge(self.repo, later).ok)
        self.assertFalse(guard.check_range(self.repo, self.base, later).ok)

    def test_a_record_restored_at_the_head_passes(self):
        merged = self.ours_merge_dropping_beta()
        restored = record(
            "DEC-AW-003", "Beta approval", "**Decision**: beta is approved.", "**Approver**: Billy.",
            "**Note**: restored after merge dropped it as DEC-AW-002.",
        )
        commit_ledger(self.repo, ledger(BASE_RECORD, ALPHA, restored), "restore beta")
        report = load_guard().check_range(self.repo, self.base, "HEAD")
        self.assertTrue(report.ok, report.findings)
        self.assertEqual([(f.kind, f.record.dec_id, f.merge) for f in report.findings], [("RESTORED", "DEC-AW-002", merged)])
        result = run_guard("--repo", str(self.repo), "--range", f"{self.base}..HEAD")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESTORED", result.stdout)

    def test_a_merge_that_leaves_the_ledger_untouched_is_skipped(self):
        git(self.repo, "switch", "-q", "-c", "code")
        (self.repo / "README.md").write_text("readme\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "readme")
        git(self.repo, "switch", "-q", "main")
        merge(self.repo, "code")
        report = load_guard().check_range(self.repo, self.base, "HEAD")
        self.assertTrue(report.ok)
        self.assertEqual(report.checked_merges, [])


class TestCommandLine(GuardFixture):
    def test_exit_codes_are_zero_one_and_two(self):
        git(self.repo, "switch", "-q", "-c", "beta")
        commit_ledger(self.repo, ledger(BASE_RECORD, BETA), "beta")
        git(self.repo, "switch", "-q", "main")
        commit_ledger(self.repo, ledger(BASE_RECORD, ALPHA), "alpha")
        dropped = merge(self.repo, "beta", strategy="ours")
        cases = {
            0: [("--repo", str(self.repo), "--commit", self.base), ("--repo", str(self.repo), "--range", f"{dropped}..HEAD")],
            1: [("--repo", str(self.repo), "--commit", dropped), ("--repo", str(self.repo), "--range", f"{self.base}..HEAD")],
            2: [
                ("--repo", str(self.repo)),
                ("--repo", str(self.repo), "--range", "HEAD"),
                ("--repo", str(self.repo), "--commit", "no-such-revision"),
                ("--repo", str(self.root / "missing"), "--commit", "HEAD"),
            ],
        }
        for expected, invocations in cases.items():
            for args in invocations:
                with self.subTest(args=args):
                    result = run_guard(*args)
                    self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        self.assertEqual(run_guard("--repo", str(self.repo), "--commit", dropped, "--file", "agent-work/OTHER.md").returncode, 0)


class TestSyncMainGuard(unittest.TestCase):
    """sync_main.py refuses to move local main onto a remote main whose merges dropped a record."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        self.origin = root / "origin.git"
        git(root, "init", "-q", "--bare", "-b", "main", str(self.origin))
        self.ws = root / "workspace"
        self.ws.mkdir()
        self.local = self.ws / "smart5-docs"
        git(root, "clone", "-q", str(self.origin), str(self.local))
        configure(self.local)
        git(self.local, "symbolic-ref", "HEAD", "refs/heads/main")
        commit_ledger(self.local, ledger(BASE_RECORD), "base ledger")
        git(self.local, "push", "-q", "origin", "main")
        self.other = root / "other"
        git(root, "clone", "-q", str(self.origin), str(self.other))
        configure(self.other)
        git(self.other, "switch", "-q", "-c", "beta")
        commit_ledger(self.other, ledger(BASE_RECORD, BETA), "beta")
        git(self.other, "switch", "-q", "main")
        commit_ledger(self.other, ledger(BASE_RECORD, ALPHA), "alpha")
        merge(self.other, "beta", strategy="ours")
        git(self.other, "push", "-q", "origin", "main")
        self.local_main = git(self.local, "rev-parse", "refs/heads/main")

    def test_sync_stops_when_a_merge_dropped_a_record(self):
        result = load_sync_main().sync_repository_main(self.local)
        self.assertEqual(result["status"], "LEDGER_RECORD_DROPPED", result)
        self.assertIn("DEC-AW-002", result["message"])
        self.assertIn("append-only", result["message"])
        self.assertEqual(git(self.local, "rev-parse", "refs/heads/main"), self.local_main)
        cli = subprocess.run(
            [sys.executable, str(SYNC_SCRIPT), "--workspace", str(self.ws), "--repos", "smart5-docs", "--task-id", "TASK-E00-099"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(cli.returncode, 1, cli.stdout + cli.stderr)
        self.assertIn("LEDGER_RECORD_DROPPED", cli.stdout)
        self.assertNotIn("Auto-Setting Up Task Branch", cli.stdout)
        self.assertEqual(git(self.local, "rev-parse", "refs/heads/main"), self.local_main)

    def test_sync_stops_when_a_merge_deletes_the_ledger(self):
        other = self.ws / "smart5-docs-del"
        git(self.ws, "clone", "-q", str(self.origin), str(other))
        configure(other)
        git(other, "switch", "-q", "-c", "gamma")
        commit_ledger(other, ledger(BASE_RECORD, ALPHA, BETA), "gamma")
        git(other, "switch", "-q", "main")
        git(other, "merge", "-q", "--no-ff", "--no-commit", "gamma")
        git(other, "rm", "-f", "-q", "agent-work/DECISIONS.md")
        git(other, "commit", "-q", "--no-edit")
        git(other, "push", "-q", "origin", "main")
        result = load_sync_main().sync_repository_main(self.local)
        self.assertEqual(result["status"], "LEDGER_RECORD_DROPPED", result)
        self.assertEqual(git(self.local, "rev-parse", "refs/heads/main"), self.local_main)

    def test_sync_pulls_once_the_record_is_restored(self):
        restored = record(
            "DEC-AW-003", "Beta approval", "**Decision**: beta is approved.", "**Approver**: Billy.",
            "**Note**: restored after a merge dropped it.",
        )
        commit_ledger(self.other, ledger(BASE_RECORD, ALPHA, restored), "restore beta")
        git(self.other, "push", "-q", "origin", "main")
        result = load_sync_main().sync_repository_main(self.local)
        self.assertEqual(result["status"], "PULLED", result)
        self.assertEqual(git(self.local, "rev-parse", "refs/heads/main"), git(self.other, "rev-parse", "HEAD"))


class TestSafePushGuard(unittest.TestCase):
    """safe_push.py refuses to publish a branch whose merges dropped a record."""

    BRANCH = "billy-20261126-task-e00-099"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.origin = self.root / "origin.git"
        git(self.root, "init", "-q", "--bare", "-b", "main", str(self.origin))
        self.repo = self.root / "smart5-docs"
        git(self.root, "clone", "-q", str(self.origin), str(self.repo))
        configure(self.repo)
        git(self.repo, "symbolic-ref", "HEAD", "refs/heads/main")
        self.receipts = self.root / "receipts"

    def publish_base(self, text: str | None) -> None:
        if text is None:
            (self.repo / "README.md").write_text("readme\n", encoding="utf-8")
            git(self.repo, "add", "-A")
            git(self.repo, "commit", "-q", "-m", "base")
        else:
            commit_ledger(self.repo, text, "base ledger")
        git(self.repo, "push", "-q", "origin", "main")

    def push(self, *extra: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(PUSH_SCRIPT), "--repo", str(self.repo), "--base", "main", "--receipt-dir", str(self.receipts), *extra],
            capture_output=True, text=True, check=False,
        )

    def remote_branch(self) -> str:
        return git(self.repo, "ls-remote", "--heads", "origin", f"refs/heads/{self.BRANCH}")

    def test_push_is_refused_and_nothing_is_published(self):
        self.publish_base(ledger(BASE_RECORD))
        git(self.repo, "switch", "-q", "-c", "beta")
        commit_ledger(self.repo, ledger(BASE_RECORD, BETA), "beta")
        git(self.repo, "switch", "-q", "-c", self.BRANCH, "main")
        commit_ledger(self.repo, ledger(BASE_RECORD, ALPHA), "alpha")
        merge(self.repo, "beta", strategy="ours")
        for extra in (("--dry-run",), ()):
            with self.subTest(extra=extra):
                result = self.push(*extra)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn("LEDGER_RECORD_DROPPED", result.stderr)
                self.assertIn("DEC-AW-002", result.stderr)
                self.assertNotIn(str(self.origin), result.stderr)
                self.assertEqual(self.remote_branch(), "")
                self.assertFalse(self.receipts.exists() and any(self.receipts.iterdir()))

    def test_a_repo_without_the_ledger_is_unaffected(self):
        self.publish_base(None)
        git(self.repo, "switch", "-q", "-c", self.BRANCH)
        (self.repo / "notes.txt").write_text("work\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "chore: update notes")
        result = self.push()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("PUSH_SUCCEEDED", result.stdout)
        self.assertNotEqual(self.remote_branch(), "")
        self.assertEqual(len(list(self.receipts.iterdir())), 1)

    def test_a_merge_that_deletes_the_ledger_is_blocked(self):
        self.publish_base(ledger(BASE_RECORD))
        git(self.repo, "switch", "-q", "-c", "beta")
        commit_ledger(self.repo, ledger(BASE_RECORD, BETA), "beta")
        git(self.repo, "switch", "-q", "-c", self.BRANCH, "main")
        commit_ledger(self.repo, ledger(BASE_RECORD, ALPHA), "alpha")
        git(self.repo, "merge", "-q", "--no-ff", "--no-commit", "-s", "ours", "beta")
        git(self.repo, "rm", "-f", "-q", "agent-work/DECISIONS.md")
        git(self.repo, "commit", "-q", "--no-edit")
        result = self.push("--dry-run")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("LEDGER_RECORD_DROPPED", result.stderr)
        self.assertEqual(self.remote_branch(), "")

    def test_an_unfetched_base_blocks_and_asks_for_a_fetch(self):
        """Review focus 5: the remote base moved and this clone never fetched it, so the range cannot be read."""
        self.publish_base(ledger(BASE_RECORD))
        other = self.root / "other"
        git(self.root, "clone", "-q", str(self.origin), str(other))
        configure(other)
        commit_ledger(other, ledger(BASE_RECORD, ALPHA), "alpha on main")
        git(other, "push", "-q", "origin", "main")
        git(self.repo, "switch", "-q", "-c", self.BRANCH)
        commit_ledger(self.repo, ledger(BASE_RECORD, BETA), "beta")
        result = self.push("--dry-run")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("git fetch", result.stderr)
        self.assertEqual(self.remote_branch(), "")


if __name__ == "__main__":
    unittest.main()
