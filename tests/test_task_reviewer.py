"""Tests for the rewritten task_reviewer.py (TASK-E00-013, Task 6).

Regressions covered: the E03-008 pre-commit review scanned zero files because it only read
uncommitted changes, wrote PREFLIGHT_PASS for every domain, and APPROVED a commit after the
findings JSON failed to parse. The review now sees committed work, fails closed, and leaves a
JSON sidecar whose content fingerprints can be compared with HEAD.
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

import task_reviewer as tr  # noqa: E402
import workspace_state as ws  # noqa: E402

TASK = "TASK-E00-099"
PLAN_SHA = "ab" * 32


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {result.stderr}")
    return result.stdout.strip()


def init_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-b", "main")
    git(path, "config", "user.name", "Tester")
    git(path, "config", "user.email", "tester@test.local")
    (path / "README.md").write_text("# base\n", encoding="utf-8")
    git(path, "add", "-A")
    git(path, "commit", "-m", "base")


def write(repo: Path, rel: str, content: str) -> None:
    target = repo / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


class ReviewFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ws = Path(self.tmp.name) / "workspace"
        (self.ws / ".agent").mkdir(parents=True)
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
            "  - name: acme-frontend\n    path: acme-frontend\n    role: frontend\n"
            "  - name: acme-ai\n    path: acme-ai\n    role: ai\n"
            "  - name: Billy-Skill\n    path: Billy-Skill\n    role: tooling\n",
            encoding="utf-8",
        )
        self.reviews = self.ws / "acme-docs" / "agent-work" / "reviews"
        self.reviews.mkdir(parents=True)
        (self.ws / "acme-docs" / "agent-work" / "plans").mkdir(parents=True)
        self.backend = self.ws / "acme-backend"
        init_repo(self.backend)
        self.out = Path(self.tmp.name) / "out"
        self.out.mkdir()

    def commit_work(self, files: dict[str, str]) -> str:
        git(self.backend, "switch", "-c", "task")
        for rel, content in files.items():
            write(self.backend, rel, content)
        git(self.backend, "add", "-A")
        git(self.backend, "commit", "-m", "task work")
        return git(self.backend, "rev-parse", "HEAD")

    def json_file(self, name: str, payload) -> str:
        path = self.out / name
        path.write_text(payload if isinstance(payload, str) else json.dumps(payload), encoding="utf-8")
        return str(path)

    def run_cli(self, *args: str):
        return subprocess.run(
            [sys.executable, str(PICK_SCRIPTS / "task_reviewer.py"), "--task-id", TASK, "--workspace", str(self.ws), "--reviews-dir", str(self.reviews), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def classification(self, value="MEDIUM") -> str:
        return self.json_file("classification.json", {"classification": value, "audit_depth": "MEDIUM", "requires_pg_evidence": False, "risk_signals": []})

    def current_fingerprint(self, repos=("acme-backend",)) -> str:
        changes, _lines, _warnings = tr.collect_review_changes(self.ws, list(repos))
        return tr.combined_fingerprint(self.ws, tr.files_by_repo(changes, docs_repo="acme-docs"))

    def semantic(self, **overrides) -> str:
        payload = {
            "reviewer": "fresh read-only subagent",
            "model": "test-model",
            "degraded": False,
            "domains_reviewed": ["Business Correctness", "Authentication & Sessions"],
            "findings": [],
            "summary": "reviewed the whole diff",
            "content_fingerprint": self.current_fingerprint(),
        }
        payload.update(overrides)
        payload = {key: value for key, value in payload.items() if value is not None}
        return self.json_file("semantic.json", payload)

    def evaluate(self, *extra: str, classification="MEDIUM", with_classification=True):
        args = ["--action", "evaluate", "--repos", "acme-backend", "--plan-sha256", PLAN_SHA]
        if with_classification:
            args += ["--classification-json", self.classification(classification)]
        return self.run_cli(*args, *extra)

    def sidecar(self, number: int = 1) -> dict:
        return json.loads((self.reviews / TASK / f"review-attempt-{number:03d}.json").read_text(encoding="utf-8"))


class TestChangeCollection(ReviewFixture):
    def test_committed_work_is_reviewed_not_ignored(self):
        """The E03-008 review listed '(No uncommitted changes detected)' after the work was committed."""
        self.commit_work({"app/modules/cycles/service.py": "def add(a: int, b: int) -> int:\n    return a + b\n"})
        files, _diff = tr.get_affected_files_and_diff(self.ws, ["acme-backend"])
        self.assertEqual(files["acme-backend"], ["app/modules/cycles/service.py"])

    def test_committed_and_uncommitted_work_are_both_listed(self):
        self.commit_work({"app/a.py": "a = 1\n"})
        write(self.backend, "app/b.py", "b = 2\n")
        files, _ = tr.get_affected_files_and_diff(self.ws, ["acme-backend"])
        self.assertEqual(sorted(files["acme-backend"]), ["app/a.py", "app/b.py"])

    def test_deleted_files_are_not_scanned_but_are_listed(self):
        git(self.backend, "switch", "-c", "task")
        git(self.backend, "rm", "-q", "README.md")
        git(self.backend, "commit", "-m", "remove")
        files, _ = tr.get_affected_files_and_diff(self.ws, ["acme-backend"])
        self.assertEqual(files["acme-backend"], ["README.md"])
        self.assertEqual(tr.scan_craftsmanship_violations(self.ws, files), [])

    def test_unicode_and_space_paths_survive(self):
        self.commit_work({"app/Tiếng Việt (1).py": "x = 1\n"})
        files, _ = tr.get_affected_files_and_diff(self.ws, ["acme-backend"])
        self.assertEqual(files["acme-backend"], ["app/Tiếng Việt (1).py"])

    def test_renamed_file_is_one_entry_with_its_new_path(self):
        write(self.backend, "app/old.py", "x = 1\n" * 40)
        git(self.backend, "add", "-A")
        git(self.backend, "commit", "-m", "add")
        git(self.backend, "switch", "-c", "task")
        git(self.backend, "mv", "app/old.py", "app/new.py")
        git(self.backend, "commit", "-m", "rename")
        files, _ = tr.get_affected_files_and_diff(self.ws, ["acme-backend"])
        self.assertEqual(files["acme-backend"], ["app/new.py"])

    def test_committed_violation_is_found_by_the_scan(self):
        self.commit_work({"app/modules/x.py": "def f(a: Any) -> Any:\n    return a\n"})
        files, _ = tr.get_affected_files_and_diff(self.ws, ["acme-backend"])
        rules = {f["rule"] for f in tr.scan_craftsmanship_violations(self.ws, files)}
        self.assertIn("STRICT_TYPING_NO_ANY", rules)

    def test_repository_that_is_not_a_git_repo_is_skipped(self):
        (self.ws / "acme-frontend").mkdir()
        files, _ = tr.get_affected_files_and_diff(self.ws, ["acme-frontend"])
        self.assertEqual(files, {})


class TestAttributionRegex(unittest.TestCase):
    def scan(self, text: str) -> list[dict]:
        with tempfile.TemporaryDirectory() as tmp:
            ws_root = Path(tmp)
            (ws_root / "acme-docs").mkdir()
            (ws_root / "acme-docs" / "note.md").write_text(text, encoding="utf-8")
            return tr.scan_craftsmanship_violations(ws_root, {"acme-docs": ["note.md"]})

    def test_attribution_phrases_are_found(self):
        # Built at run time so this file does not itself contain attribution text.
        samples = [
            "# Generated " + "by AI",
            "Co-authored" + "-by: Claude <x@y>",
            "co-authored" + "-by: Gemini",
            "Generated " + "with ChatGPT",
            "Co-Authored" + "-By: Copilot",
        ]
        for text in samples:
            with self.subTest(text=text):
                self.assertTrue(self.scan(text), text)

    def test_ordinary_documents_about_ai_assistants_are_not_flagged(self):
        for text in ["The AI assistant routing rules are in the KB.", "Use an AI assistant to draft; humans approve.", "ai assistant", "Billy owns the AI pipeline."]:
            with self.subTest(text=text):
                self.assertEqual(self.scan(text), [], text)


class TestFailClosed(ReviewFixture):
    def test_clean_committed_work_is_approved_and_writes_both_files(self):
        self.commit_work({"app/modules/clean.py": "def add(a: int, b: int) -> int:\n    return a + b\n"})
        result = self.evaluate()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("APPROVED_TO_COMMIT", result.stdout)
        self.assertTrue((self.reviews / TASK / "review-attempt-001.md").is_file())
        self.assertTrue((self.reviews / TASK / "review-attempt-001.json").is_file())

    def test_malformed_findings_json_exits_two_and_writes_nothing(self):
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        result = self.evaluate("--findings-json", self.json_file("bad.json", "{not json"))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("findings", result.stderr)
        self.assertFalse((self.reviews / TASK).exists())

    def test_findings_that_are_not_a_list_exit_two(self):
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        result = self.evaluate("--findings-json", self.json_file("dict.json", {"id": "F-1"}))
        self.assertEqual(result.returncode, 2)
        self.assertFalse((self.reviews / TASK).exists())

    def test_finding_missing_severity_or_status_exits_two_before_any_write(self):
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        for finding in [{"id": "F-1", "status": "OPEN"}, {"id": "F-2", "severity": "P1"}, {"id": "F-3", "severity": "P9", "status": "OPEN"}, {"id": "F-4", "severity": "P1", "status": "MAYBE"}]:
            with self.subTest(finding=finding):
                result = self.evaluate("--findings-json", self.json_file("f.json", [finding]))
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertFalse((self.reviews / TASK).exists())

    def test_inline_json_string_is_still_accepted(self):
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        inline = json.dumps([{"id": "F-1", "severity": "P3", "status": "OPEN", "domain": "Maintainability & Hygiene", "description": "nit"}])
        result = self.evaluate("--findings-json", inline)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_open_p1_finding_requires_remediation_and_exit_one(self):
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        finding = [{"id": "F-1", "severity": "P1", "status": "OPEN", "domain": "Authorization & RBAC", "description": "missing check"}]
        result = self.evaluate("--findings-json", self.json_file("f.json", finding))
        self.assertEqual(result.returncode, 1)
        self.assertIn("REMEDIATION_REQUIRED", result.stdout)
        self.assertEqual(self.sidecar()["verdict"], "REMEDIATION_REQUIRED")

    def test_pre_existing_p2_does_not_block_and_is_listed_separately(self):
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        findings = [
            {"id": "PRE-1", "severity": "P2", "status": "OPEN", "domain": "CI & Supply Chain", "description": "old", "scope_classification": "PRE_EXISTING_OUT_OF_SCOPE"},
            {"id": "REQ-1", "severity": "P1", "status": "OPEN", "domain": "Security", "description": "dep", "is_preexisting": True, "scope_classification": "REQUIRED_DEPENDENCY"},
        ]
        result = self.evaluate("--findings-json", self.json_file("f.json", findings))
        self.assertEqual(result.returncode, 1, "a REQUIRED_DEPENDENCY finding still blocks")
        only_pre = self.evaluate("--findings-json", self.json_file("g.json", findings[:1]))
        self.assertEqual(only_pre.returncode, 0, only_pre.stdout + only_pre.stderr)
        self.assertEqual(self.sidecar(2)["blocking_findings"], 0)
        self.assertEqual(self.sidecar(2)["pre_existing_findings"], 1)

    def test_resolved_and_p3_findings_never_block(self):
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        findings = [
            {"id": "F-1", "severity": "P0", "status": "RESOLVED", "domain": "Business Correctness", "description": "fixed"},
            {"id": "F-2", "severity": "P3", "status": "OPEN", "domain": "Maintainability & Hygiene", "description": "nit"},
        ]
        self.assertEqual(self.evaluate("--findings-json", self.json_file("f.json", findings)).returncode, 0)

    def test_scripted_violation_in_committed_code_blocks(self):
        self.commit_work({"app/modules/x.py": "def f(a: Any) -> Any:\n    return a\n"})
        result = self.evaluate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("STRICT_TYPING_NO_ANY", result.stdout)

    def test_evaluate_without_a_classification_exits_two(self):
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        result = self.evaluate(with_classification=False)
        self.assertEqual(result.returncode, 2)
        self.assertIn("--classification-json", result.stderr)
        self.assertFalse((self.reviews / TASK).exists())

    def test_classification_json_without_a_valid_class_exits_two(self):
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        bad = self.json_file("c.json", {"classification": "SUPER"})
        result = self.run_cli("--action", "evaluate", "--repos", "acme-backend", "--classification-json", bad)
        self.assertEqual(result.returncode, 2)

    def test_no_changed_files_exits_two(self):
        result = self.evaluate()
        self.assertEqual(result.returncode, 2)
        self.assertIn("no changed files", result.stderr)

    def test_micro_review_json_must_be_a_list_of_objects(self):
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        result = self.evaluate("--micro-reviews-json", self.json_file("m.json", {"phase": "x"}))
        self.assertEqual(result.returncode, 2)

    def test_attempt_numbers_increase_and_files_are_never_overwritten(self):
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        self.evaluate()
        first = (self.reviews / TASK / "review-attempt-001.md").read_text(encoding="utf-8")
        self.evaluate()
        self.assertTrue((self.reviews / TASK / "review-attempt-002.md").is_file())
        self.assertEqual((self.reviews / TASK / "review-attempt-001.md").read_text(encoding="utf-8"), first)


class TestSemanticReview(ReviewFixture):
    def test_heavy_without_a_semantic_review_exits_two(self):
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        result = self.evaluate(classification="HEAVY")
        self.assertEqual(result.returncode, 2)
        self.assertIn("--semantic-review-json", result.stderr)
        self.assertFalse((self.reviews / TASK).exists())

    def test_critical_without_a_semantic_review_exits_two(self):
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        self.assertEqual(self.evaluate(classification="CRITICAL").returncode, 2)

    def test_medium_and_light_do_not_need_one(self):
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        self.assertEqual(self.evaluate(classification="MEDIUM").returncode, 0)
        self.assertEqual(self.evaluate(classification="LIGHT").returncode, 0)

    def test_heavy_with_a_semantic_review_is_approved_and_recorded(self):
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        result = self.evaluate("--semantic-review-json", self.semantic(), classification="HEAVY")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        record = self.sidecar()["semantic_review"]
        self.assertEqual(record["reviewer"], "fresh read-only subagent")
        self.assertFalse(record["degraded"])
        self.assertIn("SEMANTIC_REVIEW", (self.reviews / TASK / "review-attempt-001.md").read_text(encoding="utf-8"))

    def test_semantic_findings_join_the_gate(self):
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        finding = {"id": "SEM-1", "severity": "P2", "status": "OPEN", "domain": "Business Correctness", "description": "lost update", "location": "app/x.py:3"}
        result = self.evaluate("--semantic-review-json", self.semantic(findings=[finding]), classification="CRITICAL")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.sidecar()["verdict"], "REMEDIATION_REQUIRED")

    def test_degraded_review_is_recorded_not_hidden(self):
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        result = self.evaluate("--semantic-review-json", self.semantic(degraded=True, degraded_reason="Sonnet quota 0%"), classification="HEAVY")
        self.assertEqual(result.returncode, 0)
        self.assertTrue(self.sidecar()["semantic_review"]["degraded"])
        self.assertIn("DEGRADED_VERIFICATION", (self.reviews / TASK / "review-attempt-001.md").read_text(encoding="utf-8"))

    def test_semantic_review_missing_required_fields_exits_two(self):
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        result = self.evaluate("--semantic-review-json", self.json_file("s.json", {"reviewer": "x"}), classification="HEAVY")
        self.assertEqual(result.returncode, 2)

    def test_a_semantic_review_that_reviewed_no_domain_is_rejected(self):
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        result = self.evaluate("--semantic-review-json", self.semantic(domains_reviewed=[]), classification="HEAVY")
        self.assertEqual(result.returncode, 2)

    def test_the_review_class_is_never_below_the_computed_one(self):
        """A migration is CRITICAL by path, so declaring MEDIUM cannot skip the semantic review."""
        self.commit_work({"alembic/versions/0010_x.py": "x = 1\n"})
        result = self.evaluate(classification="MEDIUM")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("CRITICAL", result.stderr)


class TestSidecar(ReviewFixture):
    def test_sidecar_binds_the_review_to_the_exact_content(self):
        head = self.commit_work({"app/modules/clean.py": "x = 1\n", "app/modules/other.py": "y = 2\n"})
        self.assertEqual(self.evaluate().returncode, 0)
        data = self.sidecar()
        repo = data["repositories"]["acme-backend"]
        self.assertEqual(data["task_id"], TASK)
        self.assertEqual(data["plan_sha256"], PLAN_SHA)
        self.assertEqual(data["classification"], "MEDIUM")
        self.assertEqual(repo["head"], head)
        self.assertEqual(repo["merge_base"], git(self.backend, "rev-parse", "main"))
        self.assertEqual(sorted(repo["files"]), ["app/modules/clean.py", "app/modules/other.py"])
        self.assertEqual(repo["content_fingerprint"], ws.content_fingerprint(self.backend, repo["files"], rev="HEAD"))
        self.assertEqual(len(data["review_id"]), 64)

    def test_fingerprint_taken_before_the_commit_matches_after_it(self):
        git(self.backend, "switch", "-c", "task")
        write(self.backend, "app/modules/clean.py", "x = 1\n")
        self.assertEqual(self.evaluate().returncode, 0)
        before = self.sidecar()["repositories"]["acme-backend"]
        git(self.backend, "add", "-A")
        git(self.backend, "commit", "-m", "work")
        self.assertEqual(before["content_fingerprint"], ws.content_fingerprint(self.backend, before["files"], rev="HEAD"))

    def test_fingerprint_changes_when_the_code_is_edited_after_the_review(self):
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        self.evaluate()
        recorded = self.sidecar()["repositories"]["acme-backend"]
        write(self.backend, "app/modules/clean.py", "x = 2\n")
        git(self.backend, "add", "-A")
        git(self.backend, "commit", "-m", "late edit")
        self.assertNotEqual(recorded["content_fingerprint"], ws.content_fingerprint(self.backend, recorded["files"], rev="HEAD"))

    def test_sidecar_lists_domain_treatment_for_the_22_domains(self):
        self.commit_work({"app/modules/auth/service.py": "x = 1\n"})
        self.assertEqual(self.evaluate("--semantic-review-json", self.semantic(), classification="CRITICAL").returncode, 0)
        domains = {d["domain"]: d for d in self.sidecar()["domains"]}
        self.assertEqual(len(domains), 22)
        self.assertEqual(domains["Authentication & Sessions"]["treatment"], "SEMANTIC_REVIEW")
        self.assertEqual(domains["Backup & Recovery"]["treatment"], "NOT_APPLICABLE")

    def test_without_a_semantic_review_applicable_domains_are_mechanical_only(self):
        self.commit_work({"app/modules/cycles/service.py": "x = 1\n"})
        self.assertEqual(self.evaluate().returncode, 0)
        domains = {d["domain"]: d for d in self.sidecar()["domains"]}
        self.assertEqual(domains["Business Correctness"]["treatment"], "MECHANICAL_ONLY")

    def test_markdown_report_has_no_unconditional_preflight_pass_rows(self):
        self.commit_work({"app/modules/cycles/service.py": "x = 1\n"})
        self.evaluate()
        report = (self.reviews / TASK / "review-attempt-001.md").read_text(encoding="utf-8")
        self.assertNotIn("PREFLIGHT_PASS", report)
        self.assertIn("MECHANICAL_ONLY", report)
        self.assertIn("NOT_APPLICABLE", report)
        self.assertIn("app/modules/cycles/service.py", report)
        self.assertIn(PLAN_SHA[:12], report)

    def test_markdown_report_lists_committed_files_under_scoped_files(self):
        self.commit_work({"app/modules/cycles/service.py": "x = 1\n"})
        self.evaluate()
        report = (self.reviews / TASK / "review-attempt-001.md").read_text(encoding="utf-8")
        self.assertNotIn("No uncommitted changes detected", report)

    def test_a_semantic_review_is_bound_to_the_diff_it_reviewed(self):
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        semantic = self.semantic(content_fingerprint="0" * 64)
        result = self.evaluate("--semantic-review-json", semantic, classification="HEAVY")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("fingerprint", result.stderr)

    def test_a_semantic_review_with_the_matching_fingerprint_is_accepted(self):
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        files, _ = tr.get_affected_files_and_diff(self.ws, ["acme-backend"])
        fingerprint = tr.combined_fingerprint(self.ws, files)
        result = self.evaluate("--semantic-review-json", self.semantic(content_fingerprint=fingerprint), classification="HEAVY")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class TestOtherActions(ReviewFixture):
    def test_diff_action_lists_committed_files_and_prints_the_diff(self):
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        result = self.run_cli("--action", "diff", "--repos", "acme-backend")
        self.assertEqual(result.returncode, 0)
        self.assertIn("app/modules/clean.py", result.stdout)
        self.assertIn("+x = 1", result.stdout)

    def test_preflight_action_still_exits_one_on_a_violation_and_writes_nothing(self):
        self.commit_work({"app/modules/x.py": "def f(a: Any):\n    return a\n"})
        result = self.run_cli("--action", "preflight", "--repos", "acme-backend")
        self.assertEqual(result.returncode, 1)
        self.assertIn("STRICT_TYPING_NO_ANY", result.stdout)
        self.assertFalse((self.reviews / TASK).exists())

    def test_every_action_without_repos_and_without_a_ledger_row_asks_for_them(self):
        for action in ("diff", "preflight", "evaluate"):
            with self.subTest(action=action):
                result = self.run_cli("--action", action)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn("--repos", result.stderr)



class TestReviewHardening(ReviewFixture):
    CODE = {"app/modules/cycles/service.py": "def add(a: int, b: int) -> int:\n    return a + b\n"}

    def test_a_semantic_review_without_a_fingerprint_is_refused_for_heavy_work(self):
        self.commit_work(self.CODE)
        result = self.evaluate("--semantic-review-json", self.semantic(content_fingerprint=None), classification="HEAVY")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("content_fingerprint", result.stderr)
        self.assertFalse((self.reviews / TASK).exists())

    def test_a_semantic_review_goes_stale_when_the_code_changes_afterwards(self):
        self.commit_work(self.CODE)
        semantic = self.semantic()
        self.assertEqual(self.evaluate("--semantic-review-json", semantic, classification="HEAVY").returncode, 0)
        write(self.backend, "app/modules/cycles/service.py", "def add(a, b):\n    return eval(a)\n")
        stale = self.evaluate("--semantic-review-json", semantic, classification="HEAVY")
        self.assertEqual(stale.returncode, 2, stale.stdout + stale.stderr)
        self.assertIn(self.current_fingerprint(), stale.stderr)

    def test_the_diff_action_prints_the_fingerprint_a_reviewer_must_echo(self):
        self.commit_work(self.CODE)
        result = self.run_cli("--action", "diff", "--repos", "acme-backend")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"Content fingerprint: {self.current_fingerprint()}", result.stdout)

    def test_the_class_in_the_plan_header_counts_even_when_the_classification_file_is_lower(self):
        self.commit_work(self.CODE)
        (self.ws / "acme-docs" / "agent-work" / "plans" / f"{TASK}.md").write_text(
            f"---\ntask_id: {TASK}\nclassification: HEAVY\n---\n# plan\n", encoding="utf-8"
        )
        result = self.evaluate(classification="MEDIUM")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("HEAVY", result.stderr)
        self.assertIn("semantic review", result.stderr)

    def test_a_misspelled_repository_exits_two_instead_of_approving_a_subset(self):
        self.commit_work(self.CODE)
        result = self.run_cli(
            "--action", "evaluate", "--repos", "acme-backend", "acme-frntend", "--plan-sha256", PLAN_SHA,
            "--classification-json", self.classification("MEDIUM"),
        )
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("acme-frntend", result.stderr)
        self.assertFalse((self.reviews / TASK).exists())

    def test_without_repos_the_repositories_come_from_the_ledger_row(self):
        docs = self.ws / "acme-docs"
        (docs / "agent-work" / "TASKS.md").write_text(
            "| Task | Repo | Description | Depends on | Spec | Gate | Status | Lead | Assignee | Support | Branch | Audit Status | Test evidence | Updated |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
            f"| {TASK} | Backend | Desc | None | — | B | 🔄 IN_PROGRESS | Billy | billy | — | br | — | — | 2026-11-25 |\n",
            encoding="utf-8",
        )
        init_repo(docs)
        self.commit_work(self.CODE)
        result = self.run_cli("--action", "evaluate", "--plan-sha256", PLAN_SHA, "--classification-json", self.classification("MEDIUM"))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("acme-backend", self.sidecar()["repositories"])

    def test_without_repos_and_without_a_ledger_row_the_command_asks_for_them(self):
        self.commit_work(self.CODE)
        result = self.run_cli("--action", "evaluate", "--plan-sha256", PLAN_SHA, "--classification-json", self.classification("MEDIUM"))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("--repos", result.stderr)

    def test_a_semantic_review_without_a_findings_key_is_valid(self):
        self.commit_work(self.CODE)
        payload = {
            "reviewer": "fresh read-only subagent", "model": "m", "degraded": False,
            "domains_reviewed": ["Business Correctness"], "summary": "ok", "content_fingerprint": self.current_fingerprint(),
        }
        result = self.evaluate("--semantic-review-json", self.json_file("semantic-no-findings.json", payload), classification="HEAVY")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_a_degraded_reason_that_is_not_text_exits_two_and_writes_nothing(self):
        self.commit_work(self.CODE)
        result = self.evaluate("--semantic-review-json", self.semantic(degraded=True, degraded_reason=["x"]), classification="HEAVY")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertFalse((self.reviews / TASK).exists())

    def test_a_render_failure_leaves_no_partial_attempt_files(self):
        directory = self.reviews / TASK
        with self.assertRaises(ZeroDivisionError):
            tr.write_attempt(directory, lambda n: "report", lambda n: str(1 / 0))
        self.assertEqual(list(directory.glob("review-attempt-*")), [])

    def test_the_sidecar_has_the_fields_of_review_report_schema_json(self):
        self.commit_work(self.CODE)
        self.assertEqual(self.evaluate().returncode, 0)
        data = self.sidecar()
        for key in ("task_id", "attempt", "target_repositories", "reviewer", "timestamp_utc", "verdict", "findings", "summary"):
            self.assertIn(key, data)
        self.assertEqual(data["target_repositories"], ["acme-backend"])
        for finding in data["findings"]:
            for key in ("id", "severity", "domain", "location", "description", "status"):
                self.assertIn(key, finding)

    def test_auto_findings_in_the_sidecar_carry_a_location(self):
        self.commit_work({"app/api/v1/endpoints/x.py": "def f(session):\n    return session.execute('x')\n"})
        self.evaluate()
        finding = next(f for f in self.sidecar()["findings"] if f.get("rule") == "BACKEND_LAYERING")
        self.assertEqual(finding["location"], "acme-backend:app/api/v1/endpoints/x.py:2")


class TestAttributionInDocuments(unittest.TestCase):
    def scan(self, rel, text):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "acme-docs"
            write(repo, rel, text)
            return tr.scan_craftsmanship_violations(Path(tmp), {"acme-docs": [rel]})

    def phrase(self, *parts):
        return " ".join(parts)

    def test_a_document_that_quotes_the_prohibition_is_not_flagged(self):
        quoted = '- **NO AI ATTRIBUTION**: Never include "' + self.phrase("generated", "by", "AI") + '", "' + "Co-authored-by" + ': Claude/Gemini" in commits.\n'
        self.assertEqual(self.scan("AGENTS.md", quoted), [])

    def test_a_document_that_really_claims_attribution_is_flagged(self):
        self.assertEqual(len(self.scan("README.md", "This section was " + self.phrase("generated", "by", "Claude") + ".\n")), 1)

    def test_code_is_flagged_even_when_the_line_says_never(self):
        findings = self.scan("tool.py", "# never mind, " + self.phrase("generated", "by", "Claude") + "\n")
        self.assertEqual(len(findings), 1)


class TestDiffActionContent(ReviewFixture):
    def test_untracked_files_are_shown_with_their_content(self):
        self.commit_work({"app/a.py": "a = 1\n"})
        write(self.backend, "app/untracked.py", "secret_marker = 42\n")
        result = self.run_cli("--action", "diff", "--repos", "acme-backend")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("secret_marker = 42", result.stdout)

    def test_a_file_with_an_invalid_utf8_byte_does_not_crash_the_diff(self):
        self.commit_work({"app/a.py": "a = 1\n"})
        (self.backend / "app" / "legacy.txt").write_bytes(b"caf\xe9 au lait\n")
        git(self.backend, "add", "app/legacy.txt")
        result = self.run_cli("--action", "diff", "--repos", "acme-backend")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("au lait", result.stdout)


class TestAttributionScannerRound2(unittest.TestCase):
    def scan(self, rel, text):
        with tempfile.TemporaryDirectory() as tmp:
            write(Path(tmp) / "acme-docs", rel, text)
            return tr.scan_craftsmanship_violations(Path(tmp), {"acme-docs": [rel]})

    @staticmethod
    def phrase(*parts):
        return " ".join(parts)

    def test_an_unquoted_claim_on_a_line_with_a_prohibition_word_is_still_flagged(self):
        line = "This changelog was " + self.phrase("generated", "by", "Claude") + ". Do not edit by hand.\n"
        self.assertEqual(len(self.scan("CHANGELOG.md", line)), 1)

    def test_a_vietnamese_banner_with_the_word_khong_is_still_flagged(self):
        line = "Tai lieu nay " + self.phrase("generated", "with", "ChatGPT") + ", khong chinh sua.\n"
        self.assertEqual(len(self.scan("README.md", line)), 1)

    def test_a_quoted_phrase_on_a_prohibition_line_is_the_rule(self):
        line = 'Never include "' + self.phrase("generated", "by", "AI") + '" or `' + "Co-authored-by" + ": Claude` in commits.\n"
        self.assertEqual(self.scan("AGENTS.md", line), [])

    def test_the_skills_own_scripts_do_not_contain_an_attribution_phrase(self):
        """The scanner once flagged a comment in its own source and so blocked the review of its own task."""
        findings = []
        for folder in ("pick-task", "audit-task"):
            root = REPO_ROOT / "core-skills" / folder
            relative = sorted(str(p.relative_to(REPO_ROOT)) for p in root.rglob("*") if p.suffix in (".py", ".md", ".json") and "__pycache__" not in p.parts)
            findings += tr.scan_craftsmanship_violations(REPO_ROOT.parent, {REPO_ROOT.name: relative})
        self.assertEqual([f"{f['file']}:{f['line']}" for f in findings if f["rule"] == "NO_AI_ATTRIBUTION"], [])


class TestReviewerInputRound2(ReviewFixture):
    CODE = {"app/modules/cycles/service.py": "def add(a: int, b: int) -> int:\n    return a + b\n"}

    def test_a_finding_whose_rule_is_not_text_exits_two(self):
        self.commit_work(self.CODE)
        bad = [{"id": "X-1", "severity": "P3", "status": "OPEN", "rule": ["a"]}]
        result = self.evaluate("--findings-json", self.json_file("extra.json", bad))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("'rule' must be text", result.stderr)
        self.assertFalse((self.reviews / TASK).exists())

    def test_the_domain_table_counts_a_domain_reached_through_an_importer(self):
        write(self.backend, "app/api/v1/endpoints/cycles.py", "from app.modules.cycles.service import add\n")
        git(self.backend, "add", "-A")
        git(self.backend, "commit", "-m", "importer on main")
        self.commit_work({"app/modules/cycles/service.py": "def add(a: int, b: int) -> int:\n    return a + b + 1\n"})
        # the importer is unchanged on the branch, so it can only matter through the dependency cone
        self.assertEqual(self.evaluate().returncode, 0)
        domains = {d["domain"]: d for d in self.sidecar()["domains"]}
        self.assertTrue(domains["API & Contract Compatibility"]["applies"], domains["API & Contract Compatibility"])


class TestScannerQuotingRound3(unittest.TestCase):
    def scan(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            write(Path(tmp) / "acme-docs", "POLICY.md", text)
            return tr.scan_craftsmanship_violations(Path(tmp), {"acme-docs": ["POLICY.md"]})

    @staticmethod
    def phrase(*parts):
        return " ".join(parts)

    def test_quotes_that_do_not_enclose_the_phrase_do_not_exempt_it(self):
        claim = "`docs/API.md` was " + self.phrase("generated", "by", "Claude") + "; do not hand-edit `docs/api/`.\n"
        self.assertEqual(len(self.scan(claim)), 1)
        banner = 'The "banner" says ' + self.phrase("generated", "with", "ChatGPT") + '; do not edit the "docs".\n'
        self.assertEqual(len(self.scan(banner)), 1)

    def test_a_second_unquoted_phrase_on_the_same_line_is_still_flagged(self):
        line = 'Never include "' + self.phrase("generated", "by", "AI") + '"; this file was ' + self.phrase("generated", "by", "Claude") + ".\n"
        self.assertEqual(len(self.scan(line)), 1)

    def test_curly_quotes_and_single_quotes_enclose_a_quoted_rule(self):
        curly = "Never include \u201c" + self.phrase("generated", "by", "AI") + "\u201d in commits.\n"
        single = "It is not allowed to write '" + self.phrase("generated", "by", "AI") + "' in a commit.\n"
        self.assertEqual(self.scan(curly), [])
        self.assertEqual(self.scan(single), [])


class TestPartialWriteRound4(unittest.TestCase):
    def test_a_failed_write_removes_the_files_it_created(self):
        import builtins
        import unittest.mock

        real_open = builtins.open
        calls = {"count": 0}

        class FailsOnWrite:
            def __init__(self, handle):
                self.handle = handle

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                self.handle.close()

            def write(self, content):
                calls["count"] += 1
                raise OSError("disk full")

        def failing_open(path, mode="r", *args, **kwargs):
            handle = real_open(path, mode, *args, **kwargs)
            return FailsOnWrite(handle) if str(path).endswith(".md") and "x" in mode else handle

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "TASK"
            with unittest.mock.patch.object(tr, "open", failing_open, create=True):
                with self.assertRaises(OSError):
                    tr.write_attempt(directory, lambda n: "report", lambda n: "{}")
            self.assertEqual(list(directory.glob("review-attempt-*")), [])
        self.assertEqual(calls["count"], 1)


class TestAnyFailureRound6(unittest.TestCase):
    def test_text_that_cannot_be_encoded_leaves_no_sidecar_without_its_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "TASK"
            with self.assertRaises(UnicodeEncodeError):
                tr.write_attempt(directory, lambda n: "report \udc80", lambda n: '{"verdict": "APPROVED_TO_COMMIT"}')
            self.assertEqual(list(directory.glob("review-attempt-*")), [])

    def test_an_interrupt_between_the_two_files_removes_the_first(self):
        import builtins
        import unittest.mock

        real_open = builtins.open

        def interrupted(path, mode="r", *args, **kwargs):
            if str(path).endswith(".md") and "x" in mode:
                raise KeyboardInterrupt
            return real_open(path, mode, *args, **kwargs)

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "TASK"
            with unittest.mock.patch.object(tr, "open", interrupted, create=True):
                with self.assertRaises(KeyboardInterrupt):
                    tr.write_attempt(directory, lambda n: "report", lambda n: "{}")
            self.assertEqual(list(directory.glob("review-attempt-*")), [])


class TestFlushFailureRound5(unittest.TestCase):
    def test_a_failure_while_closing_the_sidecar_removes_both_files(self):
        import builtins
        import unittest.mock

        real_open = builtins.open

        class FailsOnClose:
            def __init__(self, handle):
                self.handle = handle

            def __enter__(self):
                return self.handle

            def __exit__(self, *exc):
                self.handle.close()
                raise OSError("flush failed")

        def opening(path, mode="r", *args, **kwargs):
            handle = real_open(path, mode, *args, **kwargs)
            return FailsOnClose(handle) if str(path).endswith(".json") and "x" in mode else handle

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "TASK"
            with unittest.mock.patch.object(tr, "open", opening, create=True):
                with self.assertRaises(OSError):
                    tr.write_attempt(directory, lambda n: "report", lambda n: "{}")
            self.assertEqual(list(directory.glob("review-attempt-*")), [])

    def test_a_taken_number_is_skipped_without_touching_the_other_writers_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "TASK"
            directory.mkdir()
            (directory / "review-attempt-001.md").write_text("theirs", encoding="utf-8")
            number, _md, _json = tr.write_attempt(directory, lambda n: f"md {n}", lambda n: f"{{{n}}}")
            self.assertEqual(number, 2)
            self.assertEqual((directory / "review-attempt-001.md").read_text(encoding="utf-8"), "theirs")


class TestWriteFailureRound3(ReviewFixture):
    def test_an_unwritable_reviews_directory_exits_two_not_one(self):
        self.commit_work({"app/a.py": "a = 1\n"})
        blocker = self.out / "reviews-is-a-file"
        blocker.write_text("not a directory", encoding="utf-8")
        result = self.run_cli(
            "--action", "evaluate", "--repos", "acme-backend", "--plan-sha256", PLAN_SHA,
            "--classification-json", self.classification("MEDIUM"), "--reviews-dir", str(blocker),
        )
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)


class TestGovernanceLedgers(ReviewFixture):
    """The governance ledgers are reviewed; only generated records stay out of the review (TASK-E00-015, F02/F13)."""

    BASE_DECISIONS = "# DECISIONS.md\n\n### DEC-AW-001 — Base\n- **Decision**: base.\n\n"
    NEXT_RECORD = "### DEC-AW-002 — Next\n- **Decision**: next.\n"

    def docs_repo(self, main_files: dict[str, str]) -> Path:
        """acme-docs with `main_files` on main and a checked-out task branch."""
        docs = self.ws / "acme-docs"
        for rel, content in main_files.items():
            write(docs, rel, content)
        init_repo(docs)
        git(docs, "switch", "-c", "task")
        return docs

    @staticmethod
    def commit_docs(docs: Path, files: dict[str, str]) -> None:
        for rel, content in files.items():
            write(docs, rel, content)
        git(docs, "add", "-A")
        git(docs, "commit", "-m", "docs work")

    def evaluate_repos(self, *repos: str, classification="LIGHT"):
        return self.run_cli(
            "--action", "evaluate", "--repos", *repos, "--plan-sha256", PLAN_SHA,
            "--classification-json", self.classification(classification),
        )

    def test_the_predicates_split_generated_records_from_ledgers(self):
        generated = [
            "agent-work/audits/TASK-E00-001/attempt-001/report.md", "agent-work/reviews/TASK-E00-001/review-attempt-001.json",
            "agent-work/plans/TASK-E00-001.md", "agent-work/epic-audits/E03/attempt-001/report.md", "agent-work/evidence/run.json",
        ]
        for path in generated:
            with self.subTest(path=path):
                self.assertTrue(ws.is_generated_record("acme-docs", path, docs_repo="acme-docs"))
                self.assertFalse(ws.is_governance_ledger("acme-docs", path, docs_repo="acme-docs"))
        for name in ("DECISIONS", "TASKS", "TRACEABILITY", "QUESTIONS"):
            with self.subTest(ledger=name):
                self.assertTrue(ws.is_governance_ledger("acme-docs", f"agent-work/{name}.md", docs_repo="acme-docs"))
                self.assertFalse(ws.is_generated_record("acme-docs", f"agent-work/{name}.md", docs_repo="acme-docs"))
        for path in ("agent-work/GOAL.md", "agent-work/uat/E03.md", "README.md"):
            with self.subTest(ordinary=path):
                self.assertFalse(ws.is_generated_record("acme-docs", path, docs_repo="acme-docs"))
                self.assertFalse(ws.is_governance_ledger("acme-docs", path, docs_repo="acme-docs"))
        self.assertFalse(ws.is_governance_ledger("acme-backend", "agent-work/DECISIONS.md", docs_repo="acme-docs"))
        self.assertFalse(ws.is_generated_record("acme-backend", "agent-work/audits/x.md", docs_repo="acme-docs"))

    def test_a_docs_only_decisions_change_is_reviewed(self):
        """TASK-E03-011-F02: a change to DECISIONS.md alone exited 2 with 'no changed files'."""
        docs = self.docs_repo({"agent-work/DECISIONS.md": self.BASE_DECISIONS})
        self.commit_docs(docs, {"agent-work/DECISIONS.md": self.BASE_DECISIONS + self.NEXT_RECORD})
        result = self.evaluate_repos("acme-docs")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("APPROVED_TO_COMMIT", result.stdout)
        info = self.sidecar()["repositories"]["acme-docs"]
        self.assertEqual(info["ledger_files"], ["agent-work/DECISIONS.md"])
        self.assertEqual(info["files"], [])
        self.assertIn("agent-work/DECISIONS.md", (self.reviews / TASK / "review-attempt-001.md").read_text(encoding="utf-8"))
        diff = self.run_cli("--action", "diff", "--repos", "acme-docs")
        self.assertEqual(diff.returncode, 0, diff.stderr)
        self.assertIn("agent-work/DECISIONS.md", diff.stdout)
        self.assertIn("+### DEC-AW-002", diff.stdout)

    def test_ledger_files_are_not_bound_to_the_fingerprint(self):
        """TASKS.md changes again at the checkpoint, after the review, so no fingerprint may cover a ledger."""
        self.commit_work({"app/modules/clean.py": "x = 1\n"})
        docs = self.docs_repo({"agent-work/DECISIONS.md": self.BASE_DECISIONS, "agent-work/TASKS.md": "| Task |\n"})
        self.commit_docs(docs, {"agent-work/DECISIONS.md": self.BASE_DECISIONS + self.NEXT_RECORD, "agent-work/TASKS.md": "| Task | claimed |\n"})
        result = self.evaluate_repos("acme-backend", "acme-docs", classification="MEDIUM")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = self.sidecar()
        docs_info = data["repositories"]["acme-docs"]
        self.assertEqual(docs_info["files"], [])
        self.assertEqual(docs_info["ledger_files"], ["agent-work/DECISIONS.md", "agent-work/TASKS.md"])
        backend_files = data["repositories"]["acme-backend"]["files"]
        self.assertEqual(data["combined_fingerprint"], tr.combined_fingerprint(self.ws, {"acme-backend": backend_files}))
        self.commit_docs(docs, {"agent-work/TASKS.md": "| Task | IMPLEMENTED_AWAITING_AUDIT |\n"})
        self.assertEqual(docs_info["content_fingerprint"], ws.content_fingerprint(docs, docs_info["files"], rev="HEAD"))
        self.assertEqual(self.current_fingerprint(("acme-backend", "acme-docs")), data["combined_fingerprint"])

    def test_only_added_ledger_lines_are_scanned(self):
        """An old ledger line may quote anything; only the lines this task adds are the task's text."""
        claim = "- This record was " + " ".join(("generated", "by", "Claude")) + ".\n"
        old = self.BASE_DECISIONS + claim + "\n"
        docs = self.docs_repo({"agent-work/DECISIONS.md": old})
        clean_text = old + self.NEXT_RECORD
        self.commit_docs(docs, {"agent-work/DECISIONS.md": clean_text})
        clean = self.evaluate_repos("acme-docs")
        self.assertEqual(clean.returncode, 0, clean.stdout + clean.stderr)
        self.assertNotIn("NO_AI_ATTRIBUTION", clean.stdout)
        flagged_text = clean_text + "\n### DEC-AW-003 — Claim\n" + claim
        self.commit_docs(docs, {"agent-work/DECISIONS.md": flagged_text})
        flagged = self.evaluate_repos("acme-docs")
        self.assertEqual(flagged.returncode, 1, flagged.stdout + flagged.stderr)
        findings = [f for f in self.sidecar(2)["findings"] if f.get("rule") == "NO_AI_ATTRIBUTION"]
        self.assertEqual([(f["file"], f["line"]) for f in findings], [("agent-work/DECISIONS.md", len(flagged_text.splitlines()))])

    def test_generated_records_stay_excluded(self):
        docs = self.docs_repo({})
        self.commit_docs(docs, {f"agent-work/{folder}/sample/record.md": "record\n" for folder in ("audits", "reviews", "plans", "epic-audits", "evidence")})
        changes, _lines, _warnings = tr.collect_review_changes(self.ws, ["acme-docs"])
        self.assertEqual(changes, [])
        result = self.evaluate_repos("acme-docs")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("no changed files", result.stderr)


if __name__ == "__main__":
    unittest.main()
