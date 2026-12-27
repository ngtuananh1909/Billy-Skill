"""Tests for Cross-Platform Installer, Updater, Verifier, and Uninstaller scripts."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]


def run_cmd(*args, env=None):
    return subprocess.run(list(args), env=env, text=True, capture_output=True, check=False)


class TestInstallers(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.fake_home = Path(self.temp_dir) / "home"
        self.fake_home.mkdir()
        self.env = dict(os.environ, HOME=str(self.fake_home), USERPROFILE=str(self.fake_home))

    def tearDown(self):
        shutil.rmtree(self.temp_dir)

    def test_bash_scripts_syntax(self):
        """Verify syntax of all Bash scripts using bash -n."""
        for script_name in ("install.sh", "update.sh", "verify.sh", "uninstall.sh"):
            script_path = REPO_ROOT / script_name
            self.assertTrue(script_path.is_file())
            res = run_cmd("bash", "-n", str(script_path))
            self.assertEqual(res.returncode, 0, f"Syntax error in {script_name}: {res.stderr}")

    def test_installer_dry_run_zero_writes(self):
        """Ensure install.sh --dry-run writes zero files to disk."""
        install_sh = REPO_ROOT / "install.sh"
        res = run_cmd("bash", str(install_sh), "--dry-run", env=self.env)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("[DRY-RUN] Complete. Zero bytes written.", res.stdout)

        # Confirm no target dirs or state files created in fake home
        state_dir = self.fake_home / ".local/state/billy-skill"
        self.assertFalse(state_dir.exists())
        self.assertFalse((self.fake_home / ".gemini").exists())

    def test_installer_execution_and_verify(self):
        """Test real installation, verify health, and state file creation."""
        install_sh = REPO_ROOT / "install.sh"
        verify_sh = REPO_ROOT / "verify.sh"

        # 1. Install
        res = run_cmd("bash", str(install_sh), "--no-bmad", env=self.env)
        self.assertEqual(res.returncode, 0, res.stderr)

        # 2. Check state file
        state_file = self.fake_home / ".local/state/billy-skill/install-state.json"
        self.assertTrue(state_file.is_file())
        with open(state_file, "r", encoding="utf-8") as f:
            state = json.load(f)
        self.assertIn("installed_destinations", state)
        self.assertEqual(state["scope"], "user")

        # 3. Check installed skill files in gemini destination
        gemini_skills = self.fake_home / ".gemini/config/skills"
        self.assertTrue((gemini_skills / "jira-sync/SKILL.md").is_file())
        self.assertTrue((gemini_skills / "pick-task/SKILL.md").is_file())
        self.assertTrue((gemini_skills / "audit-task/SKILL.md").is_file())

        # 4. Run verify.sh
        v_res = run_cmd("bash", str(verify_sh), env=self.env)
        self.assertEqual(v_res.returncode, 0, v_res.stderr)
        self.assertIn("ALL CHECKS PASSED", v_res.stdout)

    def test_updater_dry_run_and_idempotence(self):
        """Test updater dry-run and clean no-op when up-to-date."""
        install_sh = REPO_ROOT / "install.sh"
        update_sh = REPO_ROOT / "update.sh"

        # Install first
        res = run_cmd("bash", str(install_sh), "--no-bmad", env=self.env)
        self.assertEqual(res.returncode, 0, res.stderr)

        # Update dry-run
        u_dry = run_cmd("bash", str(update_sh), "--no-bmad", "--dry-run", env=self.env)
        self.assertEqual(u_dry.returncode, 0, u_dry.stderr)
        self.assertIn("0 updates pending", u_dry.stdout)

        # Real update (no-op)
        u_real = run_cmd("bash", str(update_sh), "--no-bmad", env=self.env)
        self.assertEqual(u_real.returncode, 0, u_real.stderr)

    def test_collision_backup_and_uninstall_safety(self):
        """Test collision backup generation on update and safe manifest-owned uninstall."""
        install_sh = REPO_ROOT / "install.sh"
        uninstall_sh = REPO_ROOT / "uninstall.sh"

        # Install first
        run_cmd("bash", str(install_sh), "--no-bmad", env=self.env)

        # Create an unrelated custom skill in installed dir
        custom_skill = self.fake_home / ".gemini/config/skills/my-custom-unrelated-skill"
        custom_skill.mkdir(parents=True)
        (custom_skill / "SKILL.md").write_text("# Custom Skill\n")

        # Re-install with modified file to trigger collision backup
        target_skill_md = self.fake_home / ".gemini/config/skills/jira-sync/SKILL.md"
        target_skill_md.write_text("# Local modified skill\n")

        # Run install again
        res2 = run_cmd("bash", str(install_sh), "--no-bmad", env=self.env)
        self.assertEqual(res2.returncode, 0, res2.stderr)

        # Check backup directory created
        backup_root = self.fake_home / ".local/state/billy-skill/backups"
        self.assertTrue(backup_root.is_dir())
        backups = list(backup_root.rglob("jira-sync"))
        self.assertGreaterEqual(len(backups), 1)

        # Run uninstall.sh
        un_res = run_cmd("bash", str(uninstall_sh), env=self.env)
        self.assertEqual(un_res.returncode, 0, un_res.stderr)

        # Verify manifest-owned skills removed
        self.assertFalse((self.fake_home / ".gemini/config/skills/jira-sync").exists())

        # Verify unrelated custom skill is PRESERVED!
        self.assertTrue(custom_skill.is_dir())
        self.assertTrue((custom_skill / "SKILL.md").is_file())

    def test_legacy_state_dir_fallback_on_update_and_uninstall(self):
        """Legacy ~/.local/state/smart5-skills/install-state.json is read by update/uninstall."""
        install_sh = REPO_ROOT / "install.sh"
        update_sh = REPO_ROOT / "update.sh"
        uninstall_sh = REPO_ROOT / "uninstall.sh"

        # Install, then move state dir to legacy location
        res = run_cmd("bash", str(install_sh), "--no-bmad", env=self.env)
        self.assertEqual(res.returncode, 0, res.stderr)
        new_state = self.fake_home / ".local/state/billy-skill"
        legacy_state = self.fake_home / ".local/state/smart5-skills"
        shutil.move(str(new_state), str(legacy_state))
        self.assertFalse(new_state.exists())
        self.assertTrue((legacy_state / "install-state.json").is_file())

        u_dry = run_cmd("bash", str(update_sh), "--no-bmad", "--dry-run", env=self.env)
        self.assertEqual(u_dry.returncode, 0, u_dry.stderr)

        un_res = run_cmd("bash", str(uninstall_sh), env=self.env)
        self.assertEqual(un_res.returncode, 0, un_res.stderr)
        self.assertFalse((self.fake_home / ".gemini/config/skills/jira-sync").exists())


if __name__ == "__main__":
    unittest.main()
