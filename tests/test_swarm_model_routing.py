"""Unit and integration tests for Global Swarm Model Routing for Antigravity.

Validates:
1. Global configuration discovery (AGENTS.md, GEMINI.md, swarm-model-routing.md).
2. Canonical rule parity between config/rules/ and antigravity-global-final/config/rules/.
3. Role-based routing table and model family resolution (Neon Medium, Hydrogen Medium/High, Claude Sonnet).
4. Live-shape model picker resolution (without removed Argon or Flash models).
5. Simulated Sonnet unavailability falling back to Gemini 4 Neon Medium, then main model fallback.
6. Verification status: FULL_VERIFICATION vs DEGRADED_VERIFICATION / FALLBACK_USED=Neon-Medium.
7. Safety and human approval gate preservation.
8. Multi-project discovery without project-local copies.
"""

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

CANONICAL_RULE = REPO_ROOT / "config" / "rules" / "swarm-model-routing.md"
BUNDLE_RULE = REPO_ROOT / "antigravity-global-final" / "config" / "rules" / "swarm-model-routing.md"
BUNDLE_GEMINI = REPO_ROOT / "antigravity-global-final" / "GEMINI.md"


class SwarmModelResolver:
    """Implements the canonical swarm model resolution and routing logic."""

    PREFERRED_MODELS = {
        "coordinator": "current-main-model",
        "lead-reviewer": "gemini-4-neon-medium",
        "brainstorm": "gemini-4-neon-medium",
        "architecture": "gemini-4-neon-medium",
        "planning": "gemini-4-neon-medium",
        "heavy-logic": "gemini-4-neon-medium",
        "coding": "gemini-4-hydrogen-medium",
        "implementation": "gemini-4-hydrogen-medium",
        "advanced-coding": "gemini-4-hydrogen-high",
        "audit": "claude-sonnet",
        "verification": "claude-sonnet",
        "security": "claude-sonnet",
        "fallback": "current-main-model",
    }

    AUDIT_ROLES = {"audit", "verification", "security"}

    MODEL_FAMILY_PATTERNS = {
        "gemini-4-neon-medium": re.compile(r"^gemini-4(\.0)?-neon-medium", re.IGNORECASE),
        "gemini-4-hydrogen-medium": re.compile(r"^gemini-4(\.0)?-hydrogen-medium", re.IGNORECASE),
        "gemini-4-hydrogen-high": re.compile(r"^gemini-4(\.0)?-hydrogen-high", re.IGNORECASE),
        "claude-sonnet": re.compile(r"^claude-sonnet", re.IGNORECASE),
    }

    def __init__(self, available_models_data, main_model="gemini-4-hydrogen-high"):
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
        effort_rank = {"xhigh": 4, "high": 3, "medium": 2, "low": 1}

        def sort_key(name: str) -> tuple[int, str]:
            for suffix, rank in effort_rank.items():
                if name.lower().endswith(f"-{suffix}"):
                    return (rank, name)
            return (0, name)

        for candidate in sorted(candidates, key=sort_key, reverse=True):
            quota_info = self.quotas.get(candidate, {})
            rem = quota_info.get("quota_remaining", "100%")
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
            v_level = "FULL_VERIFICATION" if role_key in self.AUDIT_ROLES else None
            return {
                "role": role,
                "preferred_family": preferred_family,
                "assigned_model": resolved,
                "is_fallback": False,
                "verification_level": v_level,
                "note": f"Resolved from family {preferred_family}",
            }

        # Audit / heavy-logic fallback: Sonnet exhausted -> Gemini 4 Neon Medium
        if role_key in self.AUDIT_ROLES:
            neon_fallback = self.resolve_model_for_family("gemini-4-neon-medium")
            if neon_fallback:
                return {
                    "role": role,
                    "preferred_family": preferred_family,
                    "assigned_model": neon_fallback,
                    "is_fallback": True,
                    "fallback_tag": "FALLBACK_USED=Neon-Medium",
                    "fallback_reason": "Preferred Claude Sonnet unavailable or quota exhausted; using Gemini 4 Neon Medium",
                    "verification_level": "DEGRADED_VERIFICATION",
                    "note": "Independent read-only audit fallback to Gemini 4 Neon Medium",
                }

        v_level = "DEGRADED_VERIFICATION" if role_key in self.AUDIT_ROLES else None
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
        cls.runtime_picker = {
            "models": [
                "claude-opus-5-5-high",
                "claude-opus-5-5-medium",
                "claude-sonnet-5-5-high",
                "claude-sonnet-5-5-medium",
                "gemini-4-carbon-medium",
                "gemini-4-hydrogen-high",
                "gemini-4-hydrogen-medium",
                "gemini-4-hydrogen-low",
                "gemini-4-neon-high",
                "gemini-4-neon-medium",
                "gemini-4-neon-low",
            ],
            "display_names": {
                "claude-sonnet-5-5-high": "Claude Sonnet 5.5 (High)",
                "gemini-4-hydrogen-high": "Gemini 4 Hydrogen (High)",
                "gemini-4-hydrogen-medium": "Gemini 4 Hydrogen (Medium)",
                "gemini-4-neon-medium": "Gemini 4 Neon (Medium)",
            },
            "quotas": {
                "claude-sonnet-5-5-high": {"quota_remaining": "100%"},
                "claude-sonnet-5-5-medium": {"quota_remaining": "100%"},
                "gemini-4-hydrogen-high": {"quota_remaining": "18%"},
                "gemini-4-hydrogen-medium": {"quota_remaining": "18%"},
                "gemini-4-neon-medium": {"quota_remaining": "18%"},
            },
        }
        cls.resolver = SwarmModelResolver(cls.runtime_picker, main_model="gemini-4-hydrogen-high")

    def test_01_global_configuration_files_exist(self):
        """Verify fixture and canonical global routing files exist and stay synced."""
        self.assertTrue(ROUTING_RULE_FILE.is_file())
        self.assertTrue(AGENTS_MD_FILE.is_file())
        self.assertTrue(GEMINI_MD_FILE.is_file())
        self.assertTrue(CANONICAL_RULE.is_file())
        self.assertTrue(BUNDLE_RULE.is_file())
        self.assertEqual(
            CANONICAL_RULE.read_text(encoding="utf-8"),
            BUNDLE_RULE.read_text(encoding="utf-8"),
            "config/rules/swarm-model-routing.md and antigravity-global-final/config/rules/swarm-model-routing.md must match",
        )

    def test_02_canonical_rule_yaml_frontmatter_and_no_removed_models(self):
        """Verify canonical swarm-model-routing.md has valid frontmatter and drops Argon/Flash."""
        content = CANONICAL_RULE.read_text(encoding="utf-8")
        self.assertTrue(content.startswith("---"))
        parts = content.split("---", 2)
        self.assertGreaterEqual(len(parts), 3)
        self.assertIn("trigger: always_on", parts[1])
        self.assertIn("Gemini 4 Neon **Medium**", content)
        self.assertIn("Gemini 4 Hydrogen **Medium**", content)
        self.assertIn("Gemini 4 Hydrogen **High**", content)
        self.assertNotIn("Gemini 4 Argon **High**", content)
        self.assertNotIn("Gemini 3.8 Flash **High**", content)

        gemini_content = BUNDLE_GEMINI.read_text(encoding="utf-8")
        self.assertNotIn("Argon", gemini_content)
        self.assertIn("Neon Medium", gemini_content)

    def test_03_agents_md_integration_section(self):
        """Verify AGENTS.md references the canonical rule without duplicating whole text."""
        content = AGENTS_MD_FILE.read_text(encoding="utf-8")
        self.assertIn("~/.gemini/config/rules/swarm-model-routing.md", content)
        self.assertIn("Swarm Model Routing Policy", content)
        self.assertIn("Claude Sonnet", content)
        self.assertIn("Gemini 4 Neon Medium", content)
        self.assertIn("Gemini 4 Hydrogen", content)
        self.assertLess(len(content.splitlines()), 30)

    def test_04_gemini_md_preservation_and_standalone_summary(self):
        """Verify GEMINI.md fixture preserves personal context and routing summary."""
        content = GEMINI_MD_FILE.read_text(encoding="utf-8")
        self.assertIn("<!-- BEGIN PORTABLE-AGENT-SKILLS PERSONAL-CONTEXT (MANAGED) -->", content)
        self.assertIn("<!-- END PORTABLE-AGENT-SKILLS PERSONAL-CONTEXT (MANAGED) -->", content)
        self.assertIn("## Global Swarm Model Routing Policy", content)
        self.assertIn("Gemini 4 Neon Medium", content)
        self.assertIn("DEGRADED_VERIFICATION", content)

    def test_05_coordinator_routing(self):
        """Verify Coordinator is always pinned to current main conversation model."""
        res = self.resolver.route_worker("coordinator")
        self.assertEqual(res["assigned_model"], "gemini-4-hydrogen-high")
        self.assertFalse(res["is_fallback"])

    def test_06_brainstorm_planning_and_heavy_logic_routing_to_neon_medium(self):
        """Verify Brainstorm, Planning, Lead Reviewer, and Heavy Logic route to Gemini 4 Neon Medium."""
        for role in ("lead-reviewer", "brainstorm", "architecture", "planning", "heavy-logic"):
            res = self.resolver.route_worker(role)
            self.assertEqual(res["preferred_family"], "gemini-4-neon-medium")
            self.assertEqual(res["assigned_model"], "gemini-4-neon-medium")
            self.assertFalse(res["is_fallback"])

    def test_07_coding_routing_medium_and_high(self):
        """Verify normal coding routes to Hydrogen Medium and advanced coding routes to Hydrogen High."""
        res_default = self.resolver.route_worker("coding")
        self.assertEqual(res_default["assigned_model"], "gemini-4-hydrogen-medium")
        self.assertFalse(res_default["is_fallback"])

        res_adv = self.resolver.route_worker("advanced-coding")
        self.assertEqual(res_adv["assigned_model"], "gemini-4-hydrogen-high")
        self.assertFalse(res_adv["is_fallback"])

    def test_08_independent_audit_routing_full_verification(self):
        """Verify Audit selects Claude Sonnet when available, with FULL_VERIFICATION."""
        res = self.resolver.route_worker("audit")
        self.assertEqual(res["preferred_family"], "claude-sonnet")
        self.assertEqual(res["assigned_model"], "claude-sonnet-5-5-high")
        self.assertFalse(res["is_fallback"])
        self.assertEqual(res["verification_level"], "FULL_VERIFICATION")

    def test_09_audit_fallback_to_neon_medium_when_sonnet_exhausted(self):
        """Verify Claude Sonnet exhaustion falls back to Gemini 4 Neon Medium before main model."""
        mock_picker = {
            "models": ["claude-sonnet-5-5-high", "gemini-4-neon-medium", "gemini-4-hydrogen-high"],
            "quotas": {
                "claude-sonnet-5-5-high": {"quota_remaining": "0%"},
                "gemini-4-neon-medium": {"quota_remaining": "18%"},
                "gemini-4-hydrogen-high": {"quota_remaining": "18%"},
            },
        }
        resolver = SwarmModelResolver(mock_picker, main_model="gemini-4-hydrogen-high")
        res = resolver.route_worker("audit")
        self.assertTrue(res["is_fallback"])
        self.assertEqual(res["assigned_model"], "gemini-4-neon-medium")
        self.assertEqual(res["fallback_tag"], "FALLBACK_USED=Neon-Medium")
        self.assertEqual(res["verification_level"], "DEGRADED_VERIFICATION")

    def test_10_audit_fallback_to_main_when_both_sonnet_and_neon_unavailable(self):
        """Verify main model fallback when both Sonnet and Neon Medium are exhausted."""
        mock_picker = {
            "models": ["claude-sonnet-5-5-high", "gemini-4-neon-medium", "gemini-4-hydrogen-high"],
            "quotas": {
                "claude-sonnet-5-5-high": {"quota_remaining": "0%"},
                "gemini-4-neon-medium": {"quota_remaining": "0%"},
                "gemini-4-hydrogen-high": {"quota_remaining": "18%"},
            },
        }
        resolver = SwarmModelResolver(mock_picker, main_model="gemini-4-hydrogen-high")
        res = resolver.route_worker("audit")
        self.assertTrue(res["is_fallback"])
        self.assertEqual(res["assigned_model"], "gemini-4-hydrogen-high")
        self.assertEqual(res["verification_level"], "DEGRADED_VERIFICATION")

    def test_11_new_project_inheritance_without_local_rules(self):
        """Verify a fresh project workspace does not need local rules to inherit global policy."""
        temp_dir = tempfile.mkdtemp()
        try:
            fake_project = Path(temp_dir) / "sample-project"
            fake_project.mkdir()
            (fake_project / "README.md").write_text("# Sample Project\n", encoding="utf-8")

            local_rules = fake_project / ".gemini" / "config" / "rules" / "swarm-model-routing.md"
            self.assertFalse(local_rules.exists())

            rule_text = CANONICAL_RULE.read_text(encoding="utf-8")
            self.assertIn("trigger: always_on", rule_text)
            self.assertIn("Canonical Antigravity Swarm Model Routing", rule_text)
        finally:
            shutil.rmtree(temp_dir)

    def test_12_safety_approval_gates_and_docs_first_contract(self):
        """Verify safety, approval gates, and docs-first coexistence invariants in the canonical policy."""
        rule_text = CANONICAL_RULE.read_text(encoding="utf-8")
        self.assertIn("Spec approval and plan approval are separate gates", rule_text)
        self.assertIn("auditors never modify source", rule_text)
        self.assertIn("Coding workers never self-approve", rule_text)
        self.assertIn("safe-git-policy.md", rule_text)
        self.assertIn("model fallback never relaxes them", rule_text)
        self.assertIn("docs-first coexistence invariants", rule_text)
        self.assertIn(".agent/team.yaml", rule_text)
        self.assertIn("jira-sync", rule_text)
        self.assertIn("pick-task", rule_text)
        self.assertIn("audit-task", rule_text)
        self.assertIn("safe-git-pr", rule_text)


if __name__ == "__main__":
    unittest.main()
