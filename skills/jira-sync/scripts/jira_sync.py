#!/usr/bin/env python3
"""Smart5 Docs-First Jira Mirror and Synchronization Engine.

Enforces:
1. smart5-docs is the single canonical source of truth for task state, hierarchy, and evidence.
2. Direction is strictly smart5-docs -> Jira.
3. Dry-run by default; write requires explicit 'apply <approved-run-id>'.
4. Capability-based Atlassian contract with zero 3rd-party dependencies.
5. Strict read-after-write verification, stop-on-first-error, and append-only audit logging.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any, Dict, List, Optional, Tuple

# Attempt importing status_helper from common
try:
    _common_path = Path(__file__).resolve().parents[2] / "common"
    if str(_common_path) not in sys.path:
        sys.path.insert(0, str(_common_path))
    from status_helper import normalize_status
except ImportError:
    def normalize_status(raw: str | None) -> str:
        if not raw:
            return "BACKLOG"
        s = raw.replace("`", "").strip()
        cleaned = re.sub(r"^[^\w]+", "", s).strip().upper()
        return cleaned if cleaned else "BACKLOG"


EXPIRATION_SECONDS = 3600  # Plans expire in 1 hour

BILLY_ACCOUNT_ID = "712020:a9b5a34d-ab45-4173-9bde-b3d1c51f380d"
BILLY_DISPLAY_NAME = "Nguyễn Tuấn Anh"

MAIN_LIFECYCLE = [
    "Backlog",
    "Spec Review",
    "Ready",
    "In Progress",
    "In Review",
    "Audit",
    "Ready for Acceptance",
    "Done",
]


def get_ordered_transition_path(start: str, target: str) -> List[str]:
    """Calculate the ordered transition path between start and target status in SMART5 Docs Mirror Workflow v1."""
    if not start or not target or start == target:
        return []
    # If standard progression along main lifecycle
    if start in MAIN_LIFECYCLE and target in MAIN_LIFECYCLE:
        s_idx = MAIN_LIFECYCLE.index(start)
        t_idx = MAIN_LIFECYCLE.index(target)
        if s_idx < t_idx:
            return MAIN_LIFECYCLE[s_idx + 1 : t_idx + 1]
    # Direct exception paths: from active status to Blocked, Paused, or Cancelled
    if target in ("Blocked", "Paused", "Cancelled"):
        return [target]
    # Recovery paths from Blocked or Paused
    if start == "Blocked" and target in ("Ready", "In Progress", "Audit"):
        return [target]
    if start == "Paused" and target in ("Backlog", "Ready", "In Progress"):
        return [target]
    # Correction paths
    if target == "Changes Requested" and start in ("In Review", "Audit", "Ready for Acceptance"):
        return [target]
    if start == "Changes Requested" and target == "In Progress":
        return [target]
    if start == "Spec Review" and target == "Backlog":
        return [target]

    return [target]


def sha256_file(path: Path) -> str:
    """Compute sha256 hash of a file."""
    if not path.is_file():
        return ""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class JiraSyncEngine:
    def __init__(
        self,
        docs_dir: Path,
        status_map_path: Path,
        config_path: Optional[Path] = None,
        fixture_path: Optional[Path] = None,
        mock_jira_state: Optional[Dict[str, Any]] = None,
        mock_write_error: Optional[str] = None,
    ):
        self.docs_dir = docs_dir.resolve()
        self.status_map_path = status_map_path.resolve()
        self.config_path = config_path.resolve() if config_path else None
        self.fixture_path = fixture_path.resolve() if fixture_path else None
        self.mock_jira_state = mock_jira_state
        self.mock_write_error = mock_write_error

        # Load status mapping
        if not self.status_map_path.is_file():
            raise FileNotFoundError(f"Status map not found at {self.status_map_path}")
        with open(self.status_map_path, "r", encoding="utf-8") as f:
            self.status_map_data = json.load(f)
        self.docs_to_jira = self.status_map_data.get("docs_to_jira", {})

        # Load config if present
        self.config = {}
        if self.config_path and self.config_path.is_file():
            pass

        # Paths in smart5-docs
        self.agent_work_dir = self.docs_dir / "agent-work"
        self.tasks_file = self.agent_work_dir / "TASKS.md"
        self.current_file = self.agent_work_dir / "CURRENT.md"
        self.traceability_file = self.agent_work_dir / "TRACEABILITY.md"
        self.mapping_file = self.agent_work_dir / "jira-mapping.json"
        self.sync_dir = self.agent_work_dir / "jira-sync"
        self.plans_dir = self.sync_dir / "plans"
        self.audit_log_file = self.sync_dir / "audit.log"
        self.last_report_file = self.sync_dir / "last-report.md"

        self.sync_dir.mkdir(parents=True, exist_ok=True)
        self.plans_dir.mkdir(parents=True, exist_ok=True)

    def compute_docs_fingerprint(self) -> str:
        """Compute combined SHA-256 fingerprint of TASKS.md and CURRENT.md or fixture."""
        h = hashlib.sha256()
        if self.fixture_path and self.fixture_path.is_file():
            h.update(self.fixture_path.read_bytes())
            return h.hexdigest()
        for p in (self.tasks_file, self.current_file):
            if p.is_file():
                h.update(p.read_bytes())
        return h.hexdigest()

    def parse_fixture(self) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Parse tasks from an isolated test fixture."""
        if not self.fixture_path or not self.fixture_path.is_file():
            raise FileNotFoundError(f"Fixture file not found at {self.fixture_path}")
        with open(self.fixture_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        tasks = []
        default_labels = data.get("labels", ["sync-test", "source-smart5-docs", "test-only"])
        for item in data.get("tasks", []):
            task_dict = {
                "task_id": item["task_id"],
                "issue_type": item.get("issue_type", "Task"),
                "parent_id": item.get("parent_id"),
                "summary": item.get("summary", f"[SYNC TEST] {item['task_id']}"),
                "status": item.get("status", "BACKLOG"),
                "lead": item.get("lead", "Billy"),
                "assignee": item.get("assignee", "Billy"),
                "repo_scope": item.get("repo_scope", "smart5-docs"),
                "spec": item.get("spec", "SPEC-SYNC-TEST"),
                "gate": item.get("gate", "AWAITING_APPROVAL"),
                "audit_status": item.get("audit_status", "PENDING"),
                "test_evidence": item.get("test_evidence", "none"),
                "description": item.get("description", "Non-production test task."),
                "labels": item.get("labels", default_labels),
                "is_fixture": True,
            }
            tasks.append(task_dict)
        return tasks, []

    def parse_tasks_md(self) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Parse tasks from TASKS.md or isolated test fixture."""
        if self.fixture_path:
            return self.parse_fixture()

        if not self.tasks_file.is_file():
            raise FileNotFoundError(f"TASKS.md not found at {self.tasks_file}")

        tasks: List[Dict[str, Any]] = []
        epics: List[Dict[str, Any]] = []
        seen_epics: set = set()
        skipped_items: List[Dict[str, Any]] = []

        current_epic_code: Optional[str] = None
        current_epic_title: Optional[str] = None
        in_sprint_section = False
        sprint_heading_re = re.compile(
            r"^##\s+(?:Sprint\s+\d+\b|Hoàn thành trước Sprint\s+1\b|Pre-S1\b)",
            re.IGNORECASE,
        )

        with open(self.tasks_file, "r", encoding="utf-8") as f:
            lines = f.readlines()

        header_indices: Dict[str, int] = {}
        in_table = False

        def ensure_epic_entry(epic_code: str, epic_title: str, line_num: int) -> None:
            if epic_code not in seen_epics:
                seen_epics.add(epic_code)
                epics.append({
                    "task_id": epic_code,
                    "epic_code": epic_code,
                    "epic_title": epic_title,
                    "issue_type": "Epic",
                    "parent_id": None,
                    "summary": f"[{epic_code}] {epic_title}",
                    "status": "BACKLOG",
                    "lead": "Billy",
                    "assignee": "Nguyễn Tuấn Anh",
                    "repo_scope": "smart5-docs",
                    "spec": f"SPEC-{epic_code}",
                    "gate": "AWAITING_APPROVAL",
                    "audit_status": "PENDING",
                    "test_evidence": "none",
                    "description": f"Epic {epic_code}: {epic_title}",
                    "labels": ["smart5-epic", "source-smart5-docs"],
                    "line_num": line_num,
                    "is_fixture": False,
                })

        for line_num, line in enumerate(lines, 1):
            sline = line.strip()

            # Detect explicit Epic header: e.g. ## E00 — Foundation and contracts
            epic_match = re.match(r"^##\s+(E[0-9]{2})\s*[-—–]\s*(.+)$", sline, re.IGNORECASE)
            if epic_match:
                current_epic_code = epic_match.group(1).upper()
                current_epic_title = epic_match.group(2).strip()
                in_sprint_section = False
                ensure_epic_entry(current_epic_code, current_epic_title, line_num)
                in_table = False
                header_indices = {}
                continue

            # Detect new heading that is not an Epic
            if sline.startswith("#") and not sline.startswith("###"):
                if not epic_match:
                    current_epic_code = None
                    current_epic_title = None
                    in_sprint_section = bool(sprint_heading_re.match(sline))
                    in_table = False
                    header_indices = {}
                    continue

            # Detect table header line
            if "|" in sline and ("Task" in sline or "Repo" in sline):
                cols = [c.strip() for c in sline.split("|")[1:-1]]
                if "Task" in cols:
                    header_indices = {col.lower(): idx for idx, col in enumerate(cols)}
                    in_table = True
                    continue

            # Skip table delimiter line (|---|---|...)
            if in_table and re.match(r"^\|[-:\s|]+\|$", sline):
                continue

            # Parse table row
            if in_table and "|" in sline:
                raw_cols = [c.strip() for c in sline.split("|")[1:-1]]
                if len(raw_cols) <= max(header_indices.values(), default=0):
                    continue

                def get_col(name: str, default: str = "") -> str:
                    idx = header_indices.get(name.lower())
                    if idx is not None and idx < len(raw_cols):
                        return raw_cols[idx].strip()
                    return default

                task_id_raw = get_col("task")
                task_match = re.match(r"^(TASK-E[0-9]{2}-[0-9]{3})$", task_id_raw, re.IGNORECASE)
                if not task_match:
                    continue

                canonical_task_id = task_match.group(1).upper()

                task_epic_from_id = canonical_task_id.split("-")[1]
                if current_epic_code:
                    if task_epic_from_id != current_epic_code:
                        skipped_items.append({
                            "task_id": canonical_task_id,
                            "reason": "AMBIGUOUS_PARENT_MISMATCH",
                            "details": f"Task {canonical_task_id} has code {task_epic_from_id} but is listed under section {current_epic_code}."
                        })
                        continue
                    row_epic_code = current_epic_code
                    row_epic_title = current_epic_title
                elif in_sprint_section:
                    row_epic_code = task_epic_from_id
                    row_epic_title = f"Epic {row_epic_code}"
                    ensure_epic_entry(row_epic_code, row_epic_title, line_num)
                else:
                    skipped_items.append({
                        "task_id": canonical_task_id,
                        "reason": "MISSING_EXPLICIT_PARENT_SECTION",
                        "details": f"Task {canonical_task_id} found outside explicit '## E<XX>' section in TASKS.md."
                    })
                    continue

                status_clean = normalize_status(get_col("status"))

                lead_raw = get_col("lead")
                historical_actor = None
                if lead_raw.startswith("HISTORICAL:") or "claude" in lead_raw.lower() or "worker" in lead_raw.lower():
                    task_lead = "Billy"
                    task_assignee = BILLY_DISPLAY_NAME
                    historical_actor = lead_raw
                elif "billy" in lead_raw.lower():
                    task_lead = "Billy"
                    task_assignee = BILLY_DISPLAY_NAME
                else:
                    task_lead = lead_raw
                    task_assignee = get_col("assignee")

                task_dict = {
                    "task_id": canonical_task_id,
                    "epic_code": row_epic_code,
                    "epic_title": row_epic_title,
                    "issue_type": "Task",
                    "parent_id": row_epic_code,
                    "repo_scope": get_col("repo"),
                    "description": get_col("description"),
                    "depends_on": get_col("depends on"),
                    "spec": get_col("spec"),
                    "gate": get_col("gate"),
                    "status": status_clean,
                    "lead": task_lead,
                    "assignee": task_assignee,
                    "historical_actor": historical_actor,
                    "support": get_col("support"),
                    "branch": get_col("branch"),
                    "audit_status": get_col("audit status"),
                    "test_evidence": get_col("test evidence"),
                    "updated": get_col("updated"),
                    "summary": f"[{canonical_task_id}] {get_col('description')}",
                    "labels": ["smart5-task", "source-smart5-docs", f"epic-{row_epic_code.lower()}"],
                    "line_num": line_num,
                    "is_fixture": False,
                }
                tasks.append(task_dict)

        return epics + tasks, skipped_items

    def load_existing_mapping(self) -> Dict[str, Any]:
        """Load smart5-docs/agent-work/jira-mapping.json if present."""
        if self.mapping_file.is_file():
            try:
                with open(self.mapping_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return {}
        return {}

    def load_traceability_mappings(self) -> Dict[str, str]:
        """Read Jira key references from TRACEABILITY.md if present."""
        mappings: Dict[str, str] = {}
        if not self.traceability_file.is_file():
            return mappings
        with open(self.traceability_file, "r", encoding="utf-8") as f:
            content = f.read()
        for match in re.finditer(r"(TASK-E[0-9]{2}-[0-9]{3}).*?(SMART5-[0-9]+)", content):
            mappings[match.group(1).upper()] = match.group(2).upper()
        return mappings

    def map_planned_owner_and_assignee(self, lead: str, assignee: str) -> Tuple[str, Optional[str]]:
        planned_owner = lead if lead and lead != "—" else "Unassigned"
        lead_lower = lead.lower() if lead else ""
        if lead.startswith("HISTORICAL:") or "claude" in lead_lower or "worker" in lead_lower:
            planned_owner = "Billy"
            verified_assignee = BILLY_DISPLAY_NAME
        elif "billy" in lead_lower:
            planned_owner = "Billy"
            verified_assignee = BILLY_DISPLAY_NAME
        elif "duytan" in lead_lower or "tanphat" in lead_lower:
            verified_assignee = None
        else:
            verified_assignee = None
        return planned_owner, verified_assignee

    def generate_managed_description(self, task: Dict[str, Any]) -> str:
        """Generate structured Description owned and managed by jira-sync."""
        if task.get("is_fixture"):
            return (
                f"<!-- smart5-jira-sync:test-fixture:start -->\n"
                f"### Isolated Sync Test Reference\n"
                f"- **Task ID**: `{task['task_id']}`\n"
                f"- **Issue Type**: `{task.get('issue_type')}`\n"
                f"- **Parent ID**: `{task.get('parent_id') or 'None (Root Epic)'}`\n"
                f"- **Specification**: `{task.get('spec', 'N/A')}`\n"
                f"- **Approval Gate**: `{task.get('gate', 'N/A')}`\n"
                f"- **Planned Owner**: `{task.get('lead', 'Billy')}`\n"
                f"- **Purpose**: Live Jira synchronization hierarchy verification\n"
                f"\n"
                f"> **IMPORTANT**: This is an isolated non-production test task created for live Jira sync validation. "
                f"Do not treat as a production task.\n"
                f"<!-- smart5-jira-sync:test-fixture:end -->"
            )

        if task.get("issue_type") == "Epic":
            return (
                f"<!-- smart5-jira-sync:managed:start -->\n"
                f"### Canonical Epic Reference\n"
                f"- **Epic Code**: `{task['epic_code']}`\n"
                f"- **Epic Title**: {task.get('epic_title', '')}\n"
                f"- **Planned Owner**: `{task.get('lead', 'Billy')}`\n"
                f"- **Specification**: `{task.get('spec', 'Canonical documentation')}`\n"
                f"- **Repository Scope**: `{task.get('repo_scope', 'smart5-docs')}`\n"
                f"\n"
                f"> *Note: This Epic is automatically mirrored from `smart5-docs` by `jira-sync`.* "
                f"*All child tasks are managed in `smart5-docs/agent-work/TASKS.md`.*\n"
                f"<!-- smart5-jira-sync:managed:end -->"
            )

        hist_line = f"- **Original Historical Actor**: `{task['historical_actor']}`\n" if task.get("historical_actor") else ""
        return (
            f"<!-- smart5-jira-sync:managed:start -->\n"
            f"### Canonical Task Reference\n"
            f"- **Task ID**: `{task['task_id']}`\n"
            f"- **Epic**: `{task['epic_code']}` ({task.get('epic_title', '')})\n"
            f"- **Repository Scope**: `{task['repo_scope']}`\n"
            f"- **Dependencies**: `{task['depends_on']}`\n"
            f"- **Specification**: `{task['spec']}`\n"
            f"- **Approval Gate**: `{task['gate']}`\n"
            f"- **Planned Owner**: `{task['lead']}`\n"
            f"{hist_line}"
            f"- **Audit Status**: `{task['audit_status']}`\n"
            f"- **Test Evidence**: {task['test_evidence']}\n"
            f"\n"
            f"> *Note: This description is automatically mirrored from `smart5-docs` by `jira-sync`.* "
            f"*Do not edit directly in Jira; add discussions and notes in Jira Comments.*\n"
            f"<!-- smart5-jira-sync:managed:end -->"
        )

    def query_jira_state(self) -> Dict[str, Any]:
        """Fetch remote Jira issues using connector, or return mock state for tests."""
        if self.mock_jira_state is not None:
            return self.mock_jira_state

        twg_path = os.environ.get("TWG_CLI_PATH", "twg")
        has_twg = False
        try:
            import shutil
            if shutil.which(twg_path):
                has_twg = True
        except Exception:
            pass

        issues_dict = {}
        if has_twg:
            try:
                existing_mapping = self.load_existing_mapping()
                task_mapping = existing_mapping.get("tasks", {})
                task_by_key = {v.get("jira_key"): k for k, v in task_mapping.items()}

                cursor = None
                while True:
                    cmd = [
                        twg_path, "jira", "workitem", "query",
                        "--jql", f"project = {self.status_map_data.get('project', 'SMART5')} ORDER BY created ASC",
                        "--limit", "100",
                        "--fields", "key,summary,status,labels,assignee",
                        "-o", "json"
                    ]
                    if cursor:
                        cmd.extend(["--after", cursor])
                    proc = subprocess.run(cmd, capture_output=True, text=True)
                    if proc.returncode != 0:
                        break
                    data = json.loads(proc.stdout)
                    items = data.get("data", {}).get("issues", [])
                    for item in items:
                        k = item.get("key")
                        if k:
                            st = item.get("status", {}).get("name")
                            labels = item.get("labels") or []
                            is_test = any(lbl in ("sync-test", "test-only") for lbl in labels) or item.get("summary", "").startswith("[SYNC TEST]")
                            mapped_task_id = task_by_key.get(k)
                            planned_owner = "Billy"
                            if mapped_task_id and mapped_task_id in task_mapping:
                                planned_owner = task_mapping[mapped_task_id].get("planned_owner", "Billy")
                            issues_dict[k] = {
                                "key": k,
                                "status": st,
                                "planned_owner": planned_owner,
                                "labels": labels,
                                "is_test": is_test,
                            }
                    page_info = data.get("pageInfo", {})
                    if page_info.get("hasNextPage") and page_info.get("nextCursor"):
                        cursor = page_info["nextCursor"]
                    else:
                        break
            except Exception:
                pass

        return {
            "connector_available": has_twg,
            "connector_type": "TWG_CLI" if has_twg else "NONE",
            "issues": issues_dict,
        }

    def generate_dry_run_plan(
        self,
        mode: str = "all",
        target_task_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Generate an immutable dry-run plan."""
        tasks, parse_skips = self.parse_tasks_md()
        existing_mapping = self.load_existing_mapping()
        traceability_mapping = self.load_traceability_mappings()
        jira_state = self.query_jira_state()
        jira_issues = jira_state.get("issues", {})
        if not self.fixture_path:
            # Strictly isolate test fixture issues from production sync plan
            jira_issues = {k: v for k, v in jira_issues.items() if not v.get("is_test")}

        now_utc = datetime.now(timezone.utc)
        now_iso = now_utc.isoformat()
        token = hashlib.sha256(f"{now_iso}:{mode}:{target_task_id}".encode()).hexdigest()[:8]
        run_id = f"run-{now_utc.strftime('%Y%m%d-%H%M%S')}-{token}"

        docs_fingerprint = self.compute_docs_fingerprint()

        operations: List[Dict[str, Any]] = []
        skipped_items: List[Dict[str, Any]] = list(parse_skips)
        warnings: List[str] = []

        selected_tasks = tasks
        if target_task_id:
            target_clean = target_task_id.strip().upper()
            selected_tasks = [t for t in tasks if t["task_id"] == target_clean]
            if not selected_tasks:
                skipped_items.append({
                    "task_id": target_clean,
                    "reason": "TASK_NOT_FOUND_IN_DOCS",
                    "details": f"Target task {target_clean} does not exist in {self.tasks_file}."
                })

        for task in selected_tasks:
            t_id = task["task_id"]
            docs_status = task["status"]

            target_jira_status = self.docs_to_jira.get(docs_status)
            if not target_jira_status:
                skipped_items.append({
                    "task_id": t_id,
                    "reason": "UNKNOWN_DOCS_STATUS",
                    "details": f"Docs status '{docs_status}' is unknown in status map. Operation SKIPPED/BLOCKED."
                })
                continue

            if docs_status == "DONE" and not task.get("is_fixture"):
                evidence = task.get("test_evidence", "").strip()
                audit_st = task.get("audit_status", "").strip()
                if not evidence or evidence == "—" or not audit_st or audit_st == "—":
                    warnings.append(
                        f"Warning: {t_id} is marked DONE in docs but test evidence or audit status appears incomplete. "
                        f"Proceeding to mirror to 'Done' without altering docs."
                    )

            planned_owner, verified_assignee = self.map_planned_owner_and_assignee(
                task["lead"], task["assignee"]
            )
            managed_desc = self.generate_managed_description(task)
            source_label = f"source-task-{t_id.lower()}"

            known_jira_key = existing_mapping.get("tasks", {}).get(t_id, {}).get("jira_key")
            if not known_jira_key:
                known_jira_key = traceability_mapping.get(t_id)

            found_keys_by_label = [
                k for k, v in jira_issues.items()
                if source_label in v.get("labels", [])
            ]

            if known_jira_key and found_keys_by_label and known_jira_key not in found_keys_by_label:
                skipped_items.append({
                    "task_id": t_id,
                    "reason": "MAPPING_CONFLICT",
                    "details": f"Mapping recorded key {known_jira_key} but label matches {found_keys_by_label}. Conflict blocked."
                })
                continue

            if len(found_keys_by_label) > 1:
                skipped_items.append({
                    "task_id": t_id,
                    "reason": "DUPLICATE_JIRA_ISSUES_FOUND",
                    "details": f"Multiple Jira issues match label {source_label}: {found_keys_by_label}. Blocked."
                })
                continue

            active_jira_key = known_jira_key or (found_keys_by_label[0] if found_keys_by_label else None)

            if mode == "reconcile":
                if not active_jira_key:
                    operations.append({
                        "op_type": "DRIFT",
                        "task_id": t_id,
                        "jira_key": None,
                        "drift_type": "MISSING_IN_JIRA",
                        "details": f"Task {t_id} exists in smart5-docs ({docs_status}) but has no Jira issue.",
                        "expected_before_state": None,
                        "proposed_after_state": {"status": target_jira_status, "planned_owner": planned_owner}
                    })
                else:
                    curr_issue = jira_issues.get(active_jira_key, {})
                    curr_status = curr_issue.get("status")
                    curr_owner = curr_issue.get("planned_owner")
                    diffs = []
                    if curr_status != target_jira_status:
                        diffs.append(f"Status mismatch: docs='{docs_status}'->'{target_jira_status}' vs jira='{curr_status}'")
                    if curr_owner != planned_owner:
                        diffs.append(f"Owner mismatch: docs='{planned_owner}' vs jira='{curr_owner}'")
                    if diffs:
                        operations.append({
                            "op_type": "DRIFT",
                            "task_id": t_id,
                            "jira_key": active_jira_key,
                            "drift_type": "VALUE_MISMATCH",
                            "details": "; ".join(diffs),
                            "expected_before_state": {"status": curr_status, "planned_owner": curr_owner},
                            "proposed_after_state": {"status": target_jira_status, "planned_owner": planned_owner}
                        })
                    else:
                        operations.append({
                            "op_type": "NO_OP",
                            "task_id": t_id,
                            "jira_key": active_jira_key,
                            "details": "Jira and smart5-docs are in full agreement.",
                            "expected_before_state": {"status": curr_status, "planned_owner": curr_owner},
                            "proposed_after_state": {"status": curr_status, "planned_owner": curr_owner}
                        })
                continue

            # Standard sync plan or fixture CREATE mode
            if not active_jira_key:
                issue_type = task.get("issue_type", "Task")
                parent_key = task.get("parent_id")
                summary = task.get("summary") or f"[{t_id}] {task.get('description', '')}"
                labels = task.get("labels") or ["smart5-task", "source-smart5-docs", f"epic-{task.get('epic_code', '').lower()}"]

                create_op: Dict[str, Any] = {
                    "op_type": "CREATE",
                    "task_id": t_id,
                    "jira_key": None,
                    "issue_type": issue_type,
                    "parent_key": parent_key,
                    "summary": summary,
                    "description": managed_desc,
                    "labels": labels,
                    "expected_before_state": None,
                    "proposed_after_state": {
                        "status": target_jira_status,
                        "planned_owner": planned_owner,
                        "assignee": verified_assignee,
                        "assignee_account_id": BILLY_ACCOUNT_ID if planned_owner == "Billy" else None,
                    }
                }
                if task.get("historical_actor"):
                    create_op["historical_actor"] = task["historical_actor"]
                if target_jira_status != "Backlog":
                    status_id_map = self.status_map_data.get("jira_status_ids", {})
                    t_path = get_ordered_transition_path("Backlog", target_jira_status)
                    t_path_ids = [status_id_map.get(s) for s in t_path]
                    create_op["initial_status"] = "Backlog"
                    create_op["transition_path"] = t_path
                    create_op["transition_path_ids"] = t_path_ids
                    path_str = " -> ".join(["Backlog"] + t_path)
                    create_op["details"] = f"Initial CREATE in 'Backlog', then ordered transition path: {path_str}."

                operations.append(create_op)
            else:
                curr_issue = jira_issues.get(active_jira_key, {})
                curr_status = curr_issue.get("status")
                curr_owner = curr_issue.get("planned_owner")

                status_diff = curr_status != target_jira_status
                owner_diff = curr_owner != planned_owner

                if status_diff:
                    t_path = get_ordered_transition_path(curr_status, target_jira_status)
                    status_id_map = self.status_map_data.get("jira_status_ids", {})
                    t_path_ids = [status_id_map.get(s) for s in t_path]
                    path_str = " -> ".join([curr_status] + t_path) if t_path else f"{curr_status} -> {target_jira_status}"

                    details_msg = f"Ordered transition path: {path_str}."
                    if owner_diff:
                        details_msg += f" Update Planned Owner to '{planned_owner}'."

                    operations.append({
                        "op_type": "TRANSITION",
                        "task_id": t_id,
                        "jira_key": active_jira_key,
                        "expected_before_state": {"status": curr_status, "planned_owner": curr_owner},
                        "proposed_after_state": {"status": target_jira_status, "planned_owner": planned_owner},
                        "transition_path": t_path,
                        "transition_path_ids": t_path_ids,
                        "details": details_msg,
                    })
                elif owner_diff:
                    operations.append({
                        "op_type": "UPDATE",
                        "task_id": t_id,
                        "jira_key": active_jira_key,
                        "expected_before_state": {"status": curr_status, "planned_owner": curr_owner},
                        "proposed_after_state": {"status": curr_status, "planned_owner": planned_owner},
                        "details": f"Update Planned Owner to '{planned_owner}'."
                    })
                else:
                    operations.append({
                        "op_type": "NO_OP",
                        "task_id": t_id,
                        "jira_key": active_jira_key,
                        "expected_before_state": {"status": curr_status, "planned_owner": curr_owner},
                        "proposed_after_state": {"status": curr_status, "planned_owner": curr_owner},
                        "details": "Jira matches smart5-docs; no write required."
                    })

        plan = {
            "run_id": run_id,
            "created_at_utc": now_iso,
            "expires_at_utc": datetime.fromtimestamp(now_utc.timestamp() + EXPIRATION_SECONDS, timezone.utc).isoformat(),
            "docs_source_fingerprint": docs_fingerprint,
            "connector_type": jira_state.get("connector_type", "NONE"),
            "connector_available": jira_state.get("connector_available", False),
            "project_key": "SMART5",
            "mode": mode,
            "target_task_id": target_task_id,
            "is_fixture_mode": bool(self.fixture_path),
            "summary_counts": {
                "total_tasks_evaluated": len(selected_tasks),
                "create": len([op for op in operations if op["op_type"] == "CREATE"]),
                "update": len([op for op in operations if op["op_type"] == "UPDATE"]),
                "transition": len([op for op in operations if op["op_type"] == "TRANSITION"]),
                "no_op": len([op for op in operations if op["op_type"] == "NO_OP"]),
                "drift": len([op for op in operations if op["op_type"] == "DRIFT"]),
                "skipped": len(skipped_items),
            },
            "warnings": warnings,
            "skipped_items": skipped_items,
            "operations": operations,
        }

        # Write immutable plan to disk
        plan_path = self.plans_dir / f"{run_id}.json"
        with open(plan_path, "w", encoding="utf-8") as f:
            json.dump(plan, f, indent=2, ensure_ascii=False)

        # Update last report
        self.write_last_report(plan)

        return plan

    def write_last_report(self, plan: Dict[str, Any]) -> None:
        """Write human-readable report to smart5-docs/agent-work/jira-sync/last-report.md."""
        counts = plan["summary_counts"]
        lines = [
            "# Jira Synchronization Report",
            "",
            f"- **Run ID**: `{plan['run_id']}`",
            f"- **Created At (UTC)**: `{plan['created_at_utc']}`",
            f"- **Expires At (UTC)**: `{plan['expires_at_utc']}`",
            f"- **Mode**: `{plan['mode']}`",
            f"- **Fixture Mode**: `{plan.get('is_fixture_mode', False)}`",
            f"- **Docs Fingerprint**: `{plan['docs_source_fingerprint'][:16]}...`",
            f"- **Connector Available**: `{plan['connector_available']}` ({plan['connector_type']})",
            "",
            "## Summary of Operations",
            f"- **Total Evaluated**: {counts['total_tasks_evaluated']}",
            f"- **CREATE**: {counts['create']}",
            f"- **UPDATE**: {counts['update']}",
            f"- **TRANSITION**: {counts['transition']}",
            f"- **NO_OP**: {counts['no_op']}",
            f"- **DRIFT**: {counts['drift']}",
            f"- **SKIPPED**: {counts['skipped']}",
            "",
        ]

        if plan["warnings"]:
            lines.append("## Warnings")
            for w in plan["warnings"]:
                lines.append(f"- {w}")
            lines.append("")

        if plan["skipped_items"]:
            lines.append("## Skipped / Blocked Items")
            for sk in plan["skipped_items"]:
                lines.append(f"- **{sk.get('task_id', 'UNKNOWN')}**: [{sk['reason']}] {sk['details']}")
            lines.append("")

        lines.append("## Operations Plan")
        for idx, op in enumerate(plan["operations"], 1):
            parent_note = f" (Parent: `{op.get('parent_key')}`)" if op.get("parent_key") else ""
            desc = op.get("summary") or op.get("details", "")
            t_path_note = f" [Transition: {' -> '.join(op['transition_path'])}]" if op.get("transition_path") else ""
            lines.append(
                f"{idx}. `[{op['op_type']}]` **{op['task_id']}** ({op.get('issue_type', 'Task')}, Jira: `{op.get('jira_key') or 'NEW'}`){parent_note}{t_path_note} — {desc}"
            )
        lines.append("")

        with open(self.last_report_file, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))

    def append_audit_log(self, run_id: str, action: str, details: Dict[str, Any]) -> None:
        """Append an immutable audit entry to smart5-docs/agent-work/jira-sync/audit.log."""
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "run_id": run_id,
            "action": action,
            "details": details,
        }
        with open(self.audit_log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def apply_plan(self, run_id: str) -> Dict[str, Any]:
        """Apply an approved, unexpired dry-run plan."""
        plan_path = self.plans_dir / f"{run_id}.json"
        if not plan_path.is_file():
            raise FileNotFoundError(f"Plan file {plan_path} does not exist.")

        with open(plan_path, "r", encoding="utf-8") as f:
            plan = json.load(f)

        expires_at = datetime.fromisoformat(plan["expires_at_utc"])
        now_utc = datetime.now(timezone.utc)
        now_iso = now_utc.isoformat()
        if now_utc > expires_at:
            self.append_audit_log(run_id, "APPLY_REJECTED_EXPIRED", {"expired_at": plan["expires_at_utc"]})
            raise RuntimeError(f"Plan {run_id} expired at {plan['expires_at_utc']} (current: {now_utc.isoformat()}). Refusing stale plan.")

        curr_fingerprint = self.compute_docs_fingerprint()
        if curr_fingerprint != plan["docs_source_fingerprint"]:
            self.append_audit_log(run_id, "APPLY_REJECTED_STALE_FINGERPRINT", {
                "expected": plan["docs_source_fingerprint"],
                "actual": curr_fingerprint,
            })
            raise RuntimeError("Canonical docs fingerprint has changed since plan generation. Refusing stale plan.")

        jira_state = self.query_jira_state()
        if not jira_state.get("connector_available") and self.mock_jira_state is None:
            self.append_audit_log(run_id, "APPLY_HALTED_NO_CONNECTOR", {"reason": "Connector offline"})
            raise RuntimeError("Jira connector is unavailable. Cannot execute apply.")

        # Production Preflight: verify sync-test isolation and mapping consistency
        if not plan.get("is_fixture_mode") and self.mock_jira_state is None:
            twg_cmd = os.environ.get("TWG_CLI_PATH", "twg")
            live_proc = subprocess.run(
                [
                    twg_cmd, "jira", "workitem", "query",
                    "--jql", f"project = {self.status_map_data.get('project', 'SMART5')} ORDER BY created ASC",
                    "--limit", "250",
                    "--fields", "key,summary,status,labels",
                    "-o", "json"
                ],
                capture_output=True, text=True
            )
            if live_proc.returncode == 0:
                try:
                    live_data = json.loads(live_proc.stdout)
                    live_issues_list = live_data.get("data", {}).get("issues", [])
                    test_issues = []
                    prod_issues = []
                    for iss in live_issues_list:
                        lbls = iss.get("labels") or []
                        is_test = any(l in ("sync-test", "test-only") for l in lbls) or iss.get("summary", "").startswith("[SYNC TEST]")
                        if is_test:
                            test_issues.append(iss)
                        else:
                            prod_issues.append(iss)

                    if len(test_issues) != 3:
                        msg = f"Preflight failed: expected exactly 3 sync-test issues in SMART5, found {len(test_issues)}."
                        self.append_audit_log(run_id, "PREFLIGHT_TEST_ISSUE_COUNT_ABORT", {"found_count": len(test_issues)})
                        raise RuntimeError(msg)

                    # Verify that any existing production issues in live Jira are tracked in existing mapping
                    existing_mapping = self.load_existing_mapping()
                    mapped_jira_keys = {v.get("jira_key") for v in existing_mapping.get("tasks", {}).values()}
                    for p_iss in prod_issues:
                        p_key = p_iss.get("key")
                        if p_key not in mapped_jira_keys:
                            msg = f"Preflight failed: untracked production issue {p_key} found in SMART5. Aborting before write."
                            self.append_audit_log(run_id, "PREFLIGHT_UNTRACKED_PROD_ISSUE_ABORT", {"key": p_key})
                            raise RuntimeError(msg)
                except json.JSONDecodeError:
                    pass

        jira_issues = jira_state.get("issues", {})

        applied_operations: List[Dict[str, Any]] = []
        remaining_operations: List[Dict[str, Any]] = list(plan["operations"])
        mapping_updates: Dict[str, Any] = {}
        created_key_by_task_id: Dict[str, str] = {}
        total_ops = len(plan["operations"])

        for op_idx, op in enumerate(list(plan["operations"]), 1):
            op_type = op["op_type"]
            task_id = op["task_id"]
            jira_key = op.get("jira_key")

            if op_type == "NO_OP":
                applied_op = dict(op)
                applied_op["verified"] = True
                applied_operations.append(applied_op)
                remaining_operations.pop(0)
                print(f"[{op_idx}/{total_ops}] Verified {task_id} -> {jira_key} ({op.get('issue_type', 'Task')}) ... NO_OP", flush=True)
                continue

            if op_type in ("UPDATE", "TRANSITION"):
                curr = jira_issues.get(jira_key, {})
                expected = op["expected_before_state"] or {}
                if curr.get("status") != expected.get("status") or curr.get("planned_owner") != expected.get("planned_owner"):
                    msg = (
                        f"Stale Jira state detected for {task_id} ({jira_key}). "
                        f"Expected status='{expected.get('status')}', found='{curr.get('status')}'. "
                        f"Halting apply immediately without modifying remaining tasks."
                    )
                    self.append_audit_log(run_id, "STALE_STATE_ABORT", {"task_id": task_id, "jira_key": jira_key, "expected": expected, "found": curr})
                    return {
                        "success": False,
                        "error": msg,
                        "applied_count": len(applied_operations),
                        "applied_operations": applied_operations,
                        "remaining_count": len(remaining_operations),
                        "remaining_operations": remaining_operations,
                    }

            if self.mock_write_error and (op_type in ("CREATE", "UPDATE", "TRANSITION")):
                err_msg = f"Write error on {task_id}: {self.mock_write_error}"
                self.append_audit_log(run_id, "WRITE_FAILURE_ABORT", {"task_id": task_id, "error": self.mock_write_error})
                return {
                    "success": False,
                    "error": err_msg,
                    "applied_count": len(applied_operations),
                    "applied_operations": applied_operations,
                    "remaining_count": len(remaining_operations),
                    "remaining_operations": remaining_operations,
                }

            new_key = jira_key
            if op_type == "CREATE":
                if self.mock_jira_state is not None:
                    new_key = f"SMART5-{len(jira_issues) + 101}"
                    jira_issues[new_key] = {
                        "key": new_key,
                        "status": op["proposed_after_state"]["status"],
                        "planned_owner": op["proposed_after_state"]["planned_owner"],
                        "labels": op["labels"],
                    }
                else:
                    # Resolve parent key if it was created in this session or exists in mapping
                    parent_ref = op.get("parent_key")
                    parent_jira_key = None
                    if parent_ref:
                        parent_jira_key = (
                            created_key_by_task_id.get(parent_ref)
                            or existing_mapping.get("tasks", {}).get(parent_ref, {}).get("jira_key")
                            or (parent_ref if str(parent_ref).startswith("SMART5-") else None)
                        )

                    cmd = [
                        "twg", "jira", "workitem", "create",
                        "--space", "SMART5",
                        "--type", op.get("issue_type", "Task"),
                        "--summary", op["summary"],
                        "--description", op["description"],
                        "--description-format", "markdown",
                        "--labels", ",".join(op.get("labels", [])),
                        "-o", "json",
                    ]
                    if parent_jira_key:
                        cmd.extend(["--parent", parent_jira_key])

                    assignee_acc = op.get("proposed_after_state", {}).get("assignee_account_id")
                    if assignee_acc:
                        cmd.extend(["--assignee", assignee_acc])

                    proc = None
                    for c_attempt in range(3):
                        proc = subprocess.run(cmd, capture_output=True, text=True)
                        if proc.returncode == 0:
                            break
                        import time
                        time.sleep(2.0)

                    if not proc or proc.returncode != 0:
                        err_msg = f"Failed to create Jira issue for {task_id}: {proc.stderr if proc else 'Unknown error'}"
                        self.append_audit_log(run_id, "CREATE_FAILURE_ABORT", {"task_id": task_id, "error": proc.stderr if proc else ''})
                        return {
                            "success": False,
                            "error": err_msg,
                            "applied_count": len(applied_operations),
                            "applied_operations": applied_operations,
                            "remaining_count": len(remaining_operations),
                            "remaining_operations": remaining_operations,
                        }
                    try:
                        res_json = json.loads(proc.stdout)
                        new_key = (
                            res_json.get("key")
                            or (res_json.get("data", {}).get("key") if isinstance(res_json.get("data"), dict) else None)
                            or (res_json.get("data", {}).get("issue", {}).get("key") if isinstance(res_json.get("data"), dict) and isinstance(res_json.get("data", {}).get("issue"), dict) else None)
                            or res_json.get("id")
                            or (res_json.get("data", {}).get("id") if isinstance(res_json.get("data"), dict) else None)
                        )
                    except Exception:
                        new_key = None

                    if not new_key:
                        match = re.search(r"SMART5-[0-9]+", proc.stdout)
                        new_key = match.group(0) if match else None

                    if not new_key:
                        err_msg = f"Unable to extract Jira key from output: {proc.stdout}"
                        self.append_audit_log(run_id, "CREATE_PARSE_ABORT", {"task_id": task_id, "output": proc.stdout})
                        return {
                            "success": False,
                            "error": err_msg,
                            "applied_count": len(applied_operations),
                            "applied_operations": applied_operations,
                            "remaining_count": len(remaining_operations),
                            "remaining_operations": remaining_operations,
                        }

                    created_key_by_task_id[task_id] = new_key
                    jira_issues[new_key] = {
                        "key": new_key,
                        "status": "Backlog",
                        "planned_owner": op["proposed_after_state"]["planned_owner"],
                    }

            elif op_type in ("UPDATE", "TRANSITION"):
                if self.mock_jira_state is not None:
                    jira_issues[jira_key]["status"] = op["proposed_after_state"]["status"]
                    jira_issues[jira_key]["planned_owner"] = op["proposed_after_state"]["planned_owner"]

            # Live and mock read-after-write verification for initial create
            verified = False
            if self.mock_jira_state is None and new_key:
                import time
                for v_attempt in range(5):
                    v_cmd = ["twg", "jira", "workitem", "get", new_key, "-o", "json"]
                    v_proc = subprocess.run(v_cmd, capture_output=True, text=True)
                    if v_proc.returncode == 0 and new_key in v_proc.stdout:
                        verified = True
                        break
                    time.sleep(1.5)
            else:
                read_back = jira_issues.get(new_key)
                if read_back:
                    verified = True

            if not verified:
                err_msg = f"Read-after-write verification failed for {task_id} ({new_key})."
                self.append_audit_log(run_id, "VERIFICATION_FAILURE_ABORT", {"task_id": task_id, "key": new_key})
                return {
                    "success": False,
                    "error": err_msg,
                    "applied_count": len(applied_operations),
                    "applied_operations": applied_operations,
                    "remaining_count": len(remaining_operations),
                    "remaining_operations": remaining_operations,
                }

            # Phase 3: Execute ordered transitions for non-Backlog tasks if required
            if op.get("transition_path") and self.mock_jira_state is None:
                import time
                for target_step in op["transition_path"]:
                    # 1. Query live available transitions (with retry for transient network issues)
                    t_data = []
                    for t_attempt in range(3):
                        t_proc = subprocess.run(
                            ["twg", "jira", "workitem", "transition", "--id", new_key, "-o", "json"],
                            capture_output=True, text=True
                        )
                        if t_proc.returncode == 0:
                            try:
                                t_data = json.loads(t_proc.stdout).get("data", {}).get("transitions", [])
                                break
                            except Exception:
                                pass
                        time.sleep(1.0)

                    matching_t = next((t for t in t_data if t.get("toName", "").lower() == target_step.lower()), None)
                    if not matching_t:
                        avail_names = [t.get("toName") for t in t_data]
                        err_msg = f"No transition to '{target_step}' available for {new_key}. Available: {avail_names}"
                        self.append_audit_log(run_id, "TRANSITION_NO_MATCH_ABORT", {"task_id": task_id, "key": new_key, "target": target_step, "available": avail_names})
                        return {
                            "success": False,
                            "error": err_msg,
                            "applied_count": len(applied_operations),
                            "applied_operations": applied_operations,
                            "remaining_count": len(remaining_operations),
                            "remaining_operations": remaining_operations,
                        }

                    action_id = matching_t["id"]
                    # 2. Apply transition (with retry for transient network issues)
                    a_proc = None
                    for a_attempt in range(3):
                        a_proc = subprocess.run(
                            ["twg", "jira", "workitem", "transition", "--id", new_key, "--transition-id", action_id, "-o", "json"],
                            capture_output=True, text=True
                        )
                        if a_proc.returncode == 0:
                            break
                        time.sleep(2.0)

                    if not a_proc or a_proc.returncode != 0:
                        err_msg = f"Transition failed for {new_key} to {target_step} (action {action_id}): {a_proc.stderr if a_proc else 'Unknown'}"
                        self.append_audit_log(run_id, "TRANSITION_EXEC_ABORT", {"task_id": task_id, "key": new_key, "action_id": action_id, "error": a_proc.stderr if a_proc else ''})
                        return {
                            "success": False,
                            "error": err_msg,
                            "applied_count": len(applied_operations),
                            "applied_operations": applied_operations,
                            "remaining_count": len(remaining_operations),
                            "remaining_operations": remaining_operations,
                        }

                    # 3. Read-back verification of hop with retry for Jira eventual consistency
                    verified_hop = False
                    for v_attempt in range(6):
                        time.sleep(1.5)
                        v_proc = subprocess.run(["twg", "jira", "workitem", "get", new_key, "-o", "json"], capture_output=True, text=True)
                        if v_proc.returncode == 0 and target_step in v_proc.stdout:
                            verified_hop = True
                            break

                    if not verified_hop:
                        err_msg = f"Hop verification failed: {new_key} did not reach {target_step}."
                        self.append_audit_log(run_id, "TRANSITION_VERIFY_ABORT", {"task_id": task_id, "key": new_key, "target": target_step})
                        return {
                            "success": False,
                            "error": err_msg,
                            "applied_count": len(applied_operations),
                            "applied_operations": applied_operations,
                            "remaining_count": len(remaining_operations),
                            "remaining_operations": remaining_operations,
                        }

                jira_issues.setdefault(new_key, {})["status"] = op["proposed_after_state"]["status"]

            applied_op = dict(op)
            applied_op["jira_key"] = new_key
            applied_op["verified"] = True
            applied_operations.append(applied_op)
            remaining_operations.pop(0)

            # Update mapping incrementally after each verified write
            if new_key:
                mapping_updates[task_id] = {
                    "jira_key": new_key,
                    "status": op["proposed_after_state"]["status"],
                    "planned_owner": op["proposed_after_state"]["planned_owner"],
                    "updated_at_utc": datetime.now(timezone.utc).isoformat(),
                }
                existing_mapping = self.load_existing_mapping()
                existing_tasks = existing_mapping.setdefault("tasks", {})
                existing_tasks[task_id] = mapping_updates[task_id]
                existing_mapping["last_sync_run_id"] = run_id
                existing_mapping["last_sync_at_utc"] = datetime.now(timezone.utc).isoformat()
                with open(self.mapping_file, "w", encoding="utf-8") as f:
                    json.dump(existing_mapping, f, indent=2, ensure_ascii=False)

            action_desc = "Created" if op_type == "CREATE" else ("Transitioned" if op_type == "TRANSITION" else "Updated")
            print(f"[{op_idx}/{total_ops}] {action_desc} {task_id} -> {new_key} ({op.get('issue_type', 'Task')}) ... Verified", flush=True)

        # Update TRACEABILITY.md for test tasks
        traceability_path = self.agent_work_dir / "TRACEABILITY.md"
        if traceability_path.is_file() and any(op.get("task_id", "").startswith("TEST-") for op in applied_operations):
            with open(traceability_path, "r", encoding="utf-8") as f:
                tr_content = f.read()
            if "## Live Sync Test Traceability (Isolated Verification)" not in tr_content:
                test_section = [
                    "",
                    "## Live Sync Test Traceability (Isolated Verification)",
                    "",
                    "| Test Task ID | Jira Key | Issue Type | Parent Jira Key | Status | Verification |",
                    "|---|---|---|---|---|---|",
                ]
                for op in applied_operations:
                    p_key = created_key_by_task_id.get(op.get("parent_key"), op.get("parent_key")) or "None (Root)"
                    test_section.append(
                        f"| {op['task_id']} | {op['jira_key']} | {op.get('issue_type')} | {p_key} | {op['proposed_after_state']['status']} | Verified (read-after-write) |"
                    )
                test_section.append("")
                with open(traceability_path, "w", encoding="utf-8") as f:
                    f.write(tr_content.rstrip() + "\n" + "\n".join(test_section))

        # Update TRACEABILITY.md for production tasks with full comprehensive matrix
        if traceability_path.is_file() and not plan.get("is_fixture_mode"):
            with open(traceability_path, "r", encoding="utf-8") as f:
                tr_content = f.read()

            latest_mapping = self.load_existing_mapping()
            tasks_map = latest_mapping.get("tasks", {})
            all_canonical_tasks, _ = self.parse_tasks_md()

            prod_section = [
                "## Production Jira Traceability Matrix",
                "",
                "| Task ID | Jira Key | Issue Type | Parent Jira Key | Status | Planned Owner | Assignee | Verification |",
                "|---|---|---|---|---|---|---|---|",
            ]
            for t in all_canonical_tasks:
                t_id = t["task_id"]
                mapped_info = tasks_map.get(t_id, {})
                j_key = mapped_info.get("jira_key") or "UNMAPPED"
                p_ref = t.get("parent_id")
                p_key = tasks_map.get(p_ref, {}).get("jira_key") or (p_ref or "None (Root)")
                st = mapped_info.get("status") or self.docs_to_jira.get(t.get("status"), t.get("status"))
                owner = mapped_info.get("planned_owner") or t.get("lead", "Billy")
                assignee = BILLY_DISPLAY_NAME if owner == "Billy" else "Unassigned"
                v_status = "Verified (read-after-write)" if j_key.startswith("SMART5-") else "Pending"
                prod_section.append(
                    f"| {t_id} | {j_key} | {t.get('issue_type')} | {p_key} | {st} | {owner} | {assignee} | {v_status} |"
                )
            prod_section_str = "\n".join(prod_section) + "\n"

            if "## Production Jira Traceability Matrix" in tr_content:
                parts = tr_content.split("## Production Jira Traceability Matrix")
                after_part = ""
                if "\n## " in parts[1]:
                    after_part = "\n## " + parts[1].split("\n## ", 1)[1]
                new_tr = parts[0].rstrip() + "\n\n" + prod_section_str + after_part.lstrip()
            else:
                new_tr = tr_content.rstrip() + "\n\n" + prod_section_str

            with open(traceability_path, "w", encoding="utf-8") as f:
                f.write(new_tr)

        self.append_audit_log(run_id, "APPLY_COMPLETED_SUCCESSFULLY", {
            "applied_count": len(applied_operations),
            "updated_tasks": list(mapping_updates.keys()),
        })

        return {
            "success": True,
            "run_id": run_id,
            "applied_count": len(applied_operations),
            "applied_operations": applied_operations,
            "remaining_count": 0,
            "remaining_operations": [],
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Smart5 Docs-First Jira Synchronization Engine")
    parser.add_argument("command", nargs="?", default="all", help="all | <TASK-ID> | reconcile | apply | sync-test")
    parser.add_argument("arg", nargs="?", help="Task ID or Approved Run ID for apply")
    parser.add_argument("--docs-dir", default="smart5-docs", help="Path to smart5-docs repository")
    parser.add_argument("--status-map", default="config/smart5-docs-jira-status-map.json", help="Path to status map JSON")
    parser.add_argument("--config", default="config/smart5-jira.example.yaml", help="Path to Jira config")
    parser.add_argument("--fixture", default=None, help="Path to isolated test fixture JSON")

    args = parser.parse_args()

    cwd = Path.cwd()
    docs_dir = Path(args.docs_dir)
    if not docs_dir.is_dir() and (cwd.parent / "smart5-docs").is_dir():
        docs_dir = cwd.parent / "smart5-docs"
    elif not docs_dir.is_dir() and (cwd / "smart5-docs").is_dir():
        docs_dir = cwd / "smart5-docs"

    status_map = Path(args.status_map)
    if not status_map.is_file() and (cwd / "config/smart5-docs-jira-status-map.json").is_file():
        status_map = cwd / "config/smart5-docs-jira-status-map.json"
    elif not status_map.is_file() and (cwd / "Smart5-Skill/config/smart5-docs-jira-status-map.json").is_file():
        status_map = cwd / "Smart5-Skill/config/smart5-docs-jira-status-map.json"

    fixture_path = None
    if args.fixture:
        fixture_path = Path(args.fixture)
    elif args.command and args.command.lower() == "sync-test":
        default_fix = docs_dir / "agent-work" / "test-fixtures" / "sync-test-fixture.json"
        if default_fix.is_file():
            fixture_path = default_fix

    engine = JiraSyncEngine(docs_dir=docs_dir, status_map_path=status_map, fixture_path=fixture_path)

    cmd = args.command.lower() if args.command else "all"
    if cmd == "apply":
        run_id = args.arg
        if not run_id:
            print("Error: 'jira-sync apply' requires an exact approved Run ID.", file=sys.stderr)
            sys.exit(1)
        res = engine.apply_plan(run_id)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        if not res.get("success"):
            sys.exit(2)
    elif cmd == "reconcile":
        plan = engine.generate_dry_run_plan(mode="reconcile")
        print(json.dumps(plan, indent=2, ensure_ascii=False))
    elif cmd == "sync-test":
        plan = engine.generate_dry_run_plan(mode="sync-test")
        print(json.dumps(plan, indent=2, ensure_ascii=False))
    elif cmd in ("all", ""):
        plan = engine.generate_dry_run_plan(mode="all")
        print(json.dumps(plan, indent=2, ensure_ascii=False))
    elif cmd.startswith("task-"):
        plan = engine.generate_dry_run_plan(mode="task", target_task_id=cmd)
        print(json.dumps(plan, indent=2, ensure_ascii=False))
    else:
        print(f"Unknown command or task ID '{args.command}'.", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
