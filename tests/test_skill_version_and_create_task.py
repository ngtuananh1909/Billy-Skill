"""Hermetic unit tests for check_skill_version.py, new_decision_id.py, and create-task/scripts/new_id.py."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
CHECK_VERSION_SCRIPT = REPO_ROOT / "resources" / "scripts" / "check_skill_version.py"
NEW_DECISION_ID_SCRIPT = REPO_ROOT / "resources" / "scripts" / "new_decision_id.py"
CREATE_TASK_SCRIPT = REPO_ROOT / "core-skills" / "create-task" / "scripts" / "new_id.py"

HASH_DECISION_RE = re.compile(r"^DEC-AW-\d{8}-[0-9a-f]{4}$")


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _run_py(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _write_fake_repo(root: Path, skill_name: str = "demo-skill", fm_version: str | None = "2.0.0", mf_version: str | None = "2.0.0") -> Path:
    skill_dir = root / "core-skills" / skill_name
    skill_dir.mkdir(parents=True, exist_ok=True)
    fm_lines = ["---", f"name: {skill_name}"]
    if fm_version is not None:
        fm_lines.append(f'version: "{fm_version}"')
    fm_lines.append('description: "Demo skill."')
    fm_lines.append("---")
    fm_lines.append("")
    fm_lines.append(f"# {skill_name}")
    (skill_dir / "SKILL.md").write_text("\n".join(fm_lines) + "\n", encoding="utf-8")

    entry: dict[str, str] = {"name": skill_name, "path": f"core-skills/{skill_name}", "description": "Demo"}
    if mf_version is not None:
        entry["version"] = mf_version
    manifest = {"name": "Smart5-Skill", "version": "2.0.0", "skills": [entry]}
    (root / "MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return skill_dir / "SKILL.md"


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )


class TestCheckSkillVersion(unittest.TestCase):
    def test_check_repo_passes_on_real_repo(self):
        proc = _run_py(CHECK_VERSION_SCRIPT, "--repo", str(REPO_ROOT), "--check-repo", "--json")
        self.assertEqual(proc.returncode, 0, msg=proc.stderr + proc.stdout)
        data = json.loads(proc.stdout)
        self.assertTrue(data["ok"])
        self.assertGreaterEqual(data["checked_count"], 14)
        self.assertIn("create-task", data["skills"])

    def test_check_repo_detects_mismatch_and_invalid_semver(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _write_fake_repo(repo, "alpha", fm_version="2.0.0", mf_version="2.0.1")
            proc = _run_py(CHECK_VERSION_SCRIPT, "--repo", str(repo), "--check-repo", "--json")
            self.assertEqual(proc.returncode, 1)
            data = json.loads(proc.stdout)
            self.assertFalse(data["ok"])
            self.assertTrue(any("mismatch" in err for err in data["errors"]))

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _write_fake_repo(repo, "alpha", fm_version="v2.0", mf_version="2.0.0")
            proc = _run_py(CHECK_VERSION_SCRIPT, "--repo", str(repo), "--check-repo", "--json")
            self.assertEqual(proc.returncode, 1)
            data = json.loads(proc.stdout)
            self.assertTrue(any("invalid SemVer" in err for err in data["errors"]))

    def test_check_repo_detects_missing_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _write_fake_repo(repo, "alpha", fm_version=None, mf_version="2.0.0")
            proc = _run_py(CHECK_VERSION_SCRIPT, "--repo", str(repo), "--check-repo", "--json")
            self.assertEqual(proc.returncode, 1)
            data = json.loads(proc.stdout)
            self.assertTrue(any("missing 'version'" in err for err in data["errors"]))

    def test_tier1_local_match_and_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            installed_md = _write_fake_repo(repo, "alpha", fm_version="2.0.0", mf_version="2.0.0")

            ok_proc = _run_py(
                CHECK_VERSION_SCRIPT,
                "--repo",
                str(repo),
                "--skill",
                "alpha",
                "--installed-skill-md",
                str(installed_md),
                "--no-remote",
            )
            self.assertEqual(ok_proc.returncode, 0, msg=ok_proc.stderr)

            stale_md = Path(tmp) / "installed-SKILL.md"
            stale_md.write_text("---\nname: alpha\nversion: \"1.0.0\"\ndescription: old\n---\n", encoding="utf-8")
            bad_proc = _run_py(
                CHECK_VERSION_SCRIPT,
                "--repo",
                str(repo),
                "--skill",
                "alpha",
                "--installed-skill-md",
                str(stale_md),
                "--no-remote",
            )
            self.assertEqual(bad_proc.returncode, 1)
            self.assertIn("update", bad_proc.stderr.lower())

    def test_tier2_offline_warning_exits_zero_when_tier1_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            installed_md = _write_fake_repo(repo, "alpha", fm_version="2.0.0", mf_version="2.0.0")
            # Not a git repo / no remote -> Tier 2 fetch fails gracefully
            proc = _run_py(
                CHECK_VERSION_SCRIPT,
                "--repo",
                str(repo),
                "--skill",
                "alpha",
                "--installed-skill-md",
                str(installed_md),
                "--timeout",
                "2",
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertIn("OFFLINE_WARNING", proc.stderr)

    def test_tier2_blocks_when_origin_main_has_newer_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            remote = tmp_path / "remote.git"
            _git(tmp_path, "init", "--bare", "-b", "main", str(remote))

            author = tmp_path / "author"
            author.mkdir()
            _git(author, "init", "-b", "main")
            _git(author, "config", "user.email", "test@example.com")
            _git(author, "config", "user.name", "Test User")
            _write_fake_repo(author, "alpha", fm_version="2.0.0", mf_version="2.0.0")
            _git(author, "add", ".")
            _git(author, "commit", "-m", "v2.0.0")
            _git(author, "remote", "add", "origin", str(remote))
            _git(author, "push", "-u", "origin", "main")

            clone = tmp_path / "clone"
            _git(tmp_path, "clone", str(remote), str(clone))
            installed_md = clone / "core-skills" / "alpha" / "SKILL.md"

            # Advance remote to 2.1.0
            _write_fake_repo(author, "alpha", fm_version="2.1.0", mf_version="2.1.0")
            _git(author, "add", ".")
            _git(author, "commit", "-m", "v2.1.0")
            _git(author, "push", "origin", "main")

            proc = _run_py(
                CHECK_VERSION_SCRIPT,
                "--repo",
                str(clone),
                "--skill",
                "alpha",
                "--installed-skill-md",
                str(installed_md),
            )
            self.assertEqual(proc.returncode, 1, msg=proc.stderr + proc.stdout)
            self.assertIn("git pull", proc.stderr)
            self.assertIn("2.1.0", proc.stderr)


class TestNewDecisionId(unittest.TestCase):
    def test_generates_hash_id_and_json_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            decisions = Path(tmp) / "DECISIONS.md"
            decisions.write_text("### DEC-AW-001\nOld decision\n### DEC-AW-20261220-abcd\nHash decision\n", encoding="utf-8")
            proc = _run_py(
                NEW_DECISION_ID_SCRIPT,
                "--decisions-file",
                str(decisions),
                "--date",
                "20261220",
                "--json",
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            data = json.loads(proc.stdout)
            self.assertRegex(data["decision_id"], HASH_DECISION_RE)
            self.assertTrue(data["decision_id"].startswith("DEC-AW-20261220-"))
            self.assertNotEqual(data["decision_id"], "DEC-AW-20261220-abcd")
            self.assertTrue(data["file_exists"])
            self.assertEqual(data["existing_count"], 2)

    def test_avoids_collision_with_existing_id(self):
        mod = _load_module("new_decision_id_test_mod", NEW_DECISION_ID_SCRIPT)
        with tempfile.TemporaryDirectory() as tmp:
            decisions = Path(tmp) / "DECISIONS.md"
            decisions.write_text("### DEC-AW-20261220-aaaa\n", encoding="utf-8")
            with mock.patch.object(mod.secrets, "token_hex", side_effect=["aaaa", "bbbb"]):
                decision_id, _ = mod.generate_decision_id(decisions, "20261220")
            self.assertEqual(decision_id, "DEC-AW-20261220-bbbb")

    def test_missing_file_and_invalid_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "NEW_DECISIONS.md"
            ok_proc = _run_py(NEW_DECISION_ID_SCRIPT, "--decisions-file", str(missing), "--date", "20261220", "--json")
            self.assertEqual(ok_proc.returncode, 0, msg=ok_proc.stderr)
            self.assertFalse(json.loads(ok_proc.stdout)["file_exists"])

            bad_proc = _run_py(NEW_DECISION_ID_SCRIPT, "--decisions-file", str(missing), "--date", "2026-12-20")
            self.assertEqual(bad_proc.returncode, 2)


class TestCreateTaskNewId(unittest.TestCase):
    def test_all_four_types_dry_run_do_not_modify_file(self):
        expected_prefixes = {
            "bug": "TASK-BUG-20261220-",
            "hotfix": "TASK-HF-20261220-",
            "backlog": "TASK-AD-20261220-",
            "chore": "TASK-CH-20261220-",
        }
        with tempfile.TemporaryDirectory() as tmp:
            tasks_file = Path(tmp) / "TASKS.md"
            original = "# TASKS\n\n## E00 — Foundation\n\n| Task |\n|---|\n| TASK-E00-001 |\n"
            tasks_file.write_text(original, encoding="utf-8")

            for task_type, prefix in expected_prefixes.items():
                proc = _run_py(
                    CREATE_TASK_SCRIPT,
                    "--type",
                    task_type,
                    "--tasks-file",
                    str(tasks_file),
                    "--repo",
                    "Backend",
                    "--title",
                    f"Fix {task_type} issue",
                    "--date",
                    "20261220",
                    "--json",
                )
                self.assertEqual(proc.returncode, 0, msg=proc.stderr)
                payload = json.loads(proc.stdout)
                self.assertFalse(payload["applied"])
                self.assertTrue(payload["task_id"].startswith(prefix), payload["task_id"])
                self.assertRegex(payload["task_id"], rf"^{re.escape(prefix)}[0-9a-f]{{4}}$")
                self.assertEqual(tasks_file.read_text(encoding="utf-8"), original)

    def test_apply_creates_adhoc_section_with_18_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            tasks_file = Path(tmp) / "TASKS.md"
            tasks_file.write_text("# TASKS\n\n## E00 — Foundation\n", encoding="utf-8")
            proc = _run_py(
                CREATE_TASK_SCRIPT,
                "--type",
                "bug",
                "--tasks-file",
                str(tasks_file),
                "--repo",
                "Frontend",
                "--title",
                "Fix crash | empty list",
                "--desc-vi",
                "Sửa lỗi crash khi danh sách rỗng",
                "--depends-on",
                "TASK-E00-006",
                "--assignee",
                "tanphat",
                "--sprint",
                "S1",
                "--manual-test",
                "Mở trang rỗng và kiểm tra không văng lỗi.",
                "--date",
                "20261220",
                "--apply",
                "--json",
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["applied"])
            self.assertEqual(payload["section_action"], "created_section_and_table")

            text = tasks_file.read_text(encoding="utf-8")
            self.assertIn("## Ad-hoc Backlog / Hotfix / Bugs", text)
            row_line = [line for line in text.splitlines() if line.startswith(f"| {payload['task_id']} |")][0]
            # Split only unescaped pipes
            cells = re.split(r"(?<!\\)\|", row_line.strip())[1:-1]
            self.assertEqual(len(cells), 18, msg=f"Got {len(cells)} cells: {cells}")

    def test_apply_appends_inside_existing_adhoc_section(self):
        with tempfile.TemporaryDirectory() as tmp:
            tasks_file = Path(tmp) / "TASKS.md"
            header = (
                "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | "
                "Support | Branch | Audit Status | Test evidence | Updated | Chi tiết & Đầu ra (VI) | "
                "Tên Task | Sprint | Manual Test (VI) |"
            )
            sep = "|" + "|".join("---" for _ in range(18)) + "|"
            content = (
                "## E01 — Auth\n\n"
                "| TASK-E01-001 |\n\n"
                "## Ad-hoc Backlog / Hotfix / Bugs\n\n"
                f"{header}\n{sep}\n"
                "| TASK-BUG-20261219-0001 | Backend | Old bug | None | None | B | 📥 BACKLOG | — | — | — | — | — | — | 2026-12-19 | Cũ | Old bug | Ad-hoc | — |\n\n"
                "## Appendix\n\nKeep me here.\n"
            )
            tasks_file.write_text(content, encoding="utf-8")

            proc = _run_py(
                CREATE_TASK_SCRIPT,
                "--type",
                "hotfix",
                "--tasks-file",
                str(tasks_file),
                "--title",
                "Urgent fix",
                "--date",
                "20261220",
                "--apply",
                "--json",
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["section_action"], "appended_to_existing_section")

            updated = tasks_file.read_text(encoding="utf-8")
            self.assertLess(
                updated.index("TASK-BUG-20261219-0001"),
                updated.index(payload["task_id"]),
            )
            self.assertLess(
                updated.index(payload["task_id"]),
                updated.index("## Appendix"),
            )

    def test_collision_avoidance_and_error_cases(self):
        mod = _load_module("create_task_new_id_test_mod", CREATE_TASK_SCRIPT)
        with mock.patch.object(mod.secrets, "token_hex", side_effect=["1234", "5678"]):
            generated = mod.generate_unique_id("bug", "20261220", {"TASK-BUG-20261220-1234"})
        self.assertEqual(generated, "TASK-BUG-20261220-5678")

        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "MISSING.md"
            proc_missing = _run_py(CREATE_TASK_SCRIPT, "--type", "bug", "--tasks-file", str(missing))
            self.assertEqual(proc_missing.returncode, 2)

            existing = Path(tmp) / "TASKS.md"
            existing.write_text("# TASKS\n", encoding="utf-8")
            proc_bad_date = _run_py(CREATE_TASK_SCRIPT, "--type", "bug", "--tasks-file", str(existing), "--date", "bad")
            self.assertEqual(proc_bad_date.returncode, 2)


if __name__ == "__main__":
    unittest.main()
