"""Unit and integration tests for Smart5 Jira Sync Engine.
Tests all requirements of Phase A3, A4, A5, and A7 offline with mocks/fixtures.
Zero live Jira writes.
"""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest

# Import engine
REPO_ROOT = Path(__file__).resolve().parents[1]
JIRA_SYNC_SCRIPT = REPO_ROOT / "core-skills" / "jira-sync" / "scripts" / "jira_sync.py"

import sys
sys.path.insert(0, str(JIRA_SYNC_SCRIPT.parent))
from jira_sync import JiraSyncEngine


class TestJiraSyncEngine(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.docs_dir = Path(self.temp_dir) / "smart5-docs"
        self.agent_work = self.docs_dir / "agent-work"
        self.agent_work.mkdir(parents=True)

        # Status map
        self.status_map_path = REPO_ROOT / "config" / "smart5-docs-jira-status-map.json"

        # Write fixture TASKS.md with explicit hierarchy and all statuses
        self.tasks_content = """# TASKS.md — Canonical Backlog and Task Ledger

## E00 — Foundation and contracts

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E00-001 | Primary repo | Write SPEC-E00 | None | SPEC-E00 | A | DONE | Billy | Billy | — | — | PASS | DEC-001 | 2026-11-13 |
| TASK-E00-002 | Backend | Error envelope | None | SPEC-E00 | B | DONE | Billy | Billy | — | feat/err | PASS | tests pass | 2026-11-13 |
| TASK-E00-003 | Backend | In progress task | TASK-E00-002 | SPEC-E00 | B | IN_PROGRESS | Billy | Billy | — | feat/inprog | — | — | 2026-11-14 |
| TASK-E00-004 | Frontend | Audit waiting | None | SPEC-E00 | B | IMPLEMENTED_AWAITING_AUDIT | TanPhat | TanPhat | Billy | feat/ui | — | — | 2026-11-15 |
| TASK-E00-005 | Backend | Ready task | None | SPEC-E00 | B | READY | Billy | Billy | — | — | — | — | 2026-11-15 |
| TASK-E00-006 | Frontend | Audit fail task | None | SPEC-E00 | B | AUDIT_FAIL | TanPhat | TanPhat | — | — | FAIL | — | 2026-11-15 |
| TASK-E00-007 | Gateway | Ready publish | None | SPEC-E00 | B | READY_TO_PUBLISH | Billy | Billy | — | — | PASS | tests pass | 2026-11-15 |
| TASK-E00-008 | All | Paused task | None | SPEC-E00 | B | PAUSED | Billy | Billy | — | — | — | — | 2026-11-15 |
| TASK-E00-009 | Backend | Blocked task | None | SPEC-E00 | B | BLOCKED | Billy | Billy | — | — | — | — | 2026-11-15 |
| TASK-E00-010 | Backend | Spec draft | None | SPEC-E00 | A | SPEC_DRAFT | Billy | Billy | — | — | — | — | 2026-11-15 |
| TASK-E00-011 | Backend | Awaiting approval | None | SPEC-E00 | A | AWAITING_APPROVAL | Billy | Billy | — | — | — | — | 2026-11-15 |
| TASK-E00-012 | Backend | Approved task | None | SPEC-E00 | A | APPROVED | Billy | Billy | — | — | — | — | 2026-11-15 |
| TASK-E00-013 | Backend | Backlog task | None | SPEC-E00 | B | BACKLOG | DuyTan | DuyTan | — | — | — | — | 2026-11-15 |
| TASK-E00-014 | Backend | Unknown status task | None | SPEC-E00 | B | UNKNOWN_STATUS | Billy | Billy | — | — | — | — | 2026-11-15 |

## E01 — Authentication

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E01-001 | Backend | E01 task | None | SPEC-E01 | B | BACKLOG | Billy | Billy | — | — | — | — | 2026-11-15 |
| TASK-E99-001 | Backend | Mismatched epic code | None | SPEC-E01 | B | BACKLOG | Billy | Billy | — | — | — | — | 2026-11-15 |

# Non-Epic Section

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E02-001 | Backend | Task outside explicit epic section | None | SPEC-E02 | B | BACKLOG | Billy | Billy | — | — | — | — | 2026-11-15 |
"""
        (self.agent_work / "TASKS.md").write_text(self.tasks_content, encoding="utf-8")
        (self.agent_work / "CURRENT.md").write_text("task: TASK-E00-003\nstatus: IN_PROGRESS\n", encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.temp_dir)

    def test_tasks_md_parsing_and_explicit_hierarchy(self):
        """Test explicit hierarchy enforcement and skip of tasks outside explicit epic sections."""
        engine = JiraSyncEngine(docs_dir=self.docs_dir, status_map_path=self.status_map_path)
        tasks, skips = engine.parse_tasks_md()

        task_ids = [t["task_id"] for t in tasks]
        self.assertIn("TASK-E00-001", task_ids)
        self.assertIn("TASK-E01-001", task_ids)

        # TASK-E99-001 has mismatched epic code inside E01 section -> must be skipped
        self.assertNotIn("TASK-E99-001", task_ids)
        # TASK-E02-001 is outside an explicit E<XX> section -> must be skipped
        self.assertNotIn("TASK-E02-001", task_ids)

        skip_ids = [s["task_id"] for s in skips]
        self.assertIn("TASK-E99-001", skip_ids)
        self.assertIn("TASK-E02-001", skip_ids)

    def test_status_mapping_and_unknown_blocking(self):
        """Test status mapping rules and unknown status blocking."""
        engine = JiraSyncEngine(docs_dir=self.docs_dir, status_map_path=self.status_map_path)
        plan = engine.generate_dry_run_plan(mode="all")

        # Check unknown status TASK-E00-014
        skipped_reasons = {s["task_id"]: s["reason"] for s in plan["skipped_items"]}
        self.assertIn("TASK-E00-014", skipped_reasons)
        self.assertEqual(skipped_reasons["TASK-E00-014"], "UNKNOWN_DOCS_STATUS")

        # Check mapped states in proposed operations
        ops_by_id = {op["task_id"]: op for op in plan["operations"]}
        self.assertEqual(ops_by_id["TASK-E00-001"]["proposed_after_state"]["status"], "Done")
        self.assertEqual(ops_by_id["TASK-E00-003"]["proposed_after_state"]["status"], "In Progress")
        self.assertEqual(ops_by_id["TASK-E00-004"]["proposed_after_state"]["status"], "Audit")
        self.assertEqual(ops_by_id["TASK-E00-005"]["proposed_after_state"]["status"], "Ready")
        self.assertEqual(ops_by_id["TASK-E00-006"]["proposed_after_state"]["status"], "Changes Requested")
        self.assertEqual(ops_by_id["TASK-E00-007"]["proposed_after_state"]["status"], "Ready for Acceptance")
        self.assertEqual(ops_by_id["TASK-E00-008"]["proposed_after_state"]["status"], "Paused")
        self.assertEqual(ops_by_id["TASK-E00-009"]["proposed_after_state"]["status"], "Blocked")
        self.assertEqual(ops_by_id["TASK-E00-010"]["proposed_after_state"]["status"], "Spec Review")
        self.assertEqual(ops_by_id["TASK-E00-011"]["proposed_after_state"]["status"], "Spec Review")
        self.assertEqual(ops_by_id["TASK-E00-012"]["proposed_after_state"]["status"], "Ready")
        self.assertEqual(ops_by_id["TASK-E00-013"]["proposed_after_state"]["status"], "Backlog")

    def test_owner_mapping_rules(self):
        """Test planned owner and verified assignee resolution."""
        engine = JiraSyncEngine(docs_dir=self.docs_dir, status_map_path=self.status_map_path)

        # Billy maps planned owner to Billy, verified assignee to Nguyen Tuan Anh
        p_owner, v_assignee = engine.map_planned_owner_and_assignee("Billy", "Billy")
        self.assertEqual(p_owner, "Billy")
        self.assertEqual(v_assignee, "Nguyễn Tuấn Anh")

        # Historical claude normalized to Billy
        p_owner, v_assignee = engine.map_planned_owner_and_assignee("HISTORICAL:claude", "claude")
        self.assertEqual(p_owner, "Billy")
        self.assertEqual(v_assignee, "Nguyễn Tuấn Anh")

        # Historical worker normalized to Billy
        p_owner, v_assignee = engine.map_planned_owner_and_assignee("HISTORICAL:worker_e00_1", "worker_e00_1")
        self.assertEqual(p_owner, "Billy")
        self.assertEqual(v_assignee, "Nguyễn Tuấn Anh")

        # DuyTan remains Unassigned
        p_owner, v_assignee = engine.map_planned_owner_and_assignee("DuyTan", "DuyTan")
        self.assertEqual(p_owner, "DuyTan")
        self.assertIsNone(v_assignee)

        # TanPhat remains Unassigned
        p_owner, v_assignee = engine.map_planned_owner_and_assignee("TanPhat", "TanPhat")
        self.assertEqual(p_owner, "TanPhat")
        self.assertIsNone(v_assignee)

    def test_all_task_and_one_task_scope(self):
        """Test dry-run scoping for all tasks vs exactly one task."""
        engine = JiraSyncEngine(docs_dir=self.docs_dir, status_map_path=self.status_map_path)

        # All scope
        all_plan = engine.generate_dry_run_plan(mode="all")
        self.assertGreater(len(all_plan["operations"]), 5)

        # Single task scope
        one_plan = engine.generate_dry_run_plan(mode="task", target_task_id="TASK-E00-003")
        self.assertEqual(len(one_plan["operations"]), 1)
        self.assertEqual(one_plan["operations"][0]["task_id"], "TASK-E00-003")

    def test_reconcile_mode_and_drift_detection(self):
        """Test reconcile mode reporting mismatches without scheduling write operations."""
        mock_jira = {
            "connector_available": True,
            "connector_type": "MOCK",
            "issues": {
                "SMART5-101": {
                    "key": "SMART5-101",
                    "status": "In Progress",  # Docs has Done -> status drift
                    "planned_owner": "Billy",
                    "labels": ["source-task-task-e00-001"],
                },
                "SMART5-102": {
                    "key": "SMART5-102",
                    "status": "Done",
                    "planned_owner": "Billy",
                    "labels": ["source-task-task-e00-002"],
                }
            }
        }
        engine = JiraSyncEngine(docs_dir=self.docs_dir, status_map_path=self.status_map_path, mock_jira_state=mock_jira)
        plan = engine.generate_dry_run_plan(mode="reconcile")

        drift_ops = [op for op in plan["operations"] if op["op_type"] == "DRIFT"]
        self.assertTrue(any(op["task_id"] == "TASK-E00-001" and op["drift_type"] == "VALUE_MISMATCH" for op in drift_ops))
        # Missing in Jira drift
        self.assertTrue(any(op["task_id"] == "TASK-E00-003" and op["drift_type"] == "MISSING_IN_JIRA" for op in drift_ops))
        # Zero CREATE/UPDATE/TRANSITION in reconcile mode
        self.assertEqual(plan["summary_counts"]["create"], 0)
        self.assertEqual(plan["summary_counts"]["update"], 0)
        self.assertEqual(plan["summary_counts"]["transition"], 0)

    def test_duplicate_prevention_and_conflict_blocking(self):
        """Test duplicate Jira issue detection and conflict blocking."""
        mock_jira = {
            "connector_available": True,
            "connector_type": "MOCK",
            "issues": {
                "SMART5-101": {
                    "key": "SMART5-101",
                    "status": "In Progress",
                    "planned_owner": "Billy",
                    "labels": ["source-task-task-e00-001"],
                },
                "SMART5-102": {
                    "key": "SMART5-102",
                    "status": "Done",
                    "planned_owner": "Billy",
                    "labels": ["source-task-task-e00-001"],  # Duplicate label!
                }
            }
        }
        engine = JiraSyncEngine(docs_dir=self.docs_dir, status_map_path=self.status_map_path, mock_jira_state=mock_jira)
        plan = engine.generate_dry_run_plan(mode="task", target_task_id="TASK-E00-001")

        skipped_reasons = {s["task_id"]: s["reason"] for s in plan["skipped_items"]}
        self.assertIn("TASK-E00-001", skipped_reasons)
        self.assertEqual(skipped_reasons["TASK-E00-001"], "DUPLICATE_JIRA_ISSUES_FOUND")

    def test_immutable_run_id_and_stale_plan_refusal(self):
        """Test immutable plan generation and refusal of expired or stale plans."""
        mock_jira = {
            "connector_available": True,
            "connector_type": "MOCK",
            "issues": {
                "SMART5-103": {
                    "key": "SMART5-103",
                    "status": "Backlog",
                    "planned_owner": "Billy",
                    "labels": ["source-task-task-e00-003"],
                }
            }
        }
        engine = JiraSyncEngine(docs_dir=self.docs_dir, status_map_path=self.status_map_path, mock_jira_state=mock_jira)
        plan = engine.generate_dry_run_plan(mode="task", target_task_id="TASK-E00-003")
        run_id = plan["run_id"]

        # Mutate Jira state in background before apply
        mock_jira["issues"]["SMART5-103"]["status"] = "Blocked"

        # Apply must detect stale state and abort
        res = engine.apply_plan(run_id)
        self.assertFalse(res["success"])
        self.assertIn("Stale Jira state detected", res["error"])

    def test_sequential_apply_read_after_write_and_stop_on_error(self):
        """Test sequential apply, read-after-write verification, and stop on first error."""
        mock_jira = {
            "connector_available": True,
            "connector_type": "MOCK",
            "issues": {}
        }
        # First test clean apply
        engine = JiraSyncEngine(docs_dir=self.docs_dir, status_map_path=self.status_map_path, mock_jira_state=mock_jira)
        plan = engine.generate_dry_run_plan(mode="task", target_task_id="TASK-E00-005")
        run_id = plan["run_id"]

        res = engine.apply_plan(run_id)
        self.assertTrue(res["success"])
        self.assertEqual(res["applied_count"], 1)

        # Check mapping file updated after verified write
        mapping_file = self.agent_work / "jira-mapping.json"
        self.assertTrue(mapping_file.is_file())
        with open(mapping_file, "r", encoding="utf-8") as f:
            mapping = json.load(f)
        self.assertIn("TASK-E00-005", mapping["tasks"])

        # Check audit log written append-only
        audit_log = self.agent_work / "jira-sync" / "audit.log"
        self.assertTrue(audit_log.is_file())
        with open(audit_log, "r", encoding="utf-8") as f:
            log_lines = f.readlines()
        self.assertTrue(any("APPLY_COMPLETED_SUCCESSFULLY" in l for l in log_lines))

        # Test stop-on-first-error with simulated write failure
        engine_fail = JiraSyncEngine(
            docs_dir=self.docs_dir,
            status_map_path=self.status_map_path,
            mock_jira_state=mock_jira,
            mock_write_error="Simulated network failure on write"
        )
        plan2 = engine_fail.generate_dry_run_plan(mode="task", target_task_id="TASK-E00-007")
        res2 = engine_fail.apply_plan(plan2["run_id"])
        self.assertFalse(res2["success"])
        self.assertIn("Write error on TASK-E00-007", res2["error"])

    def test_real_smart5_docs_fixture_parsing(self):
        """Test parsing of the hermetic 168-item smart5-docs TASKS.md snapshot."""
        fixture_tasks = REPO_ROOT / "tests" / "fixtures" / "tasks_168_snapshot.md"
        shutil.copy2(fixture_tasks, self.agent_work / "TASKS.md")

        engine = JiraSyncEngine(docs_dir=self.docs_dir, status_map_path=self.status_map_path)
        tasks, skips = engine.parse_tasks_md()
        self.assertEqual(len(tasks), 168)
        epics = [t for t in tasks if t["issue_type"] == "Epic"]
        self.assertEqual(len(epics), 18)
        regular_tasks = [t for t in tasks if t["issue_type"] == "Task"]
        self.assertEqual(len(regular_tasks), 150)
        self.assertEqual(len(skips), 0)

        # Check topological order: all Epics before Tasks
        first_task_idx = next(i for i, t in enumerate(tasks) if t["issue_type"] == "Task")
        last_epic_idx = max(i for i, t in enumerate(tasks) if t["issue_type"] == "Epic")
        self.assertLess(last_epic_idx, first_task_idx)

        task_ids = [t["task_id"] for t in tasks]
        self.assertIn("E00", task_ids)
        self.assertIn("E17", task_ids)
        self.assertIn("TASK-E00-001", task_ids)
        self.assertIn("TASK-E00-006", task_ids)
        self.assertIn("TASK-E00-007", task_ids)
        self.assertIn("TASK-E00-008", task_ids)
        self.assertIn("TASK-E17-008", task_ids)

    def test_production_dry_run_isolates_sync_test_issues(self):
        """Test production dry-run ignores isolated test issues in Jira remote state."""
        fixture_tasks = REPO_ROOT / "tests" / "fixtures" / "tasks_168_snapshot.md"
        # Copy canonical snapshot TASKS.md to isolated test dir to ensure clean mapping state
        shutil.copy2(fixture_tasks, self.agent_work / "TASKS.md")
        (self.agent_work / "CURRENT.md").write_text("task: None\n", encoding="utf-8")

        mock_jira = {
            "connector_available": True,
            "connector_type": "MOCK",
            "issues": {
                "SMART5-1": {
                    "key": "SMART5-1",
                    "status": "Backlog",
                    "planned_owner": "Billy",
                    "labels": ["sync-test", "source-smart5-docs", "test-only"],
                    "is_test": True,
                },
                "SMART5-2": {
                    "key": "SMART5-2",
                    "status": "Backlog",
                    "planned_owner": "Billy",
                    "labels": ["sync-test", "source-smart5-docs", "test-only"],
                    "is_test": True,
                },
                "SMART5-3": {
                    "key": "SMART5-3",
                    "status": "Backlog",
                    "planned_owner": "Billy",
                    "labels": ["sync-test", "source-smart5-docs", "test-only"],
                    "is_test": True,
                },
            }
        }
        engine = JiraSyncEngine(docs_dir=self.docs_dir, status_map_path=self.status_map_path, mock_jira_state=mock_jira)
        plan = engine.generate_dry_run_plan(mode="all")

        # Must have 168 operations, all CREATE
        self.assertEqual(plan["summary_counts"]["total_tasks_evaluated"], 168)
        self.assertEqual(plan["summary_counts"]["create"], 168)
        self.assertEqual(plan["summary_counts"]["update"], 0)
        self.assertEqual(plan["summary_counts"]["transition"], 0)
        self.assertEqual(plan["summary_counts"]["no_op"], 0)
        self.assertEqual(plan["summary_counts"]["skipped"], 0)

        # Check owner breakdown
        owners = {}
        for op in plan["operations"]:
            o = op["proposed_after_state"]["planned_owner"]
            owners[o] = owners.get(o, 0) + 1
        self.assertEqual(owners.get("Billy"), 122)
        self.assertEqual(owners.get("DuyTan"), 24)
        self.assertEqual(owners.get("TanPhat"), 22)
        self.assertNotIn("HISTORICAL:claude", owners)
        self.assertNotIn("HISTORICAL:worker_e00_1", owners)

        # Check target status breakdown
        target_statuses = {}
        for op in plan["operations"]:
            st = op["proposed_after_state"]["status"]
            target_statuses[st] = target_statuses.get(st, 0) + 1
        self.assertEqual(target_statuses.get("Backlog"), 153)
        self.assertEqual(target_statuses.get("Done"), 14)
        self.assertEqual(target_statuses.get("Audit"), 1)

        # Ensure zero sync-test issues matched
        op_keys = [op.get("jira_key") for op in plan["operations"]]
        self.assertNotIn("SMART5-1", op_keys)
        self.assertNotIn("SMART5-2", op_keys)
        self.assertNotIn("SMART5-3", op_keys)

    def test_sprint_and_pres1_sections_infer_epic_on_demand(self):
        sprint_tasks = """# TASKS.md

## Sprint 1 (21/12–27/12/2026) — E05 + E01

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E01-012 | Backend | Reload session | [TASK-E01-002](#pre-s1-done) | [SPEC-E01](../specs/SPEC-E01.md) | B | BACKLOG | Billy | Billy | — | — | — | — | 2026-12-20 |
| TASK-E05-003 | Backend | CSV upload | [TASK-E05-002](#pre-s1-done) | [SPEC-E05](../specs/SPEC-E05.md) | B | BACKLOG | Billy | Billy | — | — | — | — | 2026-12-20 |

## Hoàn thành trước Sprint 1 (Pre-S1 DONE)

<details>
<summary>Done</summary>

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E01-002 | Backend | Auth models | None | [SPEC-E01](../specs/SPEC-E01.md) | B | DONE | Billy | Billy | — | main | PASS | db75edd | 2026-11-17 |

</details>

## E02 — Explicit Epic Section

| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK-E99-001 | Backend | Wrong epic inside explicit E02 | None | SPEC-E02 | B | BACKLOG | Billy | Billy | — | — | — | — | 2026-12-20 |
"""
        (self.agent_work / "TASKS.md").write_text(sprint_tasks, encoding="utf-8")
        engine = JiraSyncEngine(docs_dir=self.docs_dir, status_map_path=self.status_map_path)
        items, skips = engine.parse_tasks_md()

        epics = {i["epic_code"]: i for i in items if i["issue_type"] == "Epic"}
        tasks = {i["task_id"]: i for i in items if i["issue_type"] == "Task"}
        self.assertEqual(set(epics), {"E01", "E05", "E02"})
        self.assertEqual(epics["E01"]["epic_title"], "Epic E01")
        self.assertEqual(epics["E05"]["epic_title"], "Epic E05")
        self.assertEqual(set(tasks), {"TASK-E01-012", "TASK-E05-003", "TASK-E01-002"})
        self.assertEqual(tasks["TASK-E01-012"]["parent_id"], "E01")
        self.assertEqual(tasks["TASK-E05-003"]["parent_id"], "E05")
        self.assertEqual(tasks["TASK-E01-002"]["parent_id"], "E01")
        self.assertEqual([(s["task_id"], s["reason"]) for s in skips], [("TASK-E99-001", "AMBIGUOUS_PARENT_MISMATCH")])


if __name__ == "__main__":
    unittest.main()
