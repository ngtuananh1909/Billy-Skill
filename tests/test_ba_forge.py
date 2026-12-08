"""Unit and integration tests for ba-forge validator and pick-task/auto-task compatibility."""

from __future__ import annotations

import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
BA_SCRIPTS = REPO_ROOT / "core-skills" / "ba-forge" / "scripts"
AUTO_SCRIPTS = REPO_ROOT / "core-skills" / "auto-task" / "scripts"
PICK_SCRIPTS = REPO_ROOT / "core-skills" / "pick-task" / "scripts"
AUDIT_SCRIPTS = REPO_ROOT / "core-skills" / "audit-task" / "scripts"
EPIC_SCRIPTS = REPO_ROOT / "core-skills" / "audit-epic" / "scripts"
PR_SCRIPTS = REPO_ROOT / "core-skills" / "safe-git-pr" / "scripts"

for p in (BA_SCRIPTS, AUTO_SCRIPTS, PICK_SCRIPTS, AUDIT_SCRIPTS, EPIC_SCRIPTS, PR_SCRIPTS):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from validate_ba_pack import validate_ba_pack  # noqa: E402
from scan_tasks import scan_workspace  # noqa: E402
from task_validator import parse_markdown_table  # noqa: E402
from workspace_state import load_project_config, probe_workspace_project  # noqa: E402
from audit_preflight import run_preflight  # noqa: E402
from resolve_epic_scope import resolve_epic_scope  # noqa: E402
from mark_task_done import mark_task_done  # noqa: E402


class TestBaForgePackAndCrossSkillCompat(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self._tmp.name)
        self.ba_dir = self.ws / "docs" / "ba"
        (self.ba_dir / "specs").mkdir(parents=True)
        (self.ba_dir / "agent-work" / "tasks").mkdir(parents=True)
        (self.ws / ".agent").mkdir(parents=True)

        self.team_file = self.ws / ".agent" / "team.yaml"
        self.team_file.write_text(
            'project_name: "Phoenix Portal"\n'
            'project_slug: "phoenix-portal"\n'
            'docs_root: "docs/ba"\n'
            "members:\n"
            '  - member_id: "billy"\n'
            '    display_name: "Billy"\n'
            '    role: "Backend"\n'
            '    ai_agents: ["antigravity"]\n'
            '  - member_id: "alice"\n'
            '    display_name: "Alice"\n'
            '    role: "Frontend"\n'
            '    ai_agents: ["cursor"]\n',
            encoding="utf-8",
        )
        (self.ws / ".agent" / "member.local.yaml").write_text(
            'project_name: "Phoenix Portal"\n'
            'project_slug: "phoenix-portal"\n'
            'member_id: "billy"\n'
            'display_name: "Billy"\n'
            'role: "Backend"\n'
            'ai_agent: "antigravity"\n',
            encoding="utf-8",
        )

        (self.ba_dir / "PRD.md").write_text("# PRD — Phoenix Portal\n\nProblem and goals.\n", encoding="utf-8")
        (self.ba_dir / "FRD.md").write_text(
            "# FRD — Phoenix Portal\n\n"
            "## FR-001 — User Sign In\n"
            "- AC-001: Valid credentials return JWT session.\n"
            "- AC-002: Invalid credentials return HTTP 401.\n",
            encoding="utf-8",
        )
        (self.ba_dir / "MODULES_AND_PAGES.md").write_text(
            "# Modules and Pages\n\n"
            "## PAGE-001 — Login Page\n"
            "- Device: DESKTOP\n"
            "- States: Loading, Empty, Error, Permission Denied\n",
            encoding="utf-8",
        )
        (self.ba_dir / "DESIGN.md").write_text(
            "# Design System: Phoenix Portal\n\n"
            "## 2. Color Palette & Roles\n"
            "- Canvas White (#F9FAFB)\n",
            encoding="utf-8",
        )
        (self.ba_dir / "specs" / "SPEC-E01.md").write_text("# SPEC-E01 — Authentication\n", encoding="utf-8")
        (self.ba_dir / "TRACEABILITY.md").write_text(
            "| Req ID | Type | Summary | Acceptance Criteria | Pages | Epic Spec | Tasks |\n"
            "|---|---|---|---|---|---|---|\n"
            "| FR-001 | FR | User sign in | AC-001, AC-002 | PAGE-001 | SPEC-E01 | TASK-E01-002, TASK-E01-003 |\n",
            encoding="utf-8",
        )
        (self.ba_dir / "agent-work" / "TASKS.md").write_text(
            "# TASKS.md — Phoenix Portal\n\n"
            "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit status | Test evidence | Updated | Details |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
            "| TASK-E01-001 | docs | Approve SPEC-E01 | — | SPEC-E01 | A | ✅ DONE | billy | billy | — | — | PASS | — | 2026-12-08 | [brief](tasks/TASK-E01-001.md) |\n"
            "| TASK-E01-002 | backend | Implement login API | TASK-E01-001 | SPEC-E01 | B | 📥 BACKLOG | billy | billy | — | — | — | — | 2026-12-08 | [brief](tasks/TASK-E01-002.md) |\n"
            "| TASK-E01-003 | frontend | Implement Login Page | TASK-E01-002 | SPEC-E01 | B | 📥 BACKLOG | billy | alice | — | — | — | — | 2026-12-08 | [brief](tasks/TASK-E01-003.md) |\n",
            encoding="utf-8",
        )

    def tearDown(self):
        self._tmp.cleanup()

    def test_valid_ba_pack_and_cross_skill_parsing(self):
        """Valid BA pack passes validate_ba_pack and parses cleanly in scan_tasks and task_validator."""
        res = validate_ba_pack(self.ba_dir, team_file=self.team_file, require_design=True)
        self.assertEqual(res.status, "PASS", f"Errors: {res.errors}")
        self.assertEqual(res.stats["tasks_count"], 3)
        self.assertEqual(res.stats["fr_count"], 1)

        # Verify pick-task task_validator parses generated TASKS.md
        parsed = parse_markdown_table((self.ba_dir / "agent-work" / "TASKS.md").read_text(encoding="utf-8"))
        self.assertEqual([t["task_id"] for t in parsed], ["TASK-E01-001", "TASK-E01-002", "TASK-E01-003"])

        # Verify auto-task scan_workspace resolves docs/ba via .agent/team.yaml + member.local.yaml
        scan = scan_workspace(self.ws)
        self.assertTrue(scan["ok"], scan)
        eligible_ids = [t["task_id"] for t in scan["eligible"]]
        self.assertEqual(eligible_ids, ["TASK-E01-002"])

    def test_detects_missing_gate_a_and_dependency_cycle(self):
        """Missing Gate A task and dependency cycles must fail validation."""
        (self.ba_dir / "agent-work" / "TASKS.md").write_text(
            "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit status | Test evidence | Updated | Details |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
            "| TASK-E01-002 | backend | Task A | TASK-E01-003 | SPEC-E01 | B | 📥 BACKLOG | billy | billy | — | — | — | — | 2026-12-08 | — |\n"
            "| TASK-E01-003 | frontend | Task B | TASK-E01-002 | SPEC-E01 | B | 📥 BACKLOG | billy | alice | — | — | — | — | 2026-12-08 | — |\n",
            encoding="utf-8",
        )
        res = validate_ba_pack(self.ba_dir, team_file=self.team_file)
        self.assertEqual(res.status, "FAIL")
        joined = "\n".join(res.errors)
        self.assertIn("missing a Gate A spec task", joined)
        self.assertIn("Dependency cycle detected", joined)

    def test_detects_unknown_assignee_and_untraced_fr(self):
        """Unknown assignee and untraced FR must fail validation."""
        (self.ba_dir / "agent-work" / "TASKS.md").write_text(
            "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit status | Test evidence | Updated | Details |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
            "| TASK-E01-001 | docs | Approve SPEC-E01 | — | SPEC-E01 | A | 📥 BACKLOG | billy | ghost_dev | — | — | — | — | 2026-12-08 | — |\n",
            encoding="utf-8",
        )
        (self.ba_dir / "TRACEABILITY.md").write_text(
            "| Req ID | Type | Summary | Acceptance Criteria | Pages | Epic Spec | Tasks |\n"
            "|---|---|---|---|---|---|---|\n",
            encoding="utf-8",
        )
        res = validate_ba_pack(self.ba_dir, team_file=self.team_file)
        self.assertEqual(res.status, "FAIL")
        joined = "\n".join(res.errors)
        self.assertIn("ghost_dev", joined)
        self.assertIn("FR-001", joined)


def _git(repo: Path, *args: str) -> str:
    res = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {res.stderr}")
    return res.stdout.strip()


def _init_git(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-b", "main")
    _git(path, "config", "user.name", "Tester")
    _git(path, "config", "user.email", "tester@test.local")


class TestGenericProjectWithoutSmart5Hardcode(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_missing_team_config_fails_closed_without_smart5_fallback(self):
        """When .agent/team.yaml and any ledger are missing, scripts must NOT fall back to Smart5."""
        cfg = load_project_config(self.ws)
        self.assertEqual(cfg.source, "missing")

        scan = scan_workspace(self.ws)
        self.assertFalse(scan["ok"])
        self.assertEqual(scan["error_code"], "MISSING_TEAM_CONFIG")

        preflight = run_preflight(self.ws, "TASK-E01-001")
        self.assertFalse(preflight.ok)
        self.assertEqual(preflight.checks[0].status, "FAIL")
        self.assertIn("team.yaml", preflight.checks[0].message)

        epic_manifest = resolve_epic_scope(self.ws, "E01")
        self.assertEqual(epic_manifest["error_type"], "MISSING_TEAM_CONFIG")

        done_res = mark_task_done(self.ws, "TASK-E01-001")
        self.assertEqual(done_res["status"], "ERROR")

    def test_custom_non_smart5_project_runs_preflight_epic_and_done(self):
        """A custom multi-repo project configured in .agent/team.yaml runs preflight, epic scope, and mark_task_done."""
        api_dir = self.ws / "api"
        docs_repo = self.ws / "docs"
        _init_git(api_dir)
        _init_git(docs_repo)

        (api_dir / "pyproject.toml").write_text("[project]\nname='acme-api'\n", encoding="utf-8")
        (api_dir / "app.py").write_text("print('init')\n", encoding="utf-8")
        _git(api_dir, "add", "-A")
        _git(api_dir, "commit", "-m", "init api")
        _git(api_dir, "checkout", "-b", "alice-20261208-task-e01-002")
        (api_dir / "app.py").write_text("print('v2')\n", encoding="utf-8")
        _git(api_dir, "add", "-A")
        _git(api_dir, "commit", "-m", "implement endpoint")
        api_sha = _git(api_dir, "rev-parse", "HEAD")

        (self.ws / ".agent").mkdir(parents=True)
        (self.ws / ".agent" / "team.yaml").write_text(
            'project_name: "Acme Commerce"\n'
            'project_slug: "acme-commerce"\n'
            'docs_root: "docs/ba"\n'
            'kb_root: ""\n'
            'topology: "multi-repo"\n'
            "repositories:\n"
            '  - name: "api"\n'
            '    path: "api"\n'
            '    role: "backend"\n'
            "    gates: []\n"
            '  - name: "docs"\n'
            '    path: "docs"\n'
            '    role: "docs"\n'
            "    gates: []\n"
            "members:\n"
            '  - member_id: "alice"\n'
            '    display_name: "Alice"\n'
            '    role: "Backend"\n'
            '    ai_agents: ["cursor"]\n',
            encoding="utf-8",
        )

        ba_root = docs_repo / "ba"
        (ba_root / "specs").mkdir(parents=True)
        (ba_root / "agent-work" / "plans").mkdir(parents=True)
        (ba_root / "agent-work" / "reviews" / "TASK-E01-002").mkdir(parents=True)

        spec_bytes = b"# SPEC-E01\n- AC-001: endpoint works\n"
        (ba_root / "specs" / "SPEC-E01.md").write_bytes(spec_bytes)
        spec_sha = hashlib.sha256(spec_bytes).hexdigest()

        plan_text = (
            "---\n"
            "task_id: TASK-E01-002\n"
            "classification: LIGHT\n"
            "repos: [api]\n"
            "declared_files: [api:app.py]\n"
            "kb_impact: NONE\n"
            "---\n# Plan\n"
        )
        plan_path = ba_root / "agent-work" / "plans" / "TASK-E01-002.md"
        plan_path.write_text(plan_text, encoding="utf-8")
        plan_sha = hashlib.sha256(plan_path.read_bytes()).hexdigest()

        (ba_root / "agent-work" / "DECISIONS.md").write_text(
            f"### DEC-AW-001 — Approval of SPEC-E01\n- `spec_content_sha256: {spec_sha}`\n\n"
            f"### DEC-AW-002 — Approval of plan\n- `plan_content_sha256: {plan_sha}`\n",
            encoding="utf-8",
        )
        (ba_root / "agent-work" / "reviews" / "TASK-E01-002" / "review-attempt-001.md").write_text(
            "APPROVED_TO_COMMIT\n", encoding="utf-8"
        )
        (ba_root / "agent-work" / "TASKS.md").write_text(
            "## Epic E01 — Core API\n\n"
            "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit status | Test evidence | Updated | Details |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
            f"| TASK-E01-002 | api | Build API | — | SPEC-E01 | B | 🧪 IMPLEMENTED_AWAITING_AUDIT | alice | alice | — | alice-20261208-task-e01-002 | — | api={api_sha[:7]} | 2026-12-08 | — |\n",
            encoding="utf-8",
        )
        _git(docs_repo, "add", "-A")
        _git(docs_repo, "commit", "-m", "init docs")

        probe = probe_workspace_project(self.ws)
        self.assertFalse(probe["missing_config"])
        self.assertIn("docs", probe["docs_candidates"])

        preflight = run_preflight(self.ws, "TASK-E01-002", run_gates=False)
        self.assertTrue(preflight.ok, [(c.check_id, c.status, c.message) for c in preflight.checks])

        epic = resolve_epic_scope(self.ws, "E01")
        self.assertNotIn("error", epic, epic)
        self.assertEqual(epic["task_ids"], ["TASK-E01-002"])

        done = mark_task_done(self.ws, "TASK-E01-002")
        self.assertEqual(done["status"], "SUCCESS", done)


if __name__ == "__main__":
    unittest.main()
