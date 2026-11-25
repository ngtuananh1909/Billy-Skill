"""Tests for the compact audit report and the risk-sized plan templates (TASK-E00-013, Task 9).

The report that audit_runner writes had grown to 25-47 KB because every finding printed as a 12-line block
and every domain and command carried its full text. A finding, a domain and a command are now one line each;
the detail stays in findings.json and evidence.jsonl, which the report points to.
"""

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
AUDIT_SCRIPTS = REPO_ROOT / "core-skills" / "audit-task" / "scripts"
PICK_SCRIPTS = REPO_ROOT / "core-skills" / "pick-task" / "scripts"
sys.path.insert(0, str(AUDIT_SCRIPTS))

import classify_change as cc  # noqa: E402
from render_audit_report import render_report  # noqa: E402
from validate_audit_evidence import ALL_22_DOMAINS  # noqa: E402
import workspace_state as ws  # noqa: E402

LONG = "The refresh token is accepted after the session was revoked because the rotation check reads a cached row " * 4


def finding(index: int, severity="P2", **overrides) -> dict:
    data = {
        "id": f"A1-F{index:02d}",
        "severity": severity,
        "domain": "Authorization & RBAC",
        "status": "CONFIRMED",
        "confidence": "HIGH",
        "scope_classification": "INTRODUCED_BY_TASK",
        "location": f"smart5-backend:app/modules/users/service.py:{100 + index}",
        "rule_or_requirement": "NFR-SEC-002 backend-enforced RBAC " + LONG[:60],
        "summary": f"Finding {index} short title",
        "trigger": LONG,
        "observed": LONG,
        "expected": LONG,
        "impact": LONG,
        "evidence_refs": ["smart5-backend:app/modules/users/service.py:100-140", "CMD-BE-001"],
        "remediation": LONG,
        "required_regression_test": LONG,
        "is_preexisting": False,
    }
    data.update(overrides)
    return data


def coverage(auto=False) -> list[dict]:
    records = []
    for index, domain in enumerate(ALL_22_DOMAINS):
        if index % 3 == 0:
            records.append({"type": "domain_coverage", "domain": domain, "status": "COVERED", "evidence_refs": [f"smart5-backend:app/modules/users/service.py:{n}-{n + 40}" for n in range(1, 8)] + ["CMD-BE-001"], "notes": LONG[:200]})
        else:
            records.append(
                {"type": "domain_coverage", "domain": domain, "status": "N/A", "applicability_reason": ("AUTO: no frontend component changed [DOM-UI]" if auto else "Not touched by this task, verified by reading the diff " + LONG[:120]), "auto_generated": auto}
            )
    return records


def commands(count=25) -> list[dict]:
    return [
        {"type": "command_evidence", "command_id": f"CMD-{n:03d}", "repository": "smart5-backend", "command": "uv run --frozen pytest -p no:cacheprovider -q tests/test_very_long_module_name_for_the_task.py::TestClass::test_case " + "x" * 80, "exit_code": 0, "passed": 36, "failed": 0, "skipped": 0}
        for n in range(1, count + 1)
    ]


def render(findings=None, evidence=None, verdict="AUDIT_FAIL", summary="", manifest=None) -> str:
    return render_report(
        "TASK-E03-008",
        1,
        verdict,
        "AUDIT_FAIL",
        manifest or {"repositories": {"smart5-backend": {"target_sha": "abcdef1234567890"}}},
        evidence if evidence is not None else coverage() + commands(),
        findings if findings is not None else [],
        summary=summary,
    )


class TestSizeAndShape(unittest.TestCase):
    def test_a_realistic_failed_attempt_fits_in_12_kb(self):
        """Real shape of TASK-E03-008 attempt-001: 14 long findings, 22 domains, 25 commands (original report: 44,875 bytes)."""
        report = render([finding(i, "P1" if i < 3 else "P3") for i in range(1, 15)])
        self.assertLessEqual(len(report.encode("utf-8")), 12 * 1024, len(report.encode("utf-8")))

    def test_each_finding_is_exactly_one_line(self):
        report = render([finding(i) for i in range(1, 6)])
        for i in range(1, 6):
            lines = [line for line in report.splitlines() if f"A1-F{i:02d}" in line]
            self.assertEqual(len(lines), 1, lines)

    def test_the_finding_line_carries_severity_domain_title_location_and_status(self):
        report = render([finding(1, "P1")])
        line = next(line for line in report.splitlines() if "A1-F01" in line)
        for expected in ["P1", "Authorization & RBAC", "Finding 1 short title", "service.py:101", "CONFIRMED"]:
            self.assertIn(expected, line)

    def test_long_finding_text_stays_in_findings_json_and_the_report_says_so(self):
        report = render([finding(1)])
        self.assertNotIn(LONG[:60], report)
        self.assertIn("findings.json", report)
        self.assertIn("evidence.jsonl", report)

    def test_a_blocking_finding_is_marked_and_a_p3_is_not(self):
        report = render([finding(1, "P1"), finding(2, "P3")])
        blocking = next(line for line in report.splitlines() if "A1-F01" in line)
        minor = next(line for line in report.splitlines() if "A1-F02" in line)
        self.assertIn("BLOCKS", blocking)
        self.assertNotIn("BLOCKS", minor)

    def test_a_finding_without_a_summary_falls_back_to_its_description(self):
        report = render([{"id": "X-1", "severity": "P2", "domain": "Testing Quality", "description": "no summary here", "status": "OPEN"}])
        self.assertIn("no summary here", report)

    def test_no_findings_says_so(self):
        self.assertIn("No task-related findings", render([]))

    def test_original_assertions_still_hold(self):
        report = render_report(
            "TASK-E01-002", 2, "PASS", "READY_TO_PUBLISH", {"repositories": {}},
            coverage() + [{"type": "command_evidence", "command_id": "CMD-BE-TEST", "repository": "smart5-backend", "command": "uv run pytest tests/auth", "exit_code": 0, "passed": 36, "failed": 0, "skipped": 0}], [],
        )
        self.assertIn("Attempt 002", report)
        self.assertIn("CMD-BE-TEST", report)
        self.assertIn("36/0/0", report)
        self.assertNotIn("No blockers detected", report)


class TestPreExistingAndCommands(unittest.TestCase):
    def pre(self, **extra):
        data = finding(9, "P2", id="PRE-01", is_preexisting=True, scope_classification="PRE_EXISTING_OUT_OF_SCOPE", summary="opentelemetry advisory")
        data.update(extra)
        return data

    def test_pre_existing_findings_get_a_carried_debt_table_with_the_follow_up(self):
        report = render([self.pre(follow_up_task="TASK-E15-008")])
        self.assertIn("Carried debt", report)
        row = next(line for line in report.splitlines() if "PRE-01" in line)
        self.assertIn("TASK-E15-008", row)
        self.assertIn("opentelemetry advisory", row)

    def test_a_pre_existing_finding_without_a_follow_up_is_marked_needs_backlog(self):
        self.assertIn("NEEDS_BACKLOG", next(line for line in render([self.pre()]).splitlines() if "PRE-01" in line))

    def test_pre_existing_findings_are_not_task_findings_and_not_counted_as_blocking(self):
        report = render([self.pre()], verdict="PASS")
        self.assertIn("**Pre-existing / Out-of-Scope Findings**: 1", report)
        self.assertIn("**P2 (Medium)**: 0", report)
        self.assertNotIn("BLOCKS", report)

    def test_a_required_dependency_finding_is_a_task_finding_that_blocks(self):
        dependency = finding(7, "P1", id="REQ-1", is_preexisting=True, scope_classification="REQUIRED_DEPENDENCY")
        report = render([dependency])
        line = next(line for line in report.splitlines() if "REQ-1" in line)
        self.assertIn("BLOCKS", line)
        self.assertIn("**Pre-existing / Out-of-Scope Findings**: 0", report)

    def test_every_command_is_one_short_line_with_exit_code_and_counts(self):
        report = render(evidence=coverage() + commands(3))
        rows = [line for line in report.splitlines() if line.startswith("| CMD-")]
        self.assertEqual(len(rows), 3)
        for row in rows:
            self.assertIn("36/0/0", row)
            self.assertLessEqual(len(row), 190)

    def test_a_failed_command_is_marked_fail(self):
        failed = {"type": "command_evidence", "command_id": "CMD-FAIL", "repository": "smart5-frontend", "command": "npm run lint", "exit_code": 2, "passed": 0, "failed": 0, "skipped": 0}
        row = next(line for line in render(evidence=coverage() + [failed]).splitlines() if "CMD-FAIL" in line)
        self.assertIn("FAIL", row)
        self.assertIn("| 2 |", row)

    def test_a_docs_only_task_with_no_commands_says_so(self):
        self.assertIn("No automated commands", render(evidence=coverage()))


class TestDomainsAndSections(unittest.TestCase):
    def test_auto_generated_na_domains_are_one_grouped_line(self):
        report = render(evidence=coverage(auto=True) + commands(1))
        grouped = [line for line in report.splitlines() if "auto-generated" in line.lower() and "N/A" in line]
        self.assertEqual(len(grouped), 1, grouped)
        na_names = [r["domain"] for r in coverage(auto=True) if r["status"] == "N/A"]
        for name in na_names:
            self.assertIn(name, grouped[0])
        table_rows = [line for line in report.splitlines() if re.match(r"^\| \d+ \|", line)]
        self.assertEqual(len(table_rows), 22 - len(na_names))

    def test_the_domain_ledger_lists_all_22_domains_exactly_once(self):
        report = render(evidence=coverage(auto=True) + commands(1))
        ledger = report.split("## 2.")[1].split("## 3.")[0]
        for domain in ALL_22_DOMAINS:
            self.assertEqual(ledger.count(domain), 1, f"{domain} must appear exactly once in the domain ledger")

    def test_manual_na_rows_keep_their_reason_truncated(self):
        report = render(evidence=coverage(auto=False) + commands(1))
        row = next(line for line in report.splitlines() if re.match(r"^\| \d+ \| Business Correctness", line) or "| N/A |" in line)
        self.assertLessEqual(len(row), 200)

    def test_covered_rows_show_one_evidence_reference_and_count_the_rest(self):
        report = render(evidence=coverage() + commands(1))
        row = next(line for line in report.splitlines() if re.match(r"^\| 1 \|", line))
        self.assertLessEqual(row.count("smart5-backend:app"), 1)
        self.assertIn("+", row)

    def test_the_security_and_publishing_notices_are_short(self):
        report = render()
        self.assertIn("SECURITY_SKILL_FALLBACK", report)
        self.assertIn("never pushes", report.lower())
        tail = report.split("## 7.")[1]
        self.assertLessEqual(len(tail.encode("utf-8")), 700)

    def test_header_has_the_classification_and_audit_depth_when_the_manifest_has_them(self):
        manifest = {"repositories": {}, "classification": "CRITICAL", "audit_depth": "HIGH"}
        report = render(manifest=manifest)
        self.assertIn("CRITICAL", report)
        self.assertIn("HIGH", report)

    def test_a_long_auditor_summary_is_capped_and_points_to_the_findings(self):
        report = render(summary="s" * 5000)
        summary_section = report.split("## 1. Executive Summary")[1].split("### Severity")[0]
        self.assertLessEqual(len(summary_section), 1300)

    def test_craftsmanship_ledger_is_one_short_line_per_dimension(self):
        manifest = {"repositories": {}, "craftsmanship_ledger": {"naming": {"status": "PASS", "observations": "o" * 400, "findings": "None"}}}
        report = render(manifest=manifest)
        row = next(line for line in report.splitlines() if "Naming" in line and "|" in line)
        self.assertLessEqual(len(row), 220)


class TestPlanTemplates(unittest.TestCase):
    TEMPLATES = REPO_ROOT / "core-skills" / "pick-task" / "references"

    def test_template_selection_follows_the_classification(self):
        self.assertEqual(cc.plan_template_for("LIGHT")[0], "plan-template-light.md")
        for cls in ("MEDIUM", "HEAVY", "CRITICAL"):
            self.assertEqual(cc.plan_template_for(cls)[0], "plan-template.md", cls)

    def test_budgets_are_3_8_and_15_kb(self):
        self.assertEqual(cc.plan_template_for("LIGHT")[1], 3 * 1024)
        self.assertEqual(cc.plan_template_for("MEDIUM")[1], 8 * 1024)
        self.assertEqual(cc.plan_template_for("HEAVY")[1], 15 * 1024)
        self.assertEqual(cc.plan_template_for("CRITICAL")[1], 15 * 1024)

    def test_unknown_class_gets_the_medium_template(self):
        self.assertEqual(cc.plan_template_for("")[0], "plan-template.md")

    def test_the_cli_prints_the_template_and_budget(self):
        out = subprocess.run(
            [sys.executable, str(AUDIT_SCRIPTS / "classify_change.py"), "--paths", "smart5-docs:README.md"],
            capture_output=True, text=True, check=False,
        )
        data = json.loads(out.stdout)
        self.assertEqual(data["plan_template"], "plan-template-light.md")
        self.assertEqual(data["plan_budget_bytes"], 3 * 1024)

    def test_both_templates_exist_and_fit_their_own_budget_empty(self):
        for cls in ("LIGHT", "MEDIUM"):
            name, budget = cc.plan_template_for(cls)
            path = self.TEMPLATES / name
            self.assertTrue(path.is_file(), name)
            self.assertLessEqual(path.stat().st_size, budget // 2, f"{name} leaves less than half its budget for content")

    def test_both_templates_start_with_a_parseable_front_matter_header(self):
        for name in ("plan-template.md", "plan-template-light.md"):
            with self.subTest(template=name):
                text = (self.TEMPLATES / name).read_text(encoding="utf-8")
                filled = re.sub(r"\[[^\]]*\]", "x", text)
                header = ws.read_plan_header(filled)
                self.assertTrue(header.has_header, name)
                self.assertTrue(text.startswith("---\n"))
                for field in ("task_id", "classification", "declared_files", "kb_impact"):
                    self.assertIn(f"{field}:", text.split("---")[1], f"{name} lacks {field}")

    def test_the_standard_template_has_the_required_sections_in_order(self):
        text = (self.TEMPLATES / "plan-template.md").read_text(encoding="utf-8")
        order = ["## Scope", "## Acceptance criteria", "## Files", "## TDD", "## KB Impact", "## Quality gates", "## Approval"]
        positions = [text.find(heading) for heading in order]
        self.assertTrue(all(p >= 0 for p in positions), dict(zip(order, positions)))
        self.assertEqual(positions, sorted(positions))

    def test_review_focus_and_invariants_are_marked_heavy_and_critical_only(self):
        text = (self.TEMPLATES / "plan-template.md").read_text(encoding="utf-8")
        for heading in ("## Review Focus", "## Invariants and rollback"):
            line = next(l for l in text.splitlines() if l.startswith(heading))
            self.assertIn("HEAVY", line + text[text.find(line): text.find(line) + 300])

    def test_the_templates_state_that_approval_lives_in_decisions_and_no_hash_is_embedded(self):
        for name in ("plan-template.md", "plan-template-light.md"):
            text = (self.TEMPLATES / name).read_text(encoding="utf-8")
            self.assertIn("DECISIONS.md", text)
            self.assertNotIn("plan_content_sha256: [", text)

    def test_the_standard_template_uses_the_current_branch_pattern_and_epic_range(self):
        text = (self.TEMPLATES / "plan-template.md").read_text(encoding="utf-8")
        self.assertNotIn("task/<lowercase-task-id>", text)
        self.assertNotIn("E00…E16", text)
        self.assertIn("<member>-<YYYYMMDD>-<task-id>", text)

    def test_the_light_template_is_one_page_without_tdd_ceremony(self):
        text = (self.TEMPLATES / "plan-template-light.md").read_text(encoding="utf-8")
        self.assertNotIn("Review Focus", text)
        self.assertIn("## Acceptance criteria", text)


if __name__ == "__main__":
    unittest.main()
