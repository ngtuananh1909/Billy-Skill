"""Hermetic unit tests for the auto-task skill scanner (scan_tasks.py)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
AUTO_SCRIPTS = REPO_ROOT / "core-skills" / "auto-task" / "scripts"
if str(AUTO_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(AUTO_SCRIPTS))


TASKS_HEADER = (
    "# TASKS.md\n\n"
    "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated | Chi tiết & Đầu ra (VI) |\n"
    "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
)


def make_row(
    task_id: str,
    *,
    repo: str = "Backend",
    desc: str = "Some task",
    depends_on: str = "None",
    spec: str = "SPEC-E04",
    gate: str = "B",
    status: str = "📥 BACKLOG",
    lead: str = "Billy",
    assignee: str = "Billy",
    support: str = "—",
    branch: str = "—",
) -> str:
    return (
        f"| {task_id} | {repo} | {desc} | {depends_on} | {spec} | {gate} | {status} | "
        f"{lead} | {assignee} | {support} | {branch} | — | — | 2026-12-05 | — |"
    )


class TestAutoTaskScanner(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self._tmp.name)
        (self.ws / ".agent").mkdir(parents=True)
        (self.ws / ".agent" / "team.yaml").write_text(
            "project_name: Acme\n"
            "project_slug: acme\n"
            "topology: multi-repo\n"
            "docs_root: acme-docs\n"
            "repositories:\n"
            "  - name: acme-docs\n    path: acme-docs\n    role: docs\n"
            "  - name: acme-backend\n    path: acme-backend\n    role: backend\n"
            "members:\n"
            "  - member_id: billy\n    display_name: Billy\n    role: backend\n"
            "  - member_id: bob\n    display_name: Bob\n    role: backend\n"
            "  - member_id: carol\n    display_name: Carol\n    role: frontend\n",
            encoding="utf-8",
        )
        (self.ws / "acme-docs" / "agent-work" / "claims").mkdir(parents=True)
        (self.ws / "acme-docs" / "specs").mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def write_member(self, member_id: str = "billy", display_name: str = "Billy", role: str = "Backend"):
        (self.ws / ".agent" / "member.local.yaml").write_text(
            f"member_id: {member_id}\ndisplay_name: {display_name}\nrole: {role}\n",
            encoding="utf-8",
        )

    def write_tasks(self, sections: list[tuple[str, list[str]]]):
        parts = [TASKS_HEADER]
        for heading, rows in sections:
            parts.append(f"\n## {heading}\n\n")
            parts.append(
                "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated | Chi tiết & Đầu ra (VI) |\n"
                "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
            )
            parts.extend(r + "\n" for r in rows)
        (self.ws / "acme-docs" / "agent-work" / "TASKS.md").write_text("".join(parts), encoding="utf-8")

    def write_questions(self, content: str):
        (self.ws / "acme-docs" / "agent-work" / "QUESTIONS.md").write_text(content, encoding="utf-8")

    def write_claim(self, task_id: str, member_id: str, status: str = "ACTIVE"):
        (self.ws / "acme-docs" / "agent-work" / "claims" / f"{task_id}.json").write_text(
            json.dumps({"task_id": task_id, "member_id": member_id, "status": status}),
            encoding="utf-8",
        )

    def test_missing_identity_returns_missing_identity_error(self):
        import scan_tasks

        self.write_tasks([("E04 — Criteria", [make_row("TASK-E04-001", depends_on="None")])])
        res = scan_tasks.scan_workspace(self.ws)
        self.assertFalse(res["ok"])
        self.assertEqual(res["error_code"], "MISSING_IDENTITY")

    def test_ownership_assignee_lead_fallback_and_support_exclusion(self):
        import scan_tasks

        self.write_member("billy")
        self.write_tasks([
            (
                "E04 — Criteria",
                [
                    make_row("TASK-E04-001", lead="Billy", assignee="billy"),
                    make_row("TASK-E04-002", lead="Billy", assignee="—"),
                    make_row("TASK-E04-003", lead="Billy", assignee="Carol", support="Billy"),
                    make_row("TASK-E04-004", lead="Bob", assignee="Bob", support="Billy"),
                ],
            )
        ])
        res = scan_tasks.scan_workspace(self.ws)
        self.assertTrue(res["ok"])
        eligible_ids = [t["task_id"] for t in res["eligible"]]
        self.assertEqual(eligible_ids, ["TASK-E04-001", "TASK-E04-002"])

    def test_priority_order_mid_flight_before_ready_before_backlog(self):
        import scan_tasks

        self.write_member("billy")
        self.write_tasks([
            (
                "E15 — Security",
                [make_row("TASK-E15-008", status="📥 BACKLOG", depends_on="None")],
            ),
            (
                "E04 — Criteria",
                [
                    make_row("TASK-E04-001", status="📥 BACKLOG", depends_on="None"),
                    make_row("TASK-E04-002", status="🟢 READY", depends_on="None"),
                    make_row("TASK-E04-003", status="🔄 IN_PROGRESS", depends_on="None"),
                    make_row("TASK-E04-004", status="❌ AUDIT_FAIL", depends_on="None"),
                    make_row("TASK-E04-005", status="🧪 IMPLEMENTED_AWAITING_AUDIT", depends_on="None"),
                    make_row("TASK-E04-006", status="🚀 READY_TO_PUBLISH", depends_on="None"),
                ],
            ),
        ])
        res = scan_tasks.scan_workspace(self.ws)
        mid_ids = [t["task_id"] for t in res["mid_flight"]]
        self.assertEqual(
            mid_ids,
            ["TASK-E04-006", "TASK-E04-005", "TASK-E04-004", "TASK-E04-003"],
        )
        self.assertEqual(res["mid_flight"][0]["recommended_action"], "safe-git-pr")
        self.assertEqual(res["mid_flight"][1]["recommended_action"], "audit-task")
        self.assertEqual(res["mid_flight"][2]["recommended_action"], "pick-task")

        elig_ids = [t["task_id"] for t in res["eligible"]]
        self.assertEqual(elig_ids, ["TASK-E04-002", "TASK-E04-001", "TASK-E15-008"])

    def test_dependencies_task_shorthand_spec_and_epic_ranges(self):
        import scan_tasks

        self.write_member("billy")
        self.write_tasks([
            (
                "E01 — Auth",
                [make_row("TASK-E01-001", status="✅ DONE"), make_row("TASK-E01-002", status="✅ DONE")],
            ),
            (
                "E02 — RBAC",
                [make_row("TASK-E02-001", status="✅ DONE"), make_row("TASK-E02-002", status="📥 BACKLOG", assignee="Carol")],
            ),
            (
                "E03 — Cycles",
                [make_row("TASK-E03-001", status="✅ DONE")],
            ),
            (
                "E07 — Evidence",
                [
                    make_row("TASK-E07-001", status="🧪 IMPLEMENTED_AWAITING_AUDIT", depends_on="E03", spec="SPEC-E07", gate="A"),
                    make_row("TASK-E07-002", status="📥 BACKLOG", depends_on="SPEC-E07", spec="SPEC-E07"),
                    make_row("TASK-E07-003", status="📥 BACKLOG", depends_on="E01-002, TASK-E03-001", spec="—"),
                    make_row("TASK-E07-004", status="📥 BACKLOG", depends_on="E01–E03 Must tasks", spec="—"),
                    make_row("TASK-E07-005", status="📥 BACKLOG", depends_on="E01, E03", spec="—"),
                ],
            ),
        ])
        res = scan_tasks.scan_workspace(self.ws)
        elig_ids = [t["task_id"] for t in res["eligible"]]
        blocked_map = {t["task_id"]: t for t in res["blocked"]}

        # E07-003 (E01-002 DONE, TASK-E03-001 DONE) & E07-005 (E01 DONE, E03 DONE) are eligible
        self.assertEqual(elig_ids, ["TASK-E07-003", "TASK-E07-005"])
        # E07-002 blocked because SPEC-E07 -> TASK-E07-001 is not DONE
        self.assertIn("TASK-E07-002", blocked_map)
        self.assertTrue(any("TASK-E07-001" in r for r in blocked_map["TASK-E07-002"]["reasons"]))
        # E07-004 blocked because E01-E03 includes E02-002 which is BACKLOG
        self.assertIn("TASK-E07-004", blocked_map)
        self.assertTrue(any("TASK-E02-002" in r for r in blocked_map["TASK-E07-004"]["reasons"]))

    def test_free_text_dependency_fails_closed_to_needs_check(self):
        import scan_tasks

        self.write_member("billy")
        self.write_tasks([
            (
                "E07 — Evidence",
                [
                    make_row("TASK-E07-001", status="✅ DONE", depends_on="None", spec="SPEC-E07", gate="A"),
                    make_row("TASK-E07-002", status="📥 BACKLOG", depends_on="SPEC-E07", spec="SPEC-E07"),
                    make_row("TASK-E07-003", status="📥 BACKLOG", depends_on="MinIO adapter", spec="SPEC-E07"),
                ],
            )
        ])
        res = scan_tasks.scan_workspace(self.ws)
        self.assertEqual([t["task_id"] for t in res["eligible"]], ["TASK-E07-002"])
        needs_ids = [t["task_id"] for t in res["needs_check"]]
        self.assertEqual(needs_ids, ["TASK-E07-003"])
        self.assertIn("MinIO adapter", res["needs_check"][0]["dependencies"]["free_text"])
        self.assertIn("TASK-E07-002", res["needs_check"][0]["dependencies"]["preceding_incomplete"])

    def test_claims_blocking_questions_and_blocked_status(self):
        import scan_tasks

        self.write_member("billy")
        self.write_tasks([
            (
                "E04 — Criteria",
                [
                    make_row("TASK-E04-001", status="⛔ BLOCKED", depends_on="None"),
                    make_row("TASK-E04-002", status="📥 BACKLOG", depends_on="None"),
                    make_row("TASK-E04-003", status="📥 BACKLOG", depends_on="None"),
                    make_row("TASK-E04-004", status="📥 BACKLOG", depends_on="None"),
                ],
            )
        ])
        self.write_claim("TASK-E04-002", "bob", "ACTIVE")
        self.write_claim("TASK-E04-004", "billy", "ACTIVE")
        self.write_questions(
            "# QUESTIONS.md\n\n"
            "### Q-010 — Blocker for E04-003\n"
            "- **Status**: OPEN, **Blocking**: yes\n"
            "- Linked: TASK-E04-003\n\n"
            "### Q-011 — Non-blocking note for E04-004\n"
            "- **Status**: OPEN, **Blocking**: no\n"
            "- Linked: TASK-E04-004\n"
        )
        res = scan_tasks.scan_workspace(self.ws)
        self.assertEqual([t["task_id"] for t in res["eligible"]], ["TASK-E04-004"])
        blocked_ids = {t["task_id"] for t in res["blocked"]}
        self.assertEqual(blocked_ids, {"TASK-E04-001", "TASK-E04-002", "TASK-E04-003"})

    def test_epic_filter_and_cli_json_and_markdown(self):
        self.write_member("billy")
        self.write_tasks([
            ("E04 — Criteria", [make_row("TASK-E04-001", depends_on="None")]),
            ("E15 — Security", [make_row("TASK-E15-008", depends_on="None")]),
        ])
        script = AUTO_SCRIPTS / "scan_tasks.py"
        proc_json = subprocess.run(
            [sys.executable, str(script), "--workspace", str(self.ws), "--epic", "E15", "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc_json.returncode, 0, proc_json.stderr)
        payload = json.loads(proc_json.stdout)
        self.assertEqual([t["task_id"] for t in payload["eligible"]], ["TASK-E15-008"])

        proc_md = subprocess.run(
            [sys.executable, str(script), "--workspace", str(self.ws)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc_md.returncode, 0, proc_md.stderr)
        self.assertIn("TASK-E04-001", proc_md.stdout)
        self.assertIn("TASK-E15-008", proc_md.stdout)

    def test_sprint_sections_and_hyperlinked_dependencies_have_no_free_text(self):
        import scan_tasks

        self.write_member("billy")
        self.write_tasks([
            (
                "Hoàn thành trước Sprint 1 (Pre-S1 DONE)",
                [make_row("TASK-E05-002", status="✅ DONE", depends_on="None", spec="[SPEC-E05](../specs/SPEC-E05.md)")],
            ),
            (
                "Sprint 1 (21/12–27/12/2026) — E05",
                [
                    make_row(
                        "TASK-E05-003",
                        status="📥 BACKLOG",
                        depends_on="[TASK-E05-002](#pre-s1-done)",
                        spec="[SPEC-E05](../specs/SPEC-E05.md)",
                    ),
                    make_row(
                        "TASK-E05-004",
                        status="📥 BACKLOG",
                        depends_on="[TASK-E05-003](#sprint-1)",
                        spec="[SPEC-E05](../specs/SPEC-E05.md)",
                    ),
                ],
            ),
        ])
        res = scan_tasks.scan_workspace(self.ws)
        self.assertTrue(res["ok"])
        self.assertEqual([t["task_id"] for t in res["eligible"]], ["TASK-E05-003"])
        self.assertEqual(res["needs_check"], [])
        self.assertEqual([t["task_id"] for t in res["blocked"]], ["TASK-E05-004"])
        self.assertEqual(res["blocked"][0]["dependencies"]["free_text"], [])
        self.assertFalse(res["blocked"][0]["dependencies"]["needs_semantic_check"])


if __name__ == "__main__":
    unittest.main()
