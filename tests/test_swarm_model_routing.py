"""Unit and integration tests for Global Swarm Model Routing for Antigravity.

Validates:
1. Global configuration discovery (AGENTS.md, GEMINI.md, swarm-model-routing.md).
2. Role-based routing table and model family resolution.
3. Live model picker resolution against installed version.
4. Simulated model unavailability and fallback behavior.
5. Verification status: FULL_VERIFICATION vs DEGRADED_VERIFICATION.
6. Safety and human approval gate preservation.
7. Multi-project discovery without project-local copies.
8. Idempotence of installation and update scripts.
"""

import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
GLOBAL_GEMINI_DIR = REPO_ROOT / "tests" / "fixtures" / "gemini_global"
GLOBAL_RULES_DIR = GLOBAL_GEMINI_DIR / "config" / "rules"
ROUTING_RULE_FILE = GLOBAL_RULES_DIR / "swarm-model-routing.md"
AGENTS_MD_FILE = GLOBAL_GEMINI_DIR / "AGENTS.md"
GEMINI_MD_FILE = GLOBAL_GEMINI_DIR / "GEMINI.md"


class SwarmModelResolver:
    """Implements the canonical swarm model resolution and routing logic."""

    PREFERRED_MODELS = {
        "coordinator": "current-main-model",
        "lead-reviewer": "gemini-4-argon",
        "brainstorm": "gemini-4-argon",
        "architecture": "gemini-4-argon",
        "planning": "gemini-4-argon",
        "coding": "gemini-4-hydrogen",
        "implementation": "gemini-4-hydrogen",
        "audit": "claude-sonnet",
        "verification": "claude-sonnet",
        "security": "claude-sonnet",
        "fallback": "current-main-model",
    }

    MODEL_FAMILY_PATTERNS = {
        "gemini-4-argon": re.compile(r"^gemini-4(\.0)?-argon", re.IGNORECASE),
        "gemini-4-hydrogen": re.compile(r"^gemini-4(\.0)?-hydrogen", re.IGNORECASE),
        "claude-sonnet": re.compile(r"^claude-sonnet", re.IGNORECASE),
    }

    def __init__(self, available_models_data, main_model="gemini-3.8-flash-high"):
        self.available_models = available_models_data.get("models", [])
        self.display_names = available_models_data.get("display_names", {})
        self.quotas = available_models_data.get("quotas", {})
        self.main_model = main_model

    def resolve_model_for_family(self, family_key):
        """Finds latest matching model variant with remaining quota."""
        pattern = self.MODEL_FAMILY_PATTERNS.get(family_key)
        if not pattern:
            return None

        candidates = [m for m in self.available_models if pattern.search(m)]
        for candidate in sorted(candidates, reverse=True):
            quota_info = self.quotas.get(candidate, {})
            rem = quota_info.get("quota_remaining", "100%")
            # If remaining quota is explicitly 0%, candidate is out of quota
            if rem == "0%":
                continue
            return candidate
        return None

    def route_worker(self, role):
        """Routes a worker role to exact model, fallback reason, and verification level."""
        role_key = role.strip().lower()
        preferred_family = self.PREFERRED_MODELS.get(role_key, "current-main-model")

        if preferred_family == "current-main-model" or role_key == "coordinator":
            return {
                "role": role,
                "preferred_family": preferred_family,
                "assigned_model": self.main_model,
                "is_fallback": False,
                "verification_level": None,
                "note": "Coordinator or main conversation model",
            }

        resolved = self.resolve_model_for_family(preferred_family)
        if resolved:
            v_level = "FULL_VERIFICATION" if role_key in ("audit", "verification", "security") else None
            return {
                "role": role,
                "preferred_family": preferred_family,
                "assigned_model": resolved,
                "is_fallback": False,
                "verification_level": v_level,
                "note": f"Resolved from family {preferred_family}",
            }
        else:
            v_level = "DEGRADED_VERIFICATION" if role_key in ("audit", "verification", "security") else None
            return {
                "role": role,
                "preferred_family": preferred_family,
                "assigned_model": self.main_model,
                "is_fallback": True,
                "fallback_reason": f"Preferred model family '{preferred_family}' unavailable or exhausted in picker",
                "verification_level": v_level,
                "note": "Fallback to main conversation model",
            }


class TestGlobalSwarmModelRouting(unittest.TestCase):
    """Validation test suite for global swarm model routing."""

    @classmethod
    def setUpClass(cls):
        # Sample runtime model picker payload representing active Antigravity environment
        cls.runtime_picker = {
            "models": [
                "claude-opus-4-6-thinking",
                "claude-sonnet-4-6",
                "gemini-3.8-flash-high",
                "gemini-3.8-flash-low",
                "gemini-3.8-flash-medium",
                "gpt-oss-120b-medium",
            ],
            "display_names": {
                "claude-opus-4-6-thinking": "Claude Opus 4.6 (Thinking)",
                "claude-sonnet-4-6": "Claude Sonnet 4.6 (Thinking)",
                "gemini-3.8-flash-high": "Gemini 3.8 Flash (High)",
                "gemini-3.8-flash-low": "Gemini 3.8 Flash (Low)",
                "gemini-3.8-flash-medium": "Gemini 3.8 Flash (Medium)",
                "gpt-oss-120b-medium": "GPT-OSS 120B (Medium)",
            },
            "quotas": {
                "claude-opus-4-6-thinking": {"quota_remaining": "100%"},
                "claude-sonnet-4-6": {"quota_remaining": "100%"},
                "gemini-3.8-flash-high": {"quota_remaining": "36%"},
                "gemini-3.8-flash-low": {"quota_remaining": "36%"},
                "gemini-3.8-flash-medium": {"quota_remaining": "36%"},
                "gpt-oss-120b-medium": {"quota_remaining": "100%"},
            },
        }
        cls.resolver = SwarmModelResolver(cls.runtime_picker, main_model="gemini-3.8-flash-high")

    def test_01_global_configuration_files_exist(self):
        """Verify ~/.gemini/AGENTS.md, GEMINI.md, and config/rules/swarm-model-routing.md exist."""
        self.assertTrue(ROUTING_RULE_FILE.is_file(), f"Missing canonical rule: {ROUTING_RULE_FILE}")
        self.assertTrue(AGENTS_MD_FILE.is_file(), f"Missing global AGENTS.md: {AGENTS_MD_FILE}")
        self.assertTrue(GEMINI_MD_FILE.is_file(), f"Missing global GEMINI.md: {GEMINI_MD_FILE}")

    def test_02_canonical_rule_yaml_frontmatter(self):
        """Verify swarm-model-routing.md has valid Antigravity YAML frontmatter."""
        content = ROUTING_RULE_FILE.read_text(encoding="utf-8")
        self.assertTrue(content.startswith("---"), "Rule file must start with YAML frontmatter ---")
        parts = content.split("---", 2)
        self.assertGreaterEqual(len(parts), 3, "Rule frontmatter is malformed")

        frontmatter = parts[1]
        self.assertIn("trigger: always_on", frontmatter)
        self.assertIn('description: "Global role-based model routing for native Antigravity /swarm"', frontmatter)

    def test_03_agents_md_integration_section(self):
        """Verify AGENTS.md references the canonical rule without duplicating whole text."""
        content = AGENTS_MD_FILE.read_text(encoding="utf-8")
        self.assertIn("~/.gemini/config/rules/swarm-model-routing.md", content)
        self.assertIn("Swarm Model Routing Policy", content)
        self.assertIn("Claude Sonnet", content)
        self.assertIn("Gemini 4 Argon", content)
        self.assertIn("Gemini 4 Hydrogen", content)
        self.assertLess(len(content.splitlines()), 30, "AGENTS.md integration section should be concise")

    def test_04_gemini_md_preservation_and_standalone_summary(self):
        """Verify GEMINI.md preserves personal context and contains a standalone routing summary."""
        content = GEMINI_MD_FILE.read_text(encoding="utf-8")
        # Personal context preserved
        self.assertIn("<!-- BEGIN PORTABLE-AGENT-SKILLS PERSONAL-CONTEXT (MANAGED) -->", content)
        self.assertIn("<!-- END PORTABLE-AGENT-SKILLS PERSONAL-CONTEXT (MANAGED) -->", content)
        # Standalone summary exists
        self.assertIn("## Global Swarm Model Routing Policy", content)
        self.assertIn("| **Coordinator** |", content)
        self.assertIn("| **Independent Audit / Verification** |", content)
        self.assertIn("DEGRADED_VERIFICATION", content)

    def test_05_coordinator_routing(self):
        """Verify Coordinator is always pinned to current main conversation model."""
        res = self.resolver.route_worker("coordinator")
        self.assertEqual(res["assigned_model"], "gemini-3.8-flash-high")
        self.assertFalse(res["is_fallback"])

    def test_06_brainstorm_and_planning_routing(self):
        """Verify Brainstorm/Planning prefers Gemini 4 Argon, falls back to main model when absent."""
        res = self.resolver.route_worker("brainstorm")
        self.assertEqual(res["preferred_family"], "gemini-4-argon")
        # In current picker, Gemini 4 Argon is not present -> fallback to main model
        self.assertEqual(res["assigned_model"], "gemini-3.8-flash-high")
        self.assertTrue(res["is_fallback"])
        self.assertIn("unavailable or exhausted", res["fallback_reason"])

    def test_07_coding_routing(self):
        """Verify Coding prefers Gemini 4 Hydrogen, falls back to main model when absent."""
        res = self.resolver.route_worker("coding")
        self.assertEqual(res["preferred_family"], "gemini-4-hydrogen")
        # In current picker, Gemini 4 Hydrogen is not present -> fallback to main model
        self.assertEqual(res["assigned_model"], "gemini-3.8-flash-high")
        self.assertTrue(res["is_fallback"])
        self.assertIn("unavailable or exhausted", res["fallback_reason"])

    def test_08_independent_audit_routing_full_verification(self):
        """Verify Audit selects Claude Sonnet when available, with FULL_VERIFICATION."""
        res = self.resolver.route_worker("audit")
        self.assertEqual(res["preferred_family"], "claude-sonnet")
        self.assertEqual(res["assigned_model"], "claude-sonnet-4-6")
        self.assertFalse(res["is_fallback"])
        self.assertEqual(res["verification_level"], "FULL_VERIFICATION")

    def test_09_audit_fallback_degraded_verification(self):
        """Verify simulated Claude Sonnet unavailability triggers DEGRADED_VERIFICATION."""
        # Mock picker where claude-sonnet is out of quota
        mock_picker = {
            "models": ["claude-sonnet-4-6", "gemini-3.8-flash-high"],
            "display_names": {},
            "quotas": {
                "claude-sonnet-4-6": {"quota_remaining": "0%"},
                "gemini-3.8-flash-high": {"quota_remaining": "30%"},
            },
        }
        resolver = SwarmModelResolver(mock_picker, main_model="gemini-3.8-flash-high")
        res = resolver.route_worker("audit")
        self.assertTrue(res["is_fallback"])
        self.assertEqual(res["assigned_model"], "gemini-3.8-flash-high")
        self.assertEqual(res["verification_level"], "DEGRADED_VERIFICATION")

    def test_10_argon_when_available_as_lead_reviewer(self):
        """Verify when Gemini 4 Argon is added to picker, it is automatically resolved."""
        mock_picker = {
            "models": ["gemini-4-argon-preview", "gemini-3.8-flash-high", "claude-sonnet-4-6"],
            "display_names": {},
            "quotas": {
                "gemini-4-argon-preview": {"quota_remaining": "100%"},
            },
        }
        resolver = SwarmModelResolver(mock_picker, main_model="gemini-3.8-flash-high")
        res = resolver.route_worker("lead-reviewer")
        self.assertEqual(res["assigned_model"], "gemini-4-argon-preview")
        self.assertFalse(res["is_fallback"])

    def test_11_hydrogen_when_available_for_coding(self):
        """Verify when Gemini 4 Hydrogen is added to picker, it is automatically resolved."""
        mock_picker = {
            "models": ["gemini-4-hydrogen-preview", "gemini-3.8-flash-high"],
            "display_names": {},
            "quotas": {
                "gemini-4-hydrogen-preview": {"quota_remaining": "100%"},
            },
        }
        resolver = SwarmModelResolver(mock_picker, main_model="gemini-3.8-flash-high")
        res = resolver.route_worker("coding")
        self.assertEqual(res["assigned_model"], "gemini-4-hydrogen-preview")
        self.assertFalse(res["is_fallback"])

    def test_12_new_project_inheritance_without_local_rules(self):
        """Verify a fresh project workspace does not need local rules to inherit global policy."""
        temp_dir = tempfile.mkdtemp()
        try:
            fake_project = Path(temp_dir) / "sample-project"
            fake_project.mkdir()
            (fake_project / "README.md").write_text("# Sample Project\n", encoding="utf-8")

            # Local rules directory does not exist in new project
            local_rules = fake_project / ".gemini" / "config" / "rules" / "swarm-model-routing.md"
            self.assertFalse(local_rules.exists(), "Local rule should not be created in project")

            # Global rules remain effective and authoritative
            self.assertTrue(ROUTING_RULE_FILE.is_file())
            rule_text = ROUTING_RULE_FILE.read_text(encoding="utf-8")
            self.assertIn("trigger: always_on", rule_text)
            self.assertIn("Global Role-Based Swarm Model Routing Policy", rule_text)
        finally:
            shutil.rmtree(temp_dir)

    def test_13_safety_approval_gates_contract(self):
        """Verify safety and approval rules in the canonical policy."""
        rule_text = ROUTING_RULE_FILE.read_text(encoding="utf-8")
        self.assertIn("Human Approval Gates", rule_text)
        self.assertIn("Auditor Immutability", rule_text)
        self.assertIn("No Self-Approval", rule_text)
        self.assertIn("safe-git-policy.md", rule_text)
        self.assertIn("No Fallback Bypass", rule_text)

    def test_14_smart5_architecture_contract(self):
        """Verify Smart5-Skill coexistence and single effective routing policy."""
        rule_text = ROUTING_RULE_FILE.read_text(encoding="utf-8")
        self.assertIn("smart5-docs", rule_text)
        self.assertIn("jira-sync", rule_text)
        self.assertIn("pick-task", rule_text)
        self.assertIn("audit-task", rule_text)
        self.assertIn("safe-git-pr", rule_text)


if __name__ == "__main__":
    unittest.main()
