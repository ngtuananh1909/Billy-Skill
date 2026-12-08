"""Parity test for scripts shared by pick-task and audit-task (TASK-E00-013).

Each shared script is authored once in audit-task/scripts and copied byte for byte into
pick-task/scripts, in both the core-skills tree and its skills mirror. A drifting copy
would make the two skills read the ledger differently, so any difference fails here.
"""

from pathlib import Path
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]

# Extend this list whenever a script becomes shared between the two skills.
SHARED_SCRIPTS = [
    "workspace_state.py",
    "audit_preflight.py",
    "classify_change.py",
    "risk_rules.json",
    "pg_test_run.py",
    "ledger_merge_guard.py",
]

TREES = ("core-skills", "skills")
CANONICAL = ("audit-task", "scripts")
COPIES = (("pick-task", "scripts"),)


class TestSharedScriptParity(unittest.TestCase):
    def test_every_shared_script_exists_and_is_identical_everywhere(self):
        for name in SHARED_SCRIPTS:
            canonical = REPO_ROOT / TREES[0] / CANONICAL[0] / CANONICAL[1] / name
            self.assertTrue(canonical.is_file(), f"canonical copy missing: {canonical}")
            expected = canonical.read_bytes()
            candidates = [
                REPO_ROOT / tree / skill / folder / name
                for tree in TREES
                for skill, folder in (CANONICAL, *COPIES)
            ]
            for path in candidates:
                with self.subTest(copy=str(path.relative_to(REPO_ROOT))):
                    self.assertTrue(path.is_file(), f"missing copy: {path}")
                    self.assertEqual(path.read_bytes(), expected, f"{path} differs from {canonical}")

    def test_the_ledger_guard_is_identical_in_safe_git_pr(self):
        """safe_push.py imports the merge guard from its own folder, so safe-git-pr ships a third copy (TASK-E00-015)."""
        canonical = REPO_ROOT / TREES[0] / CANONICAL[0] / CANONICAL[1] / "ledger_merge_guard.py"
        self.assertTrue(canonical.is_file(), f"canonical copy missing: {canonical}")
        for tree in TREES:
            path = REPO_ROOT / tree / "safe-git-pr" / "scripts" / "ledger_merge_guard.py"
            with self.subTest(copy=str(path.relative_to(REPO_ROOT))):
                self.assertTrue(path.is_file(), f"missing copy: {path}")
                self.assertEqual(path.read_bytes(), canonical.read_bytes(), f"{path} differs from {canonical}")

    def test_workspace_state_is_identical_in_auto_task(self):
        """scan_tasks.py imports workspace_state from its own folder, so auto-task ships a parity-checked copy."""
        canonical = REPO_ROOT / TREES[0] / CANONICAL[0] / CANONICAL[1] / "workspace_state.py"
        self.assertTrue(canonical.is_file(), f"canonical copy missing: {canonical}")
        for tree in TREES:
            path = REPO_ROOT / tree / "auto-task" / "scripts" / "workspace_state.py"
            with self.subTest(copy=str(path.relative_to(REPO_ROOT))):
                self.assertTrue(path.is_file(), f"missing copy: {path}")
                self.assertEqual(path.read_bytes(), canonical.read_bytes(), f"{path} differs from {canonical}")

    def test_the_parity_list_covers_every_same_named_script_in_both_skills(self):
        """A script present in both skills' scripts folders must be listed above or differ on purpose."""
        audit_dir = REPO_ROOT / "core-skills" / "audit-task" / "scripts"
        pick_dir = REPO_ROOT / "core-skills" / "pick-task" / "scripts"
        same_named = {p.name for p in [*audit_dir.glob("*.py"), *audit_dir.glob("*.json")]} & {
            p.name for p in [*pick_dir.glob("*.py"), *pick_dir.glob("*.json")]
        }
        unlisted = sorted(same_named - set(SHARED_SCRIPTS))
        self.assertEqual(unlisted, [], f"same-named scripts missing from SHARED_SCRIPTS: {unlisted}")


if __name__ == "__main__":
    unittest.main()
