"""Tests for context_pack.py (TASK-E00-013, Task 8).

The pack replaces reading whole ledger files (TASKS.md 89 KB, DECISIONS.md 76 KB) and the 70 KB
KNOWLEDGE_MAP.json with the slices a task needs, inside a byte budget, and says what it left out.
"""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
PICK_SCRIPTS = REPO_ROOT / "core-skills" / "pick-task" / "scripts"
sys.path.insert(0, str(PICK_SCRIPTS))

import context_pack as cp  # noqa: E402

HEADER = (
    "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | "
    "Branch | Audit Status | Test evidence | Updated | Chi tiết & Đầu ra (VI) |\n"
    "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
)


def row(task, repo="Backend", desc="Does a thing", depends="None", spec="SPEC-E01", status="📥 BACKLOG", vi="**Làm:** việc"):
    return f"| {task} | {repo} | {desc} | {depends} | {spec} | B | {status} | Billy | billy | — | — | — | — | 2026-11-25 | {vi} |\n"


TASKS = (
    "# TASKS\n\n"
    "## E01 — Authentication and session\n\n" + HEADER
    + row("TASK-E01-001", repo="Primary repo", desc="SPEC-E01", spec="SPEC-E01", status="✅ DONE")
    + row("TASK-E01-002", desc="User models", status="✅ DONE")
    + row("TASK-E01-003", desc="Import service", depends="E01-002")
    + "\n## E02 — Organizations and RBAC\n\n" + HEADER
    + row("TASK-E02-001", repo="Primary repo", desc="SPEC-E02", spec="SPEC-E02", status="✅ DONE")
    + row("TASK-E02-002", desc="Role models", depends="SPEC-E02", spec="SPEC-E02")
    + row("TASK-E02-003", desc="Policy layer", depends="TASK-E02-002, TASK-E01-002", spec="SPEC-E02")
    + row("TASK-E02-004", desc="Role admin", depends="TASK-E02-003 (Gate C PASS)", spec="SPEC-E02")
    + row("TASK-E02-005", repo="Tooling (Billy-Skill)", desc="A tooling task", spec="—")
)

DECISIONS = (
    "# DECISIONS\n\n"
    "### DEC-AW-001 — State file location\n- **Decision**: unrelated.\n\n"
    "### DEC-AW-008 — Approval of SPEC-E02 (Gate A)\n- **Decision**: APPROVED `spec_content_sha256: " + "1" * 64 + "`.\n\n"
    "### DEC-AW-016 — Approval of Implementation Plan TASK-E02-003 (Gate B)\n- plan for TASK-E02-003.\n\n"
    "### DEC-AW-017 — Something about TASK-E02-004\n- **Affected**: TASK-E02-004.\n\n"
    "### DEC-AW-018 — Dependency decision for TASK-E02-002\n- dependency of the task.\n\n"
    "### DEC-AW-019 — Unrelated E09 decision\n- nothing here.\n"
)

QUESTIONS = (
    "# QUESTIONS\n\n## Bootstrap questions\n\n"
    "### Q-001 — Role expiry\n- **Status**: OPEN, **Blocking**: no\n- **Context**: about TASK-E02-004 expiry.\n\n"
    "### Q-002 — Blocking one\n- **Status**: OPEN, **Blocking**: yes (TASK-E02-004)\n- **Context**: needs an answer.\n\n"
    "### Q-003 — Unrelated\n- **Status**: OPEN\n- **Context**: E09 only.\n"
)

HANDOFF = (
    "# HANDOFF\n"
    "## 2026-11-25 — Newest note about something else\n- body new\n"
    "## 2026-11-24 — Checkpoint for TASK-E02-004\n- body about TASK-E02-004\n"
    "## 2026-11-23 — Older note\n- body old\n"
)

SPEC = (
    "# SPEC-E02 — Organizations and RBAC\n\n"
    "## 1. Problem\ntext\n\n## 2. Scope\ntext\n\n"
    "## 5. Acceptance criteria\n- AC-E02-001: first\n- AC-E02-002: second\n"
    "- **AC-E02-003**: third\n\n## 6. Tests\ntext\n"
)


def kb_map() -> dict:
    def entry(kb_id, path, **extra):
        item = {"kb_id": kb_id, "path": path, "status": "approved", "last_reviewed_at": "2026-11-21", "review_due_at": "2027-02-14", "default_retrieval": True}
        item.update(extra)
        return item

    return {
        "schema_version": "1.0.0",
        "core_pack": ["START_HERE.md", "SOURCE_OF_TRUTH.md", "GLOSSARY.md", "core/PROJECT_OVERVIEW.md", "core/TEAM_AND_OWNERSHIP.md", "core/ENGINEERING_PRINCIPLES.md", "core/SECURITY_AND_PRIVACY.md", "core/AGENT_OPERATING_MODEL.md"],
        "task_type_routes": {
            "backend": {"required_domains": ["domains/architecture/DOMAIN_PACK.md", "domains/backend/DOMAIN_PACK.md"], "optional_reading": ["domains/security/DOMAIN_PACK.md"], "quality_gates": ["uv run pytest"]},
            "security": {"required_domains": ["domains/security/DOMAIN_PACK.md"], "optional_reading": [], "quality_gates": []},
            "operations": {"required_domains": ["domains/operations/DOMAIN_PACK.md"], "optional_reading": [], "quality_gates": []},
        },
        "repository_routes": {"acme-backend": ["domains/architecture/DOMAIN_PACK.md", "domains/backend/DOMAIN_PACK.md"], "Billy-Skill": ["domains/operations/DOMAIN_PACK.md"], "acme-docs": ["domains/product/DOMAIN_PACK.md"]},
        "entries": [
            entry("KB-CORE-000", "START_HERE.md"),
            entry("KB-CORE-001", "SOURCE_OF_TRUTH.md"),
            entry("KB-CORE-002", "GLOSSARY.md"),
            entry("KB-CORE-003", "core/PROJECT_OVERVIEW.md"),
            entry("KB-CORE-006", "core/TEAM_AND_OWNERSHIP.md"),
            entry("KB-CORE-007", "core/ENGINEERING_PRINCIPLES.md"),
            entry("KB-CORE-008", "core/SECURITY_AND_PRIVACY.md"),
            entry("KB-CORE-009", "core/AGENT_OPERATING_MODEL.md"),
            entry("KB-ARCH-001", "domains/architecture/DOMAIN_PACK.md"),
            entry("KB-BE-001", "domains/backend/DOMAIN_PACK.md"),
            entry("KB-SEC-001", "domains/security/DOMAIN_PACK.md", review_due_at="2026-01-01"),
            entry("KB-OPS-001", "domains/operations/DOMAIN_PACK.md"),
            entry("KB-PROD-001", "domains/product/DOMAIN_PACK.md", status="draft"),
        ],
    }


class PackFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ws = Path(self.tmp.name)
        (self.ws / ".agent").mkdir()
        (self.ws / ".agent" / "team.yaml").write_text(
            "project_name: Acme\n"
            "project_slug: acme\n"
            "topology: multi-repo\n"
            "docs_root: acme-docs\n"
            "kb_root: acme-kb\n"
            "repositories:\n"
            "  - name: acme-docs\n    path: acme-docs\n    role: docs\n"
            "  - name: acme-kb\n    path: acme-kb\n    role: kb\n"
            "  - name: acme-backend\n    path: acme-backend\n    role: backend\n"
            "  - name: Billy-Skill\n    path: Billy-Skill\n    role: tooling\n",
            encoding="utf-8",
        )
        self.docs = self.ws / "acme-docs"
        (self.docs / "agent-work").mkdir(parents=True)
        (self.docs / "specs").mkdir()
        (self.docs / "agent-work" / "TASKS.md").write_text(TASKS, encoding="utf-8")
        (self.docs / "agent-work" / "DECISIONS.md").write_text(DECISIONS, encoding="utf-8")
        (self.docs / "agent-work" / "QUESTIONS.md").write_text(QUESTIONS, encoding="utf-8")
        (self.docs / "agent-work" / "HANDOFF.md").write_text(HANDOFF, encoding="utf-8")
        (self.docs / "specs" / "SPEC-E02.md").write_text(SPEC, encoding="utf-8")
        (self.ws / "acme-kb").mkdir()
        (self.ws / "acme-kb" / "KNOWLEDGE_MAP.json").write_text(json.dumps(kb_map()), encoding="utf-8")

    def pack(self, task="TASK-E02-004", **kwargs):
        return cp.build_pack(self.ws, task, **kwargs)


class TestTaskAndDependencies(PackFixture):
    def test_the_task_row_is_included_with_its_vietnamese_details(self):
        text = self.pack().markdown
        self.assertIn("TASK-E02-004", text)
        self.assertIn("Role admin", text)
        self.assertIn("**Làm:** việc", text)

    def test_dependencies_are_resolved_to_their_rows_and_status(self):
        pack = self.pack()
        self.assertEqual(pack.dependencies, ["TASK-E02-003"])
        self.assertIn("TASK-E02-003", pack.markdown)
        self.assertIn("Policy layer", pack.markdown)

    def test_several_dependency_ids_in_one_cell_all_resolve(self):
        pack = self.pack("TASK-E02-003")
        self.assertEqual(sorted(pack.dependencies), ["TASK-E01-002", "TASK-E02-002"])
        self.assertIn("User models", pack.markdown)
        self.assertIn("Role models", pack.markdown)

    def test_free_text_dependencies_name_no_task(self):
        self.assertEqual(self.pack("TASK-E02-002").dependencies, [])

    def test_dependency_status_is_shown_so_blockers_are_visible(self):
        text = self.pack("TASK-E02-003").markdown
        self.assertIn("DONE", text)
        self.assertIn("BACKLOG", text)

    def test_unknown_task_raises_a_clear_error(self):
        with self.assertRaises(cp.PackError) as caught:
            self.pack("TASK-E99-999")
        self.assertIn("TASK-E99-999", str(caught.exception))

    def test_missing_ledger_raises_a_clear_error(self):
        (self.docs / "agent-work" / "TASKS.md").unlink()
        with self.assertRaises(cp.PackError):
            self.pack()


class TestEpicList(PackFixture):
    def test_the_epic_section_lists_every_task_as_one_line_and_other_epics_are_absent(self):
        text = self.pack().markdown
        for task in ["TASK-E02-001", "TASK-E02-002", "TASK-E02-005"]:
            self.assertIn(task, text)
        self.assertNotIn("TASK-E01-003", text)
        self.assertNotIn("Import service", text)

    def test_epic_lines_are_one_line_each_without_the_vietnamese_column(self):
        section = self.pack().markdown.split("## Epic E02", 1)[1].split("\n## ", 1)[0]
        lines = [line for line in section.splitlines() if line.startswith("- `TASK-")]
        self.assertEqual(len(lines), 5)
        self.assertNotIn("**Làm:**", section)


class TestSelectingEntries(PackFixture):
    def decisions_in(self, pack) -> list[str]:
        return [e for e in pack.included_decisions]

    def test_entries_naming_the_task_come_first_then_dependencies_then_the_spec(self):
        pack = self.pack("TASK-E02-004")
        self.assertEqual(self.decisions_in(pack)[:3], ["DEC-AW-017", "DEC-AW-016", "DEC-AW-008"])

    def test_a_decision_about_a_dependency_is_included(self):
        self.assertIn("DEC-AW-016", self.decisions_in(self.pack("TASK-E02-004")))
        self.assertIn("DEC-AW-018", self.decisions_in(self.pack("TASK-E02-003")))

    def test_unrelated_decisions_are_not_included(self):
        included = self.decisions_in(self.pack("TASK-E02-004"))
        self.assertNotIn("DEC-AW-001", included)
        self.assertNotIn("DEC-AW-019", included)

    def test_questions_naming_the_task_are_included_and_blocking_ones_are_flagged(self):
        pack = self.pack("TASK-E02-004")
        self.assertEqual(pack.included_questions, ["Q-001", "Q-002"])
        self.assertIn("BLOCKING", pack.markdown)
        self.assertNotIn("Q-003", pack.included_questions)

    def test_handoff_includes_the_newest_entry_and_those_naming_the_task(self):
        pack = self.pack("TASK-E02-004")
        self.assertIn("Newest note about something else", pack.markdown)
        self.assertIn("Checkpoint for TASK-E02-004", pack.markdown)
        self.assertNotIn("Older note", pack.markdown)

    def test_missing_optional_files_do_not_fail_the_pack(self):
        for name in ("QUESTIONS.md", "HANDOFF.md", "DECISIONS.md"):
            (self.docs / "agent-work" / name).unlink()
        pack = self.pack()
        self.assertIn("TASK-E02-004", pack.markdown)
        self.assertEqual(pack.included_decisions, [])
        self.assertIn("not found", pack.markdown)


class TestSpec(PackFixture):
    def test_spec_outline_and_acceptance_criteria_are_listed_with_binding_status(self):
        text = self.pack().markdown
        self.assertIn("SPEC-E02", text)
        self.assertIn("## 1. Problem", text)
        self.assertIn("AC-E02-001", text)
        self.assertIn("AC-E02-003", text)

    def test_binding_status_is_changed_when_the_digest_differs_from_the_recorded_one(self):
        self.assertIn("CHANGED_AFTER_APPROVAL", self.pack().markdown)

    def test_binding_status_is_bound_when_the_digest_matches(self):
        import hashlib

        digest = hashlib.sha256((self.docs / "specs" / "SPEC-E02.md").read_bytes()).hexdigest()
        (self.docs / "agent-work" / "DECISIONS.md").write_text(
            DECISIONS.replace("1" * 64, digest), encoding="utf-8"
        )
        self.assertIn("BOUND (DEC-AW-008)", self.pack().markdown)

    def test_task_without_a_spec_says_so(self):
        self.assertIn("names no SPEC", self.pack("TASK-E02-005").markdown)

    def test_named_spec_file_missing_is_reported(self):
        (self.docs / "specs" / "SPEC-E02.md").unlink()
        self.assertIn("SPEC file missing", self.pack().markdown)


class TestKnowledgeBase(PackFixture):
    def test_core_pack_is_listed_with_ids_and_status(self):
        text = self.pack().markdown
        for kb_id in ["KB-CORE-000", "KB-CORE-009"]:
            self.assertIn(kb_id, text)
        self.assertIn("core/AGENT_OPERATING_MODEL.md", text)

    def test_repository_and_task_type_routes_add_domain_packs(self):
        pack = self.pack("TASK-E02-004")
        self.assertIn("domains/backend/DOMAIN_PACK.md", pack.kb_files)
        self.assertIn("domains/architecture/DOMAIN_PACK.md", pack.kb_files)

    def test_tooling_task_routes_to_the_operations_pack(self):
        self.assertIn("domains/operations/DOMAIN_PACK.md", self.pack("TASK-E02-005").kb_files)

    def test_overdue_and_non_approved_entries_are_flagged_stale(self):
        security = cp.build_pack(self.ws, "TASK-E02-004", today="2026-11-25", extra_domains=["security"]).markdown
        self.assertRegex(security, r"KB-SEC-001.*STALE")
        product = self.pack("TASK-E02-001").markdown
        self.assertRegex(product, r"KB-PROD-001.*STALE")

    def test_up_to_date_entries_are_not_flagged(self):
        line = next(l for l in self.pack().markdown.splitlines() if "KB-CORE-000" in l)
        self.assertNotIn("STALE", line)

    def test_the_knowledge_map_itself_is_never_copied_into_the_pack(self):
        text = self.pack().markdown
        self.assertNotIn("task_type_routes", text)
        self.assertNotIn("schema_version", text)

    def test_missing_map_is_reported_without_failing(self):
        (self.ws / "acme-kb" / "KNOWLEDGE_MAP.json").unlink()
        self.assertIn("KNOWLEDGE_MAP.json not found", self.pack().markdown)


class TestReceipt(PackFixture):
    def test_receipt_is_prefilled_with_the_real_sources(self):
        receipt = self.pack("TASK-E02-004").receipt
        self.assertTrue(receipt.startswith("KB_READ_RECEIPT"))
        self.assertIn("Task: TASK-E02-004", receipt)
        self.assertIn("START_HERE.md", receipt)
        self.assertIn("domains/backend/DOMAIN_PACK.md", receipt)
        self.assertIn("SPEC-E02", receipt)
        self.assertIn("DEC-AW-017", receipt)
        self.assertIn("Decision:", receipt)

    def test_receipt_flags_stale_knowledge_and_blocking_questions_instead_of_saying_proceed(self):
        receipt = self.pack("TASK-E02-004").receipt
        self.assertIn("Q-002", receipt)
        self.assertIn("ASK_USER", receipt)

    def test_a_spec_approved_after_digest_binding_without_a_digest_is_a_conflict(self):
        late = DECISIONS.replace(
            "### DEC-AW-008 — Approval of SPEC-E02 (Gate A)\n- **Decision**: APPROVED `spec_content_sha256: " + "1" * 64 + "`.",
            "### DEC-AW-008 — Approval of SPEC-E02 (Gate A)\n- **Decision**: APPROVED as written.",
        )
        (self.docs / "agent-work" / "DECISIONS.md").write_text(late, encoding="utf-8")
        receipt = self.pack("TASK-E02-004").receipt
        self.assertIn("UNBOUND_AFTER_BINDING", receipt)
        self.assertIn("ASK_USER", receipt)

    def test_a_gate_a_task_that_writes_the_spec_is_not_blocked_by_the_missing_spec(self):
        (self.docs / "specs" / "SPEC-E02.md").unlink()
        tasks = (self.docs / "agent-work" / "TASKS.md").read_text(encoding="utf-8")
        tasks = tasks.replace("| TASK-E02-001 | Primary repo | SPEC-E02 | None | SPEC-E02 | B |", "| TASK-E02-001 | Primary repo | SPEC-E02 | None | SPEC-E02 | A |")
        (self.docs / "agent-work" / "TASKS.md").write_text(tasks, encoding="utf-8")
        (self.docs / "agent-work" / "QUESTIONS.md").write_text("# Q\n", encoding="utf-8")
        receipt = self.pack("TASK-E02-001").receipt
        self.assertNotIn("SPEC-E02 file is missing", receipt)
        self.assertNotIn("NOT_APPROVED", receipt)
        # the only remaining conflict is the draft KB-PROD-001 entry of this fixture, not the SPEC
        self.assertIn("stale KB: KB-PROD-001", receipt)

    def test_a_gate_a_cell_with_a_parenthetical_still_writes_the_spec(self):
        (self.docs / "specs" / "SPEC-E02.md").unlink()
        tasks = (self.docs / "agent-work" / "TASKS.md").read_text(encoding="utf-8")
        tasks = tasks.replace("| TASK-E02-001 | Primary repo | SPEC-E02 | None | SPEC-E02 | B |", "| TASK-E02-001 | Primary repo | SPEC-E02 | None | SPEC-E02 | A (owner approval) |")
        (self.docs / "agent-work" / "TASKS.md").write_text(tasks, encoding="utf-8")
        self.assertNotIn("SPEC-E02 file is missing", self.pack("TASK-E02-001").receipt)

    def test_an_a_ext_task_that_only_reads_the_spec_still_needs_it(self):
        (self.docs / "specs" / "SPEC-E02.md").unlink()
        tasks = (self.docs / "agent-work" / "TASKS.md").read_text(encoding="utf-8")
        tasks = tasks.replace("| TASK-E02-001 | Primary repo | SPEC-E02 | None | SPEC-E02 | B |", "| TASK-E02-001 | Primary repo | SPEC-E02 | None | SPEC-E02 | A-ext (security review) |")
        (self.docs / "agent-work" / "TASKS.md").write_text(tasks, encoding="utf-8")
        receipt = self.pack("TASK-E02-001").receipt
        self.assertIn("SPEC-E02 file is missing", receipt)
        self.assertIn("Decision: ASK_USER", receipt)

    def test_receipt_proceeds_when_nothing_is_blocking_or_stale(self):
        (self.docs / "agent-work" / "QUESTIONS.md").write_text("# Q\n", encoding="utf-8")
        (self.docs / "agent-work" / "DECISIONS.md").write_text(DECISIONS.replace("1" * 64, "1" * 64), encoding="utf-8")
        receipt = self.pack("TASK-E02-005").receipt
        self.assertIn("Decision: PROCEED", receipt)

    def test_an_omitted_blocking_question_still_stops_the_receipt(self):
        pack = self.pack("TASK-E02-004", max_bytes=100)
        self.assertIn("Q-002", pack.omitted)
        self.assertIn("Q-002", pack.receipt)
        self.assertIn("ASK_USER", pack.receipt)

    def test_the_receipt_is_part_of_the_markdown(self):
        pack = self.pack()
        self.assertIn(pack.receipt, pack.markdown)


class TestBudget(PackFixture):
    def add_many_decisions(self, count=200):
        body = "".join(f"### DEC-AW-{n:03d} — Decision about TASK-E02-004 number {n}\n- " + "x" * 400 + "\n\n" for n in range(100, 100 + count))
        (self.docs / "agent-work" / "DECISIONS.md").write_text(DECISIONS + body, encoding="utf-8")

    def test_the_pack_never_exceeds_the_budget(self):
        self.add_many_decisions()
        pack = self.pack(max_bytes=6000)
        self.assertLessEqual(pack.bytes, 6000)
        self.assertEqual(pack.bytes, len(pack.markdown.encode("utf-8")))

    def test_omitted_entries_are_listed_by_id_so_nothing_is_silently_dropped(self):
        self.add_many_decisions()
        pack = self.pack(max_bytes=6000)
        self.assertTrue(pack.omitted)
        self.assertIn(pack.omitted[0], pack.markdown)
        self.assertIn("omitted for the byte budget", pack.markdown)

    def test_the_most_relevant_entries_survive_the_budget(self):
        self.add_many_decisions()
        pack = self.pack(max_bytes=6000)
        self.assertIn("DEC-AW-017", pack.included_decisions)

    def test_the_task_row_and_receipt_are_never_dropped(self):
        self.add_many_decisions()
        pack = self.pack(max_bytes=3000)
        self.assertIn("TASK-E02-004", pack.markdown)
        self.assertIn("KB_READ_RECEIPT", pack.markdown)

    def test_default_budget_is_40_kb(self):
        self.assertEqual(cp.DEFAULT_MAX_BYTES, 40000)

    def test_unicode_is_counted_in_bytes_not_characters(self):
        self.add_many_decisions()
        pack = self.pack(max_bytes=5000)
        self.assertLessEqual(len(pack.markdown.encode("utf-8")), 5000)


class TestCommandLine(PackFixture):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(PICK_SCRIPTS / "context_pack.py"), "--workspace", str(self.ws), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_prints_the_markdown_pack(self):
        result = self.run_cli("--task-id", "TASK-E02-004")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("# Context pack for TASK-E02-004", result.stdout)
        self.assertIn("KB_READ_RECEIPT", result.stdout)

    def test_unknown_task_exits_two(self):
        result = self.run_cli("--task-id", "TASK-E99-999")
        self.assertEqual(result.returncode, 2)
        self.assertIn("TASK-E99-999", result.stderr)

    def test_max_bytes_option_is_honoured(self):
        result = self.run_cli("--task-id", "TASK-E02-004", "--max-bytes", "2500")
        self.assertEqual(result.returncode, 0)
        self.assertLessEqual(len(result.stdout.encode("utf-8")), 2600)

    def test_output_option_writes_a_file(self):
        out = Path(self.tmp.name) / "pack.md"
        result = self.run_cli("--task-id", "TASK-E02-004", "--output", str(out))
        self.assertEqual(result.returncode, 0)
        self.assertIn("TASK-E02-004", out.read_text(encoding="utf-8"))

    def test_extra_domain_option_adds_a_domain_pack(self):
        result = self.run_cli("--task-id", "TASK-E02-004", "--extra-domain", "security")
        self.assertIn("domains/security/DOMAIN_PACK.md", result.stdout)


if __name__ == "__main__":
    unittest.main()
