"""Tests for SKILL.md frontmatter, manifest integrity, secret absence, and skill isolation."""

import json
from pathlib import Path
import re
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = REPO_ROOT.parent


SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")


class TestSkillsFrontmatterAndSafety(unittest.TestCase):
    def setUp(self):
        self.skills_dir = REPO_ROOT / "core-skills"
        self.manifest_file = REPO_ROOT / "MANIFEST.json"

    def test_manifest_structure(self):
        """Test that MANIFEST.json exists and indexes all core skills with valid SemVer."""
        self.assertTrue(self.manifest_file.is_file())
        with open(self.manifest_file, "r", encoding="utf-8") as f:
            manifest = json.load(f)

        self.assertEqual(manifest["name"], "Smart5-Skill")
        self.assertRegex(manifest.get("version", ""), SEMVER_RE, "MANIFEST.json top-level version must be valid SemVer")
        skill_names = [s["name"] for s in manifest["skills"]]
        expected_skills = [
            "pick-task",
            "audit-task",
            "audit-epic",
            "safe-git-pr",
            "jira-sync",
            "find-skill",
            "code-audit",
            "code-review",
            "project-init",
            "project-orchestrator",
            "project-skill-creator",
            "auto-task",
            "ba-forge",
            "create-task",
            "review-pr",
        ]
        for exp in expected_skills:
            self.assertIn(exp, skill_names)
        for entry in manifest["skills"]:
            self.assertRegex(
                entry.get("version", ""),
                SEMVER_RE,
                f"MANIFEST.json skill '{entry['name']}' must have valid SemVer version",
            )

    def test_skills_frontmatter_integrity(self):
        """Test that every core skill has valid SKILL.md with proper name, description, and matching SemVer."""
        with open(self.manifest_file, "r", encoding="utf-8") as f:
            manifest = json.load(f)
        manifest_versions = {s["name"]: s.get("version", "") for s in manifest["skills"]}

        for skill_dir in self.skills_dir.iterdir():
            if not skill_dir.is_dir():
                continue
            skill_md = skill_dir / "SKILL.md"
            self.assertTrue(skill_md.is_file(), f"Missing SKILL.md in {skill_dir.name}")
            content = skill_md.read_text(encoding="utf-8")

            # Frontmatter check
            self.assertTrue(content.startswith("---"), f"SKILL.md in {skill_dir.name} must start with frontmatter ---")
            parts = content.split("---", 2)
            self.assertGreaterEqual(len(parts), 3, f"SKILL.md in {skill_dir.name} has malformed frontmatter")

            frontmatter = parts[1]
            # Name check
            name_match = re.search(r"^name:\s*([a-zA-Z0-9_-]+)", frontmatter, re.MULTILINE)
            self.assertIsNotNone(name_match, f"Missing 'name:' in frontmatter of {skill_dir.name}")
            self.assertEqual(name_match.group(1), skill_dir.name)

            # Version check matching MANIFEST.json
            version_match = re.search(r'^version:\s*["\']?([^"\'\s]+)["\']?', frontmatter, re.MULTILINE)
            self.assertIsNotNone(version_match, f"Missing 'version:' in frontmatter of {skill_dir.name}")
            skill_version = version_match.group(1)
            self.assertRegex(skill_version, SEMVER_RE, f"Invalid SemVer '{skill_version}' in {skill_dir.name}")
            self.assertIn(skill_dir.name, manifest_versions, f"Skill {skill_dir.name} missing from MANIFEST.json")
            self.assertEqual(
                skill_version,
                manifest_versions[skill_dir.name],
                f"Version mismatch for {skill_dir.name}: SKILL.md={skill_version}, MANIFEST.json={manifest_versions[skill_dir.name]}",
            )

            # Description check
            self.assertIn("description:", frontmatter)

    def test_no_jira_access_from_non_jira_skills(self):
        """Ensure pick-task, audit-task, safe-git-pr, etc. do NOT call or depend on Jira."""
        non_jira_skills = [
            "pick-task",
            "audit-task",
            "audit-epic",
            "safe-git-pr",
            "code-audit",
            "code-review",
            "find-skill",
            "project-init",
            "project-orchestrator",
            "project-skill-creator",
            "auto-task",
            "ba-forge",
            "create-task",
            "review-pr",
        ]
        for skill_name in non_jira_skills:
            s_dir = self.skills_dir / skill_name
            for p in s_dir.rglob("*"):
                if p.is_file() and p.suffix in (".py", ".sh", ".ps1", ".md"):
                    content = p.read_text(encoding="utf-8", errors="ignore").lower()
                    # Cannot invoke Jira API or twg jira commands
                    self.assertNotIn("twg jira", content, f"Skill {skill_name} ({p.name}) references 'twg jira'")
                    self.assertNotIn("jira_create_issue", content, f"Skill {skill_name} ({p.name}) references 'jira_create_issue'")
                    self.assertNotIn("jira_transition_issue", content, f"Skill {skill_name} ({p.name}) references 'jira_transition_issue'")

    def test_no_separate_jira_reconcile_skill(self):
        """Verify that jira-reconcile does not exist as an independent skill."""
        self.assertFalse((self.skills_dir / "jira-reconcile").exists())
        self.assertFalse((REPO_ROOT / "skills" / "jira-reconcile").exists())

    def test_secret_pattern_absence(self):
        """Ensure no API keys, bearer tokens, or secrets are committed."""
        secret_patterns = [
            re.compile(r"ghp_[A-Za-z0-9_]{36}"),
            re.compile(r"sk-[A-Za-z0-9]{32,}"),
            re.compile(r"eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}"),  # JWT pattern
            re.compile(r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----"),
            re.compile(r"api[_-]?token\s*[:=]\s*['\"][A-Za-z0-9_]{16,}['\"]", re.IGNORECASE),
        ]
        for p in REPO_ROOT.rglob("*"):
            if ".git" in p.parts:
                continue
            if p.is_file() and p.suffix in (".py", ".sh", ".ps1", ".json", ".yaml", ".yml", ".md"):
                content = p.read_text(encoding="utf-8", errors="ignore")
                for pat in secret_patterns:
                    self.assertIsNone(pat.search(content), f"Potential secret pattern found in {p.relative_to(REPO_ROOT)}")

    def test_v4_2_preservation(self):
        """Ensure portable-agent-skills-v4.2 remains unchanged."""
        v4_2_dir = WORKSPACE_ROOT / "portable-agent-skills-v4.2"
        if v4_2_dir.is_dir():
            self.assertTrue((v4_2_dir / "VERSION").is_file())
            version_text = (v4_2_dir / "VERSION").read_text(encoding="utf-8").strip()
            self.assertEqual(version_text, "4.3.0")
            self.assertTrue((v4_2_dir / "skills").is_dir())

    def test_core_skills_and_skills_in_sync(self):
        """Ensure authoring source core-skills/ and mirrored skills/ stay byte-for-byte identical."""
        skills_mirror = REPO_ROOT / "skills"
        self.assertTrue(skills_mirror.is_dir(), "Missing mirrored skills/ directory")

        def collect_files(root: Path) -> dict[str, bytes]:
            return {
                p.relative_to(root).as_posix(): p.read_bytes()
                for p in root.rglob("*")
                if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
            }

        core_files = collect_files(self.skills_dir)
        mirror_files = collect_files(skills_mirror)
        self.assertEqual(set(core_files.keys()), set(mirror_files.keys()), "core-skills/ and skills/ file sets differ")
        for rel, content in core_files.items():
            self.assertEqual(content, mirror_files[rel], f"core-skills/{rel} differs from skills/{rel}")

    def test_no_drifted_smart5_rules_in_core_skills(self):
        """Ensure Smart5 skills reflect canonical smart5-docs rules (20 MB, p95 < 2s, Academic Trust)."""
        targets = [
            self.skills_dir / "audit-task/SKILL.md",
            self.skills_dir / "audit-task/references/audit-domains.md",
            self.skills_dir / "code-audit/SKILL.md",
            self.skills_dir / "pick-task/references/spec-template.md",
        ]
        for path in targets:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("10MB", text, f"Drifted 10MB limit found in {path.relative_to(REPO_ROOT)}")
            self.assertNotIn("500ms", text, f"Drifted 500ms latency target found in {path.relative_to(REPO_ROOT)}")
            self.assertNotIn("neutral palette", text.lower(), f"Drifted neutral palette found in {path.relative_to(REPO_ROOT)}")
            self.assertNotIn("neutral color palette", text.lower(), f"Drifted neutral color palette found in {path.relative_to(REPO_ROOT)}")
            self.assertNotIn("14-day evidence retention", text.lower(), f"Drifted 14-day evidence retention found in {path.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    unittest.main()
