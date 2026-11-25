"""Tests for classify_change.py (TASK-E00-013, Task 3).

Vocabulary comes from swarm-model-routing.md section 3: classification LIGHT, MEDIUM, HEAVY,
CRITICAL and audit depth LOW, MEDIUM, HIGH. "Tier" is not used (it names the AI pipeline).
The backtest table uses file lists taken from real commits; the SHAs are recorded per row.
"""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "core-skills" / "audit-task" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import classify_change as cc  # noqa: E402
import validate_audit_evidence  # noqa: E402,F401
from workspace_state import Change  # noqa: E402

BE, FE, GW, DOCS, KB, SKILL = (
    "smart5-backend",
    "smart5-frontend",
    "smart5-gateway",
    "smart5-docs",
    "smart5-kb",
    "Smart5-Skill",
)


def changes(*specs: str) -> list[Change]:
    """'repo:path' (modified) or 'repo:path:A|M|D' -> Change objects."""
    out = []
    for spec in specs:
        parts = spec.split(":")
        repo, path = parts[0], parts[1]
        out.append(Change(repo, path, parts[2] if len(parts) > 2 else "M"))
    return out


def classify(*specs: str, lines: dict | None = None):
    return cc.classify(changes(*specs), changed_lines=lines)


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {result.stderr}")
    return result.stdout.strip()


class TestGlob(unittest.TestCase):
    def test_double_star_crosses_directories_and_matches_zero_directories(self):
        self.assertTrue(cc.glob_match("alembic/**", "alembic/versions/0009_x.py"))
        self.assertTrue(cc.glob_match("**/*.md", "README.md"))
        self.assertTrue(cc.glob_match("**/*.md", "a/b/c.md"))
        self.assertFalse(cc.glob_match("**/*.md", "a/b/c.py"))

    def test_single_star_stays_inside_one_segment(self):
        self.assertTrue(cc.glob_match("app/modules/*/models.py", "app/modules/users/models.py"))
        self.assertFalse(cc.glob_match("app/modules/*/models.py", "app/modules/users/sub/models.py"))

    def test_exact_names_and_special_characters(self):
        self.assertTrue(cc.glob_match("pyproject.toml", "pyproject.toml"))
        self.assertFalse(cc.glob_match("pyproject.toml", "xpyproject.toml"))
        self.assertFalse(cc.glob_match("pyproject.toml", "pyproject_toml"))
        self.assertTrue(cc.glob_match("docs/**", "docs/Tiếng Việt (bản 1).md"))


class TestClasses(unittest.TestCase):
    def test_vocabulary_and_depth_mapping(self):
        self.assertEqual(cc.CLASS_ORDER, ["LIGHT", "MEDIUM", "HEAVY", "CRITICAL"])
        self.assertEqual(cc.audit_depth_for("LIGHT"), "LOW")
        self.assertEqual(cc.audit_depth_for("MEDIUM"), "MEDIUM")
        self.assertEqual(cc.audit_depth_for("HEAVY"), "HIGH")
        self.assertEqual(cc.audit_depth_for("CRITICAL"), "HIGH")

    def test_effective_classification_never_goes_down(self):
        self.assertEqual(cc.effective_classification("LIGHT", "HEAVY"), "HEAVY")
        self.assertEqual(cc.effective_classification("CRITICAL", "MEDIUM"), "CRITICAL")
        self.assertEqual(cc.effective_classification("", "MEDIUM"), "MEDIUM")
        self.assertEqual(cc.effective_classification("medium", "light"), "MEDIUM")
        self.assertEqual(cc.effective_classification("bogus", "LIGHT"), "LIGHT")


class TestCritical(unittest.TestCase):
    def test_each_sensitive_backend_path_is_critical(self):
        for path in [
            "alembic/versions/0010_x.py",
            "app/modules/auth/service.py",
            "app/modules/users/purge_service.py",
            "app/modules/audit/service.py",
            "app/modules/evidence/service.py",
            "app/modules/jobs/service.py",
            "app/modules/cycles/models.py",
            "app/modules/cycles/policy.py",
            "app/db/base.py",
            "app/cli/seed_bootstrap_admins.py",
            "app/core/config.py",
            "app/core/database.py",
            "app/core/errors.py",
            "app/main.py",
            "app/api/v1/router.py",
            "app/api/v1/endpoints/auth.py",
            "app/api/v1/endpoints/organizations.py",
            "pyproject.toml",
            "uv.lock",
            "Dockerfile",
            ".env.example",
            ".github/workflows/ci.yml",
        ]:
            with self.subTest(path=path):
                result = classify(f"{BE}:{path}")
                self.assertEqual(result.classification, "CRITICAL", result.risk_signals)
                self.assertEqual(result.audit_depth, "HIGH")

    def test_each_sensitive_frontend_path_is_critical(self):
        for path in [
            "src/features/auth/LoginPage.tsx",
            "src/features/rbac/permissions.ts",
            "src/features/users/UsersPage.tsx",
            "src/features/support-grants/SupportGrantsPage.tsx",
            "src/lib/api-client.ts",
            "src/components/auth/ProtectedRoute.tsx",
            "src/app/router.tsx",
            "package.json",
            "package-lock.json",
            "nginx.conf",
            ".github/workflows/ci.yml",
        ]:
            with self.subTest(path=path):
                self.assertEqual(classify(f"{FE}:{path}").classification, "CRITICAL")

    def test_gateway_is_critical_except_its_readme(self):
        self.assertEqual(classify(f"{GW}:compose.yaml").classification, "CRITICAL")
        self.assertEqual(classify(f"{GW}:traefik/dynamic.yml").classification, "CRITICAL")
        # The plan names README.md only as the gateway exception to CRITICAL, not as a LIGHT file.
        self.assertEqual(classify(f"{GW}:README.md").classification, "MEDIUM")

    def test_deleted_or_renamed_away_sensitive_file_still_counts(self):
        deleted = cc.classify([Change(BE, "app/modules/auth/old.py", "D")])
        renamed = cc.classify([Change(BE, "app/utils/helpers.py", "R", old_path="app/modules/users/helpers.py")])
        self.assertEqual(deleted.classification, "CRITICAL")
        self.assertEqual(renamed.classification, "CRITICAL")

    def test_route_decorator_and_principal_dependency_lines_are_critical(self):
        base = f"{BE}:app/api/v1/endpoints/cycles.py"
        route = classify(base, lines={(BE, "app/api/v1/endpoints/cycles.py"): ['@router.post("/x")']})
        principal = classify(
            base,
            lines={(BE, "app/api/v1/endpoints/cycles.py"): ["    principal: Annotated[Principal, Depends(get_current_principal)],"]},
        )
        self.assertEqual(route.classification, "CRITICAL")
        self.assertEqual(principal.classification, "CRITICAL")

    def test_session_dependency_alone_is_not_an_authorization_change(self):
        result = classify(
            f"{BE}:app/api/v1/endpoints/cycles.py",
            lines={(BE, "app/api/v1/endpoints/cycles.py"): ["    db: Annotated[AsyncSession, Depends(get_db_session)],"]},
        )
        self.assertEqual(result.classification, "MEDIUM")

    def test_new_audit_target_type_literal_is_critical(self):
        result = classify(
            f"{BE}:app/modules/cycles/service.py",
            lines={(BE, "app/modules/cycles/service.py"): ['        target_type="review_cycle",']},
        )
        self.assertEqual(result.classification, "CRITICAL")
        self.assertTrue(any("target_type" in s["reason"] for s in result.risk_signals))

    def test_frontend_storage_and_markup_lines_are_critical(self):
        for line in ["localStorage.setItem('k', v)", "sessionStorage.clear()", "document.cookie = x", "<div dangerouslySetInnerHTML={x} />", "const refresh_token = t"]:
            with self.subTest(line=line):
                result = classify(f"{FE}:src/features/organizations/OrgPage.tsx", lines={(FE, "src/features/organizations/OrgPage.tsx"): [line]})
                self.assertEqual(result.classification, "CRITICAL")

    def test_line_rules_apply_to_their_own_repository_and_folder_only(self):
        result = classify(
            f"{BE}:tests/test_x.py",
            lines={(BE, "tests/test_x.py"): ["    @router.post('/x')", "    with_for_update", 'target_type="x"']},
        )
        self.assertEqual(result.classification, "MEDIUM")
        self.assertFalse(result.requires_pg_evidence)


class TestPostgresEvidence(unittest.TestCase):
    def test_pg_paths_require_evidence_and_imply_at_least_heavy(self):
        for path in [
            "tests/test_migrations.py",
            "tests/test_sec_rbac_matrix_http.py",
            "tests/test_google_oidc.py",
            "tests/test_role_assignment_concurrency.py",
            "tests/test_account_purge_pg.py",
            "tests/helpers/sqlite_harness.py",
            "tests/conftest.py",
        ]:
            with self.subTest(path=path):
                result = classify(f"{BE}:{path}")
                self.assertTrue(result.requires_pg_evidence)
                self.assertEqual(result.classification, "HEAVY")
                self.assertEqual(result.audit_depth, "HIGH")

    def test_postgres_specific_lines_in_production_code_require_evidence(self):
        for line in [
            "select(User).with_for_update(skip_locked=True)",
            "async with session.begin_nested():",
            "func.pg_advisory_xact_lock(func.hashtext(key))",
            'Index("ix", "c", postgresql_where=text("x"))',
            "from sqlalchemy.dialects.postgresql import JSONB",
            "@compiles(Check, 'postgresql')",
            "INSERT ... ON CONFLICT (code) DO NOTHING",
            "RAISE EXCEPTION 'nulls present'",
            'create_async_engine(url, isolation_level="AUTOCOMMIT")',
        ]:
            with self.subTest(line=line):
                result = classify(
                    f"{BE}:app/modules/cycles/service.py",
                    lines={(BE, "app/modules/cycles/service.py"): [line]},
                )
                self.assertTrue(result.requires_pg_evidence, line)
                self.assertIn(result.classification, {"HEAVY", "CRITICAL"})

    def test_a_non_backend_repository_never_requires_postgres_evidence(self):
        result = classify(f"{FE}:src/lib/api-client.ts", lines={(FE, "src/lib/api-client.ts"): ["JSONB with_for_update"]})
        self.assertFalse(result.requires_pg_evidence)

    def test_plain_backend_change_does_not_require_postgres(self):
        self.assertFalse(classify(f"{BE}:app/modules/cycles/schemas.py").requires_pg_evidence)


class TestHeavy(unittest.TestCase):
    def test_gate_tooling_is_heavy_in_both_trees(self):
        for path in [
            "core-skills/audit-task/scripts/derive_verdict.py",
            "core-skills/pick-task/SKILL.md",
            "core-skills/audit-epic/scripts/verify_task_ledger.py",
            "core-skills/safe-git-pr/scripts/mark_task_done.py",
            "skills/pick-task/scripts/sync_main.py",
        ]:
            with self.subTest(path=path):
                self.assertEqual(classify(f"{SKILL}:{path}").classification, "HEAVY")

    def test_other_skill_files_are_not_automatically_heavy(self):
        self.assertEqual(classify(f"{SKILL}:tests/test_x.py").classification, "MEDIUM")
        self.assertEqual(classify(f"{SKILL}:core-skills/jira-sync/scripts/jira_sync.py").classification, "MEDIUM")

    def test_code_in_two_application_repositories_is_heavy(self):
        result = classify(f"{BE}:app/modules/cycles/schemas.py", f"{FE}:src/features/cycles/types.ts")
        self.assertEqual(result.classification, "HEAVY")
        self.assertEqual(sorted(result.code_repos), [BE, FE])

    def test_markdown_in_a_second_repository_does_not_count_as_code(self):
        result = classify(f"{BE}:app/modules/cycles/schemas.py", f"{GW}:README.md")
        self.assertEqual(result.classification, "MEDIUM")

    def test_more_than_400_changed_code_lines_is_heavy(self):
        path = "app/modules/cycles/service.py"
        big = {(BE, path): ["x = 1"] * 401}
        small = {(BE, path): ["x = 1"] * 400}
        self.assertEqual(classify(f"{BE}:{path}", lines=big).classification, "HEAVY")
        self.assertEqual(classify(f"{BE}:{path}", lines=small).classification, "MEDIUM")

    def test_markdown_lines_do_not_count_toward_the_code_line_limit(self):
        result = classify(f"{BE}:README.md", lines={(BE, "README.md"): ["text"] * 900})
        self.assertNotEqual(result.classification, "HEAVY")


class TestLightAndMedium(unittest.TestCase):
    def test_plain_documentation_is_light(self):
        for spec in [
            f"{DOCS}:README.md",
            f"{DOCS}:agent-work/TASKS.md",
            f"{DOCS}:agent-work/DECISIONS.md",
            f"{DOCS}:requirements/03_Smart5_Foo.md",
            f"{KB}:domains/backend/DOMAIN_PACK.md",
            f"{KB}:GLOSSARY.md",
            f"{SKILL}:README.md",
            f"{SKILL}:CHANGELOG.md",
        ]:
            with self.subTest(spec=spec):
                result = classify(spec)
                self.assertEqual(result.classification, "LIGHT", result.risk_signals)
                self.assertEqual(result.audit_depth, "LOW")

    def test_governance_and_approval_documents_are_not_light(self):
        for spec in [
            f"{DOCS}:specs/SPEC-E04.md",
            f"{DOCS}:governance/APPROVAL_GATES.yaml",
            f"{DOCS}:schemas/audit-report.schema.json",
            f"{DOCS}:agent-work/plans/TASK-E04-001.md",
            f"{DOCS}:agent-work/audits/TASK-E04-001/attempt-001/report.md",
            f"{DOCS}:agent-work/reviews/TASK-E04-001/review-attempt-001.md",
            f"{DOCS}:agent-work/epic-audits/E01/attempt-001/report.md",
            f"{DOCS}:requirements/06_Smart5_Role_Permission_Matrix.md",
            f"{KB}:core/SECURITY_AND_PRIVACY.md",
            f"{KB}:domains/security/DOMAIN_PACK.md",
            f"{KB}:governance/CONFLICT_RESOLUTION.md",
            f"{KB}:KNOWLEDGE_MAP.json",
            f"{KB}:scripts/validate_kb.py",
        ]:
            with self.subTest(spec=spec):
                self.assertEqual(classify(spec).classification, "MEDIUM")

    def test_one_non_light_file_makes_the_whole_change_medium(self):
        self.assertEqual(classify(f"{DOCS}:README.md", f"{DOCS}:specs/SPEC-E04.md").classification, "MEDIUM")

    def test_test_only_backend_change_is_medium(self):
        self.assertEqual(classify(f"{BE}:tests/test_cycles.py").classification, "MEDIUM")

    def test_ordinary_service_module_is_medium(self):
        self.assertEqual(classify(f"{BE}:app/modules/cycles/service.py").classification, "MEDIUM")

    def test_no_changes_is_light_with_an_explicit_signal(self):
        result = cc.classify([])
        self.assertEqual(result.classification, "LIGHT")
        self.assertEqual([s["id"] for s in result.risk_signals], ["NO_CHANGES"])

    def test_highest_class_wins(self):
        result = classify(f"{DOCS}:README.md", f"{BE}:alembic/versions/0010_x.py", f"{SKILL}:core-skills/pick-task/SKILL.md")
        self.assertEqual(result.classification, "CRITICAL")


class TestSignals(unittest.TestCase):
    def test_signals_name_the_rule_repo_path_and_reason(self):
        result = classify(f"{BE}:alembic/versions/0010_x.py")
        signal = next(s for s in result.risk_signals if s["id"] == "CRIT-MIGRATION")
        self.assertEqual(signal["repo"], BE)
        self.assertEqual(signal["path"], "alembic/versions/0010_x.py")
        self.assertTrue(signal["reason"])

    def test_result_is_json_serialisable(self):
        payload = classify(f"{BE}:alembic/versions/0010_x.py").to_dict()
        self.assertEqual(json.loads(json.dumps(payload))["classification"], "CRITICAL")
        self.assertEqual(payload["audit_depth"], "HIGH")
        self.assertTrue(payload["requires_pg_evidence"])


class TestDomainApplicability(unittest.TestCase):
    """The 22 audit domains: which ones a change touches, and an AUTO reason for the rest."""

    def applicability(self, *specs, lines=None):
        return {d["domain"]: d for d in cc.domain_applicability(changes(*specs), lines)}

    def test_names_match_the_validator_canonical_list_in_order(self):
        import validate_audit_evidence as vae

        result = cc.domain_applicability(changes(f"{DOCS}:README.md"))
        self.assertEqual([d["domain"] for d in result], vae.ALL_22_DOMAINS)

    def test_a_documentation_change_applies_only_the_always_domains(self):
        domains = self.applicability(f"{DOCS}:README.md")
        applying = sorted(name for name, d in domains.items() if d["applies"])
        self.assertEqual(applying, ["Maintainability & Hygiene", "Requirements, Traceability & KB Drift"])

    def test_every_not_applicable_domain_has_an_auto_reason_with_its_rule_id(self):
        for name, domain in self.applicability(f"{DOCS}:README.md").items():
            if not domain["applies"]:
                with self.subTest(domain=name):
                    self.assertRegex(domain["reason"], r"^AUTO: .+ \[[A-Z0-9-]+\]$")
                    self.assertTrue(domain["rule_id"])

    def test_applying_domains_name_the_file_that_triggered_them(self):
        domains = self.applicability(f"{BE}:alembic/versions/0010_x.py:A")
        self.assertTrue(domains["Database & Migrations"]["applies"])
        self.assertIn("alembic/versions/0010_x.py", domains["Database & Migrations"]["reason"])
        self.assertTrue(domains["Backup & Recovery"]["applies"])

    def test_code_applies_business_correctness_and_testing_quality(self):
        domains = self.applicability(f"{BE}:app/modules/cycles/schemas.py")
        self.assertTrue(domains["Business Correctness"]["applies"])
        self.assertTrue(domains["Testing Quality"]["applies"])
        self.assertFalse(domains["Database & Migrations"]["applies"])
        self.assertFalse(domains["Frontend UI States"]["applies"])

    def test_documentation_does_not_apply_business_correctness(self):
        self.assertFalse(self.applicability(f"{DOCS}:README.md")["Business Correctness"]["applies"])

    def test_auth_code_applies_authentication_authorization_and_pii(self):
        domains = self.applicability(f"{BE}:app/modules/auth/service.py")
        for name in ["Authentication & Sessions", "Data & Privacy (PII)"]:
            self.assertTrue(domains[name]["applies"], name)

    def test_route_decorator_line_applies_authorization_only_in_the_api_folder(self):
        path = "app/api/v1/endpoints/cycles.py"
        applies = self.applicability(f"{BE}:{path}", lines={(BE, path): ["@router.post('/x')"]})
        plain = self.applicability(f"{BE}:{path}")
        self.assertTrue(applies["Authorization & RBAC"]["applies"])
        self.assertFalse(plain["Authorization & RBAC"]["applies"])

    def test_frontend_components_apply_ui_states_and_accessibility(self):
        domains = self.applicability(f"{FE}:src/features/cycles/CyclePage.tsx")
        self.assertTrue(domains["Frontend UI States"]["applies"])
        self.assertTrue(domains["Accessibility (WCAG 2.1 AA) & UX"]["applies"])

    def test_workflow_and_dependency_files_apply_supply_chain_domains(self):
        domains = self.applicability(f"{BE}:.github/workflows/ci.yml", f"{BE}:uv.lock")
        self.assertTrue(domains["CI & Supply Chain"]["applies"])
        self.assertTrue(domains["Dependencies & Licenses"]["applies"])

    def test_dockerfile_from_line_applies_ci_supply_chain(self):
        domains = self.applicability(f"{BE}:Dockerfile", lines={(BE, "Dockerfile"): ["FROM python:3.12-slim"]})
        self.assertTrue(domains["CI & Supply Chain"]["applies"])
        self.assertTrue(domains["Infrastructure & Containers"]["applies"])

    def test_ai_domains_apply_to_the_jobs_module_only(self):
        domains = self.applicability(f"{BE}:app/modules/jobs/service.py")
        for name in ["AI & Model Security", "AI Quality & Governance", "RAG & Chatbot Provenance"]:
            self.assertTrue(domains[name]["applies"], name)
        quiet = self.applicability(f"{BE}:app/modules/cycles/service.py")
        self.assertFalse(quiet["AI & Model Security"]["applies"])

    def test_gateway_files_apply_infrastructure(self):
        self.assertTrue(self.applicability(f"{GW}:compose.yaml")["Infrastructure & Containers"]["applies"])

    def test_deleted_or_renamed_files_count(self):
        result = {d["domain"]: d for d in cc.domain_applicability([Change(BE, "app/utils/x.py", "R", old_path="alembic/versions/0003_x.py")])}
        self.assertTrue(result["Database & Migrations"]["applies"])

    def test_rules_file_declares_exactly_the_22_domains(self):
        rules = cc.load_rules()
        self.assertEqual(len(rules["domains"]), 22)
        self.assertEqual(len({d["domain"] for d in rules["domains"]}), 22)
        for entry in rules["domains"]:
            self.assertTrue(entry["id"] and entry["domain"], entry)

    def test_result_is_included_in_the_classification_payload_via_the_cli(self):
        out = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "classify_change.py"), "--paths", f"{BE}:alembic/versions/0010_x.py", "--with-domains"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        data = json.loads(out.stdout)
        self.assertEqual(len(data["domains"]), 22)
        self.assertTrue(next(d for d in data["domains"] if d["domain"] == "Database & Migrations")["applies"])


class TestHistoryBacktest(unittest.TestCase):
    """File lists of real commits. A row is (label, paths, expected class, expected PG flag)."""

    ROWS = [
        (
            "E01-004 96387ac",
            [f"{BE}:app/api/v1/endpoints/auth.py:A", f"{BE}:app/api/v1/router.py", f"{BE}:app/core/config.py", f"{BE}:app/core/errors.py",
             f"{BE}:app/modules/auth/__init__.py", f"{BE}:app/modules/auth/email_adapter.py:A", f"{BE}:app/modules/auth/service.py:A",
             f"{BE}:app/modules/auth/tokens.py:A", f"{BE}:tests/test_auth_endpoints.py:A", f"{BE}:tests/test_otp_service.py:A"],
            "CRITICAL",
            False,
        ),
        (
            "E01-010 1d93885 + a94f25a",
            [f"{BE}:alembic/versions/0006_add_student_specialization.py:A", f"{BE}:app/modules/auth/google_oidc.py", f"{BE}:app/modules/auth/schemas.py",
             f"{BE}:app/modules/users/models.py", f"{BE}:tests/test_google_oidc.py", f"{BE}:tests/test_migrations.py",
             f"{FE}:src/features/auth/OnboardingPage.tsx", f"{FE}:src/features/auth/auth-api.ts", f"{FE}:src/features/auth/tdtu-majors.ts:A",
             f"{FE}:tests/google-oidc-onboarding.test.tsx"],
            "CRITICAL",
            True,
        ),
        (
            "E01-011 7519ca9",
            [f"{BE}:app/modules/auth/google_oidc.py", f"{BE}:app/modules/auth/import_service.py", f"{BE}:tests/test_account_import.py",
             f"{BE}:tests/test_google_oidc.py", f"{BE}:tests/test_uc001_uat_sandbox.py"],
            "CRITICAL",
            True,
        ),
        (
            "E02-002 3282cd8",
            [f"{BE}:alembic/versions/0004_organizations_and_rbac.py:A", f"{BE}:app/modules/users/__init__.py", f"{BE}:app/modules/users/constants.py",
             f"{BE}:app/modules/users/models.py", f"{BE}:tests/test_auth_models.py", f"{BE}:tests/test_migrations.py", f"{BE}:tests/test_rbac_models.py:A"],
            "CRITICAL",
            True,
        ),
        (
            "E02-008 28b800f",
            [f"{BE}:app/api/v1/endpoints/auth.py", f"{BE}:app/api/v1/endpoints/organizations.py:A", f"{BE}:app/api/v1/router.py",
             f"{BE}:app/modules/auth/schemas.py", f"{BE}:app/modules/auth/session_service.py", f"{BE}:app/modules/users/exceptions.py",
             f"{BE}:app/modules/users/org_service.py:A", f"{BE}:app/modules/users/schemas.py", f"{BE}:tests/test_auth_me_e02.py:A",
             f"{BE}:tests/test_organizations.py:A", f"{BE}:tests/test_session_endpoints.py", f"{BE}:tests/test_uc001_uat_sandbox.py"],
            "CRITICAL",
            False,
        ),
        (
            "E03-003 42f94ce (paths only)",
            [f"{BE}:app/api/v1/endpoints/cycles.py", f"{BE}:app/modules/cycles/exceptions.py", f"{BE}:app/modules/cycles/schemas.py",
             f"{BE}:app/modules/cycles/service.py", f"{BE}:tests/test_cycle_extensions.py:A"],
            "MEDIUM",
            False,
        ),
        (
            "E03-008 58f81ca + 2b485c5",
            [f"{BE}:alembic/versions/0009_account_purge_and_fk_nullability.py:A", f"{BE}:app/cli/purge_deactivated_users.py:A", f"{BE}:app/core/config.py",
             f"{BE}:app/modules/audit/constants.py", f"{BE}:app/modules/auth/__init__.py", f"{BE}:app/modules/cycles/models.py",
             f"{BE}:app/modules/cycles/schemas.py", f"{BE}:app/modules/users/models.py", f"{BE}:app/modules/users/purge_service.py:A",
             f"{BE}:app/modules/users/service.py", f"{BE}:tests/helpers/sqlite_harness.py", f"{BE}:tests/test_account_purge.py:A",
             f"{BE}:tests/test_account_purge_pg.py:A", f"{BE}:tests/test_import_isolation.py:A", f"{BE}:tests/test_migrations.py",
             f"{FE}:src/features/support-grants/SupportGrantsPage.tsx", f"{FE}:src/features/support-grants/types.ts"],
            "CRITICAL",
            True,
        ),
        (
            "E00-012 15e24a6",
            [f"{SKILL}:core-skills/pick-task/scripts/sync_main.py", f"{SKILL}:skills/pick-task/scripts/sync_main.py", f"{SKILL}:tests/test_status_and_branch_flow.py"],
            "HEAVY",
            False,
        ),
        (
            "E03-008 KB a1342fb",
            [f"{KB}:KNOWLEDGE_MAP.json", f"{KB}:domains/backend/DOMAIN_PACK.md", f"{KB}:domains/security/DOMAIN_PACK.md"],
            "MEDIUM",
            False,
        ),
    ]

    def test_path_backtest_matches_the_expected_class_and_postgres_flag(self):
        for label, specs, expected_class, expected_pg in self.ROWS:
            with self.subTest(task=label):
                result = classify(*specs)
                self.assertEqual(result.classification, expected_class, result.risk_signals)
                self.assertEqual(result.requires_pg_evidence, expected_pg, result.risk_signals)

    def test_e03_003_becomes_critical_once_its_changed_lines_are_read(self):
        """42f94ce added two @router.post routes using get_current_principal and two target_type literals."""
        endpoint = (BE, "app/api/v1/endpoints/cycles.py")
        service = (BE, "app/modules/cycles/service.py")
        lines = {
            endpoint: ['@router.post(', "    db: Annotated[AsyncSession, Depends(get_db_session)],", "    principal: Annotated[Principal, Depends(get_current_principal)],"],
            service: ['        target_type="review_cycle",'],
        }
        specs = self.ROWS[5][1]
        result = classify(*specs, lines=lines)
        self.assertEqual(result.classification, "CRITICAL")
        self.assertFalse(result.requires_pg_evidence)


class TestChangedLines(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name) / "smart5-backend"
        self.repo.mkdir()
        git(self.repo, "init", "-b", "main")
        git(self.repo, "config", "user.name", "T")
        git(self.repo, "config", "user.email", "t@t.local")
        (self.repo / "app").mkdir()
        (self.repo / "app" / "a.py").write_text("keep = 1\nold = 2\n", encoding="utf-8")
        (self.repo / "gone.py").write_text("bye = 1\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "base")
        self.base = git(self.repo, "rev-parse", "HEAD")

    def commit_work(self) -> str:
        git(self.repo, "switch", "-c", "task")
        (self.repo / "app" / "a.py").write_text("keep = 1\nnew = 3\n", encoding="utf-8")
        (self.repo / "gone.py").unlink()
        (self.repo / "Tiếng Việt.py").write_text('target_type="x"\n', encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "work")
        return git(self.repo, "rev-parse", "HEAD")

    def test_committed_lines_include_added_removed_and_unicode_paths(self):
        head = self.commit_work()
        lines = cc.committed_changed_lines(self.repo, self.base, head)
        self.assertEqual(sorted(lines["app/a.py"]), ["new = 3", "old = 2"])
        self.assertEqual(lines["gone.py"], ["bye = 1"])
        self.assertEqual(lines["Tiếng Việt.py"], ['target_type="x"'])

    def test_worktree_lines_cover_tracked_edits_and_untracked_files(self):
        (self.repo / "app" / "a.py").write_text("keep = 1\nedited = 9\n", encoding="utf-8")
        (self.repo / "fresh.py").write_text("one\ntwo\n", encoding="utf-8")
        lines = cc.worktree_changed_lines(self.repo)
        self.assertEqual(sorted(lines["app/a.py"]), ["edited = 9", "old = 2"])
        self.assertEqual(lines["fresh.py"], ["one", "two"])

    def test_collect_changes_merges_committed_and_worktree_work(self):
        self.commit_work()
        (self.repo / "late.py").write_text("late = 1\n", encoding="utf-8")
        found, lines, warnings = cc.collect_changes(Path(self.tmp.name), [self.repo.name], base=self.base, include_worktree=True)
        paths = {c.path for c in found}
        self.assertTrue({"app/a.py", "gone.py", "Tiếng Việt.py", "late.py"} <= paths)
        self.assertEqual(warnings, [])
        self.assertIn((self.repo.name, "late.py"), lines)

    def test_collect_changes_without_a_resolvable_base_warns_and_skips(self):
        found, _lines, warnings = cc.collect_changes(Path(self.tmp.name), [self.repo.name], base="")
        # The fixture has a local `main` equal to HEAD, so merge-base resolves and nothing changed.
        self.assertEqual(found, [])
        self.assertEqual(warnings, [])
        found, _lines, warnings = cc.collect_changes(Path(self.tmp.name), ["does-not-exist"])
        self.assertEqual(found, [])
        self.assertTrue(any("does-not-exist" in w for w in warnings))


class TestReviewFixes(unittest.TestCase):
    def applies(self, domain, *specs, related=()):
        result = {d["domain"]: d for d in cc.domain_applicability(changes(*specs), None, None, related=changes(*related))}
        return result[domain]["applies"]

    def test_the_auth_dependency_module_applies_the_authorization_domain(self):
        self.assertTrue(self.applies("Authorization & RBAC", f"{BE}:app/modules/auth/dependencies.py"))

    def test_application_wiring_and_the_error_envelope_apply_the_api_domain(self):
        self.assertTrue(self.applies("API & Contract Compatibility", f"{BE}:app/main.py"))
        self.assertTrue(self.applies("API & Contract Compatibility", f"{BE}:app/core/errors.py"))

    def test_an_importer_of_a_changed_file_makes_the_domains_it_matches_apply(self):
        specs = (f"{BE}:app/modules/cycles/service.py",)
        self.assertFalse(self.applies("API & Contract Compatibility", *specs))
        related = (f"{BE}:app/api/v1/endpoints/cycles.py",)
        self.assertTrue(self.applies("API & Contract Compatibility", *specs, related=related))

    def test_the_reason_names_the_importer(self):
        result = cc.domain_applicability(
            changes(f"{BE}:app/modules/cycles/service.py"), None, None, related=changes(f"{BE}:app/api/v1/endpoints/cycles.py")
        )
        api = next(d for d in result if d["domain"] == "API & Contract Compatibility")
        self.assertIn("imports a changed file", api["reason"])
        self.assertIn("app/api/v1/endpoints/cycles.py", api["reason"])


class TestCollectChangesFixes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repo = self.root / "smart5-backend"
        (self.repo / "app" / "modules" / "auth").mkdir(parents=True)
        git(self.repo, "init", "-b", "main")
        git(self.repo, "config", "user.name", "T")
        git(self.repo, "config", "user.email", "t@t.local")
        (self.repo / "app" / "modules" / "auth" / "service.py").write_text("x = 1\n" * 30, encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "base")
        git(self.repo, "switch", "-c", "task")

    def test_a_repository_named_with_a_trailing_slash_or_dot_prefix_gives_the_same_result(self):
        (self.repo / "app" / "modules" / "cycles").mkdir()
        (self.repo / "app" / "modules" / "cycles" / "service.py").write_text("with_for_update()\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "work")
        results = []
        for name in ("smart5-backend", "smart5-backend/", "./smart5-backend"):
            found, lines, _warnings = cc.collect_changes(self.root, [name])
            results.append((sorted((c.repo, c.path) for c in found), sorted(lines)))
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0], results[2])
        self.assertIn(("smart5-backend", "app/modules/cycles/service.py"), results[0][1])

    def test_an_uncommitted_edit_of_a_moved_file_keeps_the_old_path(self):
        (self.repo / "app" / "utils").mkdir()
        git(self.repo, "mv", "app/modules/auth/service.py", "app/utils/service.py")
        git(self.repo, "commit", "-m", "move")
        (self.repo / "app" / "utils" / "service.py").write_text("x = 2\n" * 30, encoding="utf-8")
        found, _lines, _warnings = cc.collect_changes(self.root, ["smart5-backend"], include_worktree=True)
        moved = next(c for c in found if c.path == "app/utils/service.py")
        self.assertEqual(moved.old_path, "app/modules/auth/service.py")
        self.assertEqual(cc.classify(found, {}).classification, "CRITICAL")


class TestCommandLine(unittest.TestCase):
    def run_cli(self, *args: str):
        return subprocess.run([sys.executable, str(SCRIPTS_DIR / "classify_change.py"), *args], capture_output=True, text=True, check=False)

    def test_paths_mode_prints_json(self):
        result = self.run_cli("--paths", f"{BE}:alembic/versions/0010_x.py", f"{DOCS}:README.md")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["classification"], "CRITICAL")
        self.assertEqual(data["audit_depth"], "HIGH")
        self.assertTrue(data["requires_pg_evidence"])

    def test_paths_mode_accepts_a_change_type_and_a_declared_class(self):
        result = self.run_cli("--paths", f"{DOCS}:README.md", "--declared", "HEAVY")
        data = json.loads(result.stdout)
        self.assertEqual(data["classification_computed"], "LIGHT")
        self.assertEqual(data["classification_declared"], "HEAVY")
        self.assertEqual(data["classification"], "HEAVY")
        self.assertEqual(data["audit_depth"], "HIGH")

    def test_git_mode_reads_a_real_branch(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "smart5-backend"
            repo.mkdir()
            git(repo, "init", "-b", "main")
            git(repo, "config", "user.name", "T")
            git(repo, "config", "user.email", "t@t.local")
            (repo / "README.md").write_text("x\n", encoding="utf-8")
            git(repo, "add", "-A")
            git(repo, "commit", "-m", "base")
            base = git(repo, "rev-parse", "HEAD")
            git(repo, "switch", "-c", "task")
            (repo / "alembic" / "versions").mkdir(parents=True)
            (repo / "alembic" / "versions" / "0010_x.py").write_text("x = 1\n", encoding="utf-8")
            git(repo, "add", "-A")
            git(repo, "commit", "-m", "work")
            result = self.run_cli("--workspace", tmp, "--repos", "smart5-backend", "--base", base)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["classification"], "CRITICAL")

    def test_head_option_classifies_an_older_range_instead_of_the_current_head(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "smart5-backend"
            repo.mkdir()
            git(repo, "init", "-b", "main")
            git(repo, "config", "user.name", "T")
            git(repo, "config", "user.email", "t@t.local")
            (repo / "README.md").write_text("x\n", encoding="utf-8")
            git(repo, "add", "-A")
            git(repo, "commit", "-m", "base")
            base = git(repo, "rev-parse", "HEAD")
            (repo / "alembic" / "versions").mkdir(parents=True)
            (repo / "alembic" / "versions" / "0010_x.py").write_text("x = 1\n", encoding="utf-8")
            git(repo, "add", "-A")
            git(repo, "commit", "-m", "migration")
            first = git(repo, "rev-parse", "HEAD")
            (repo / "README.md").write_text("y\n", encoding="utf-8")
            git(repo, "add", "-A")
            git(repo, "commit", "-m", "readme")
            only_first = json.loads(self.run_cli("--workspace", tmp, "--repos", "smart5-backend", "--base", base, "--head", first).stdout)
            only_second = json.loads(self.run_cli("--workspace", tmp, "--repos", "smart5-backend", "--base", first).stdout)
            self.assertEqual(only_first["classification"], "CRITICAL")
            self.assertEqual(only_first["changed_files"], 1)
            self.assertEqual(only_second["classification"], "MEDIUM")
            self.assertEqual(only_second["changed_files"], 1)

    def test_unknown_head_is_reported_as_a_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "smart5-backend"
            repo.mkdir()
            git(repo, "init", "-b", "main")
            git(repo, "config", "user.name", "T")
            git(repo, "config", "user.email", "t@t.local")
            (repo / "a.txt").write_text("x\n", encoding="utf-8")
            git(repo, "add", "-A")
            git(repo, "commit", "-m", "base")
            data = json.loads(self.run_cli("--workspace", tmp, "--repos", "smart5-backend", "--head", "deadbeef").stdout)
            self.assertTrue(any("deadbeef" in w for w in data["warnings"]), data["warnings"])

    def test_missing_input_exits_two(self):
        self.assertEqual(self.run_cli().returncode, 2)

    def test_invalid_declared_class_exits_two(self):
        result = self.run_cli("--paths", f"{DOCS}:README.md", "--declared", "SUPER")
        self.assertEqual(result.returncode, 2)
        self.assertIn("SUPER", result.stderr)

    def test_malformed_path_argument_exits_two(self):
        self.assertEqual(self.run_cli("--paths", "no-colon-here").returncode, 2)


class TestRulesFile(unittest.TestCase):
    def test_rules_file_loads_and_declares_every_section(self):
        rules = cc.load_rules()
        for key in ["classes", "audit_depth", "critical_paths", "critical_lines", "pg_paths", "pg_lines", "heavy", "light"]:
            self.assertIn(key, rules)
        self.assertEqual(rules["classes"], cc.CLASS_ORDER)

    def test_every_rule_has_an_id_and_a_reason(self):
        rules = cc.load_rules()
        seen = set()
        for section in ["critical_paths", "critical_lines", "pg_paths", "pg_lines"]:
            for rule in rules[section]:
                self.assertTrue(rule["id"] and rule["reason"], rule)
                self.assertNotIn(rule["id"], seen, f"duplicate rule id {rule['id']}")
                seen.add(rule["id"])


class TestCriticalFilesReachASecurityDomain(unittest.TestCase):
    """A file the classifier rates CRITICAL must not leave every security-related domain not applicable."""

    @staticmethod
    def sample(pattern: str) -> str:
        if "*" not in pattern:
            return pattern
        path = pattern.replace("**/", "x/").replace("**", "x").replace("*", "x")
        return path if path.rsplit(".", 1)[-1] in ("py", "ts", "tsx", "json", "yml", "yaml", "toml") else path + ".py"

    def test_every_critical_path_pattern_applies_a_domain_beyond_the_baseline(self):
        rules = cc.load_rules()
        baseline = {d["domain"] for d in rules["domains"] if d["always"] or d["any_code"]}
        gaps = []
        for rule in rules["critical_paths"]:
            repo = rule["repo"] if rule["repo"] != "*" else BE
            for pattern in rule["patterns"]:
                result = cc.domain_applicability([Change(repo, self.sample(pattern), "M")])
                if not any(d["applies"] and d["domain"] not in baseline for d in result):
                    gaps.append(f"{rule['id']} {repo}:{pattern}")
        self.assertEqual(gaps, [])

    def test_password_reset_and_seeding_commands_apply_authentication_authorization_and_pii(self):
        result = {d["domain"]: d["applies"] for d in cc.domain_applicability([Change(BE, "app/cli/reset_password.py", "M")])}
        for domain in ("Authentication & Sessions", "Authorization & RBAC", "Data & Privacy (PII)"):
            self.assertTrue(result[domain], domain)


class TestWithDomainsSeesImporters(unittest.TestCase):
    def test_the_command_line_marks_a_domain_reached_through_an_importer(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "smart5-backend"
            (repo / "app" / "api" / "v1" / "endpoints").mkdir(parents=True)
            (repo / "app" / "modules" / "cycles").mkdir(parents=True)
            git(repo, "init", "-b", "main")
            git(repo, "config", "user.name", "T")
            git(repo, "config", "user.email", "t@t.local")
            (repo / "app" / "api" / "v1" / "endpoints" / "cycles.py").write_text("from app.modules.cycles.service import run\n", encoding="utf-8")
            (repo / "app" / "modules" / "cycles" / "service.py").write_text("def run():\n    pass\n", encoding="utf-8")
            git(repo, "add", "-A")
            git(repo, "commit", "-m", "base")
            git(repo, "switch", "-c", "task")
            (repo / "app" / "modules" / "cycles" / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
            git(repo, "add", "-A")
            git(repo, "commit", "-m", "work")
            out = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "classify_change.py"), "--workspace", tmp, "--repos", "smart5-backend", "--with-domains"],
                capture_output=True, text=True, check=False,
            )
        self.assertEqual(out.returncode, 0, out.stderr)
        api = next(d for d in json.loads(out.stdout)["domains"] if d["domain"] == "API & Contract Compatibility")
        self.assertTrue(api["applies"], api)


if __name__ == "__main__":
    unittest.main()
