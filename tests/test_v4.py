"""v4 integration tests: offline local Git fixtures, no GitHub and no external AI."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

BASE = Path(__file__).resolve().parents[1]
PROBE = BASE / 'core-skills/project-init/scripts/project_probe.py'
WRITER = BASE / 'core-skills/project-init/scripts/context_writer.py'
DISCOVER = BASE / 'core-skills/project-skill-creator/scripts/discover_workflows.py'
CREATE = BASE / 'core-skills/project-skill-creator/scripts/create_skill.py'
ADAPT = BASE / 'core-skills/project-skill-creator/scripts/link_project_skills.py'
PUSH = BASE / 'core-skills/safe-git-pr/scripts/safe_push.py'
ATOMIC_CLAIM = BASE / 'core-skills/pick-task/scripts/atomic_claim.py'
TASK_VALIDATOR = BASE / 'core-skills/pick-task/scripts/task_validator.py'
AUDIT_RUNNER = BASE / 'core-skills/audit-task/scripts/audit_runner.py'


def call(*args, cwd=None, env=None):
    return subprocess.run(list(args), cwd=cwd, env=env, text=True, capture_output=True, check=False)


def git(*args, cwd=None):
    p = call('git', *args, cwd=cwd)
    if p.returncode:
        raise AssertionError(p.stderr)
    return p.stdout.strip()


class ProjectV4Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.ws = Path(self.temp.name) / 'multi'
        self.ws.mkdir()
        self.repo = self.ws / 'apps' / 'business' / 'nested' / 'project' / 'very-deep' / 'api'
        self.repo.parent.mkdir(parents=True)
        git('init', '-b', 'main', str(self.repo))
        git('config', 'user.name', 'Fixture', cwd=self.repo)
        git('config', 'user.email', 'fixture@local.test', cwd=self.repo)
        (self.repo / 'knowledge-base').mkdir()
        (self.repo / 'knowledge-base' / 'spec.md').write_text('# API Requirements\n')
        (self.repo / 'package.json').write_text(json.dumps({'scripts': {'test': 'echo test', 'deploy': 'echo deploy'}, 'devDependencies': {'@playwright/test':'1.0'}}))
        (self.repo / 'main.ts').write_text('console.log("ok")\n')
        git('add', '--all', cwd=self.repo)
        git('commit', '-m', 'chore: fixture', cwd=self.repo)

    def probe(self, *opts):
        p = call(sys.executable, str(PROBE), '--workspace', str(self.ws), *opts)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def inventory_file(self):
        path = self.ws / 'tmp-inventory.json'
        p = call(sys.executable, str(PROBE), '--workspace', str(self.ws), '--output', str(path))
        self.assertEqual(p.returncode, 0, p.stderr)
        return path

    def writer(self, inv, *opts):
        return call(sys.executable, str(WRITER), '--inventory', str(inv), '--workspace', str(self.ws), *opts)

    def test_nested_repo_discovered_without_shallow_limit(self):
        value = self.probe()
        self.assertEqual(value['repository_count_discovered'], 1)
        self.assertEqual(value['repositories'][0]['name'], 'api')
        self.assertIn('knowledge-base/', value['repositories'][0]['documentation_entrypoints'])
        self.assertIn('typescript', value['repositories'][0]['source_inventory']['language_file_counts'])

    def test_create_non_destructive_context_and_idempotence(self):
        (self.repo / 'AGENTS.md').write_text('USER INSTRUCTIONS: keep untouched\n')
        inv = self.inventory_file()
        first = self.writer(inv, '--write')
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual((self.repo / 'AGENTS.md').read_text(), 'USER INSTRUCTIONS: keep untouched\n')
        self.assertTrue((self.repo / '.agent-context/knowledge-map.md').exists())
        self.assertTrue((self.repo / '.agent-context/index.generated.md').exists())
        (self.repo / '.agent-context/architecture.md').write_text('Reviewed architecture written by developer\n')
        second = self.writer(inv, '--write')
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual((self.repo / '.agent-context/architecture.md').read_text(), 'Reviewed architecture written by developer\n')
        action = json.loads(second.stdout)['actions']
        self.assertTrue(any(x['action'] == 'UNCHANGED' for x in action))
        self.assertTrue(any(x['action'] == 'PRESERVED_EXISTING' for x in action))

    def test_status_stale_after_commit(self):
        inv = self.inventory_file()
        self.assertEqual(self.writer(inv, '--write').returncode, 0)
        (self.repo / 'main.ts').write_text('console.log("changed")')
        git('add', 'main.ts', cwd=self.repo)
        git('commit', '-m', 'fix: modify', cwd=self.repo)
        newer = self.ws / 'new-inventory.json'
        p = call(sys.executable, str(PROBE), '--workspace', str(self.ws), '--output', str(newer))
        self.assertEqual(p.returncode, 0, p.stderr)
        status = self.writer(newer, '--status')
        self.assertEqual(status.returncode, 0, status.stderr)
        acts = json.loads(status.stdout)['actions']
        self.assertTrue(any(x['action']=='STALE_HEAD_SHA' for x in acts))

    def test_repo_selector_and_unknown_fails(self):
        self.assertEqual(self.probe('--repo', 'api')['repository_count_selected'], 1)
        bad = call(sys.executable, str(PROBE), '--workspace', str(self.ws), '--repo', 'missing')
        self.assertNotEqual(bad.returncode, 0)

    def test_generated_context_does_not_invalidate_itself(self):
        inv = self.inventory_file()
        self.assertEqual(self.writer(inv, '--write').returncode, 0)
        new_inv = self.ws / 'another-inventory.json'
        p = call(sys.executable, str(PROBE), '--workspace', str(self.ws), '--output', str(new_inv))
        self.assertEqual(p.returncode, 0, p.stderr)
        status = self.writer(new_inv, '--status')
        self.assertEqual(status.returncode, 0, status.stderr)
        acts = json.loads(status.stdout)['actions']
        self.assertFalse(any(a['action'].startswith('STALE_') for a in acts))
        # A local source modification invalidates the worktree fingerprint even with unchanged HEAD.
        (self.repo / 'main.ts').write_text('console.log("modified but not committed")')
        newer = self.ws / 'third-inventory.json'
        p = call(sys.executable, str(PROBE), '--workspace', str(self.ws), '--output', str(newer))
        self.assertEqual(p.returncode, 0, p.stderr)
        status = self.writer(newer, '--status')
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertTrue(any(a['action']=='STALE_WORKTREE_FILES' for a in json.loads(status.stdout)['actions']))

    def test_scaffold_symlinked_agents_dir_is_blocked(self):
        (self.repo / '.agents').symlink_to(self.ws, target_is_directory=True)
        plan = self.ws / 'plan.json'
        plan.write_text(json.dumps({'name':'inspect-service','purpose':'Inspect local service',
                                    'evidence':['package.json']}))
        p = call(sys.executable, str(CREATE), '--repo', str(self.repo), '--plan', str(plan),
                 '--name','inspect-service','--approved')
        self.assertEqual(p.returncode, 2)
        self.assertIn('conflicts', p.stderr)

    def test_workflow_proposals_not_installed(self):
        p = call(sys.executable, str(DISCOVER), '--repo', str(self.repo))
        self.assertEqual(p.returncode, 0, p.stderr)
        item = json.loads(p.stdout)
        names = {c['name'] for c in item['candidates']}
        self.assertTrue({'project-test', 'verify-e2e', 'deploy-workflow'} <= names)
        self.assertFalse((self.repo / '.agents/skills').exists())
        self.assertTrue(all(not c['commands_verified'] for c in item['candidates']))

    def test_creator_approval_and_no_overwrites(self):
        plan = self.ws / 'approved-plan.json'
        plan.write_text(json.dumps({'name': 'test-local-api', 'purpose': 'Verify API locally',
                                    'risk': 'low', 'steps': ['Inspect test scripts', 'Run safe local checks'],
                                    'evidence': ['package.json', 'knowledge-base/spec.md']}))
        args = (sys.executable, str(CREATE), '--repo', str(self.repo), '--plan', str(plan), '--name', 'test-local-api')
        missing = call(*args)
        self.assertEqual(missing.returncode, 2)
        self.assertFalse((self.repo / '.agents').exists())
        dry = call(*args, '--approved', '--dry-run')
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertFalse((self.repo / '.agents').exists())
        done = call(*args, '--approved')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue((self.repo / '.agents/skills/test-local-api/SKILL.md').exists())
        again = call(*args, '--approved')
        self.assertEqual(again.returncode, 2)

    def test_project_skill_adapters_are_relative_and_non_overwriting(self):
        skill = self.repo / '.agents/skills/local-tests'
        skill.mkdir(parents=True)
        (skill / 'SKILL.md').write_text('---\nname: local-tests\ndescription: Tests locally\n---\nUse local checks\n')
        cmd = (sys.executable, str(ADAPT), '--repo', str(self.repo))
        dry = call(*cmd, '--dry-run')
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertFalse((self.repo / '.claude').exists())
        done = call(*cmd)
        self.assertEqual(done.returncode, 0, done.stderr)
        for rel in ('.claude/skills/local-tests', '.github/skills/local-tests'):
            p = self.repo / rel
            self.assertTrue(p.is_symlink())
            self.assertFalse(p.readlink().is_absolute())
            self.assertEqual(p.resolve(), skill)
        again = call(*cmd)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertTrue(all(a['status']=='SKIP_EXISTS' for a in json.loads(again.stdout)['actions']))

    def test_git_policy_and_dirty_tree_block(self):
        bare = self.ws / 'upstream.git'
        git('init', '--bare', '-b', 'main', str(bare))
        git('remote', 'add', 'origin', str(bare), cwd=self.repo)
        git('push', 'origin', 'main', cwd=self.repo)
        git('switch', '-c', 'feat/unsafe-test', cwd=self.repo)
        (self.repo / 'untracked.env').write_text('DUMMY_ONLY=do_not_publish')
        p = call(sys.executable, str(PUSH), '--repo', str(self.repo), '--base', 'main', '--dry-run')
        self.assertEqual(p.returncode, 2)
        self.assertIn('dirty', p.stderr)
        (self.repo / 'untracked.env').unlink()
        git('switch', '-c', 'release/v1', cwd=self.repo)
        p = call(sys.executable, str(PUSH), '--repo', str(self.repo), '--base', 'main', '--dry-run')
        self.assertEqual(p.returncode, 2)
        self.assertIn('protected', p.stderr)

    def test_installer_links_global_skills_and_backs_up(self):
        home = Path(self.temp.name) / 'home'
        home.mkdir()
        env = dict(os.environ, HOME=str(home))
        args = ('bash', str(BASE/'install.sh'))
        dry = call(*args, '--dry-run', env=env)
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertFalse((home / '.agents').exists())
        actual = call(*args, env=env)
        self.assertEqual(actual.returncode, 0, actual.stderr)
        all_skills = ('project-init', 'project-skill-creator', 'code-audit', 'code-review', 'safe-git-pr', 'project-orchestrator', 'pick-task', 'audit-task')
        for target in ('/.agents/skills', '/.claude/skills', '/.gemini/config/skills', '/.gemini/antigravity-cli/skills'):
            for skill in all_skills:
                path = Path(str(home) + target) / skill
                self.assertTrue(path.exists())
                self.assertTrue((path/'SKILL.md').is_file())
        change = call(*args, '--force', env=env)
        self.assertEqual(change.returncode, 0, change.stderr)
        self.assertTrue((home/'.local/state/billy-skill').exists())

    def test_atomic_claim_concurrency(self):
        claims_dir = self.ws / 'claims'
        # 1. Member alice claims task
        res1 = call(sys.executable, str(ATOMIC_CLAIM), '--claims-dir', str(claims_dir),
                    '--task-id', 'TASK-TEST-001', '--member-id', 'alice', '--action', 'claim')
        self.assertEqual(res1.returncode, 0, res1.stderr)
        data1 = json.loads(res1.stdout)
        self.assertTrue(data1['success'])
        self.assertEqual(data1['status'], 'CLAIMED')

        # 2. Member carol attempts to claim same task -> conflict
        res2 = call(sys.executable, str(ATOMIC_CLAIM), '--claims-dir', str(claims_dir),
                    '--task-id', 'TASK-TEST-001', '--member-id', 'carol', '--action', 'claim')
        self.assertEqual(res2.returncode, 1)
        data2 = json.loads(res2.stdout)
        self.assertFalse(data2['success'])
        self.assertEqual(data2['status'], 'CLAIM_CONFLICT')

        # 3. alice reclaims idempotently
        res3 = call(sys.executable, str(ATOMIC_CLAIM), '--claims-dir', str(claims_dir),
                    '--task-id', 'TASK-TEST-001', '--member-id', 'alice', '--action', 'claim')
        self.assertEqual(res3.returncode, 0)
        self.assertEqual(json.loads(res3.stdout)['status'], 'RECLAIMED_BY_SELF')

        # 4. Release by alice
        res4 = call(sys.executable, str(ATOMIC_CLAIM), '--claims-dir', str(claims_dir),
                    '--task-id', 'TASK-TEST-001', '--member-id', 'alice', '--action', 'release')
        self.assertEqual(res4.returncode, 0)
        self.assertEqual(json.loads(res4.stdout)['status'], 'RELEASED')

    def test_task_validator_eligibility(self):
        tasks_file = self.ws / 'TASKS.md'
        tasks_file.write_text("""# TASKS
| Task | Status | Owner | Description |
|---|---|---|---|
| TASK-E01-001 | DONE | alice | Initial spec |
| TASK-E01-002 | IN_PROGRESS | bob | Active model |
| TASK-E01-003 | PAUSED | carol | Paused frontend |
| TASK-E01-004 | BLOCKED | alice | Blocked task |
""")
        # 1. DONE -> rejected
        r1 = call(sys.executable, str(TASK_VALIDATOR), '--tasks-file', str(tasks_file),
                  '--task-id', 'TASK-E01-001', '--member-id', 'carol')
        self.assertEqual(r1.returncode, 1)
        self.assertEqual(json.loads(r1.stdout)['verdict'], 'ALREADY_DONE')

        # 2. IN_PROGRESS by someone else -> rejected
        r2 = call(sys.executable, str(TASK_VALIDATOR), '--tasks-file', str(tasks_file),
                  '--task-id', 'TASK-E01-002', '--member-id', 'carol')
        self.assertEqual(r2.returncode, 1)
        self.assertEqual(json.loads(r2.stdout)['verdict'], 'ACTIVE_CLAIM_EXISTS')

        # 3. PAUSED -> eligible
        r3 = call(sys.executable, str(TASK_VALIDATOR), '--tasks-file', str(tasks_file),
                  '--task-id', 'TASK-E01-003', '--member-id', 'carol')
        self.assertEqual(r3.returncode, 0)
        self.assertEqual(json.loads(r3.stdout)['verdict'], 'ELIGIBLE')

        # 4. Nonexistent -> rejected
        r4 = call(sys.executable, str(TASK_VALIDATOR), '--tasks-file', str(tasks_file),
                  '--task-id', 'TASK-MISSING-999', '--member-id', 'carol')
        self.assertEqual(r4.returncode, 1)
        self.assertEqual(json.loads(r4.stdout)['verdict'], 'NOT_FOUND')

    def test_audit_runner_verdict_gates(self):
        audits_dir = self.ws / 'audits'
        evidence_file = self.ws / 'evidence.jsonl'
        all_domains = [
            "Requirements, Traceability & KB Drift", "Business Correctness", "Authentication & Sessions",
            "Authorization & RBAC", "Input & Output Safety", "Evidence & File Handling",
            "Data & Privacy (PII)", "AI & Model Security", "AI Quality & Governance",
            "RAG & Chatbot Provenance", "API & Contract Compatibility", "Database & Migrations",
            "Frontend UI States", "Accessibility (WCAG 2.1 AA) & UX", "Performance & Resilience",
            "Observability & Audit Log", "Infrastructure & Containers", "CI & Supply Chain",
            "Dependencies & Licenses", "Testing Quality", "Maintainability & Hygiene", "Backup & Recovery"
        ]
        with open(evidence_file, 'w', encoding='utf-8') as f:
            for idx, d in enumerate(all_domains):
                f.write(json.dumps({
                    'type': 'domain_coverage',
                    'domain': d,
                    'status': 'COVERED' if idx == 0 else 'N/A',
                    'evidence_refs': ['acme-backend:file.py:1'] if idx == 0 else [],
                    'applicability_reason': 'Out of scope' if idx > 0 else '',
                }) + '\n')

        manifest_file = self.ws / 'manifest.json'
        manifest_file.write_text(json.dumps({
            'schema_version': 2,
            'task_id': 'TASK-TEST-002',
            'is_eligible': True,
            'repositories': {'acme-backend': {'path': '../acme-backend', 'target_sha': 'fedcba987654', 'dirty': False}},
        }))

        # 1. Clean audit with validated evidence -> PASS
        r1 = call(sys.executable, str(AUDIT_RUNNER), '--task-id', 'TASK-TEST-002',
                  '--commit-sha', 'fedcba987654', '--audits-dir', str(audits_dir),
                  '--manifest-file', str(manifest_file), '--evidence-file', str(evidence_file))
        self.assertEqual(r1.returncode, 0)
        d1 = json.loads(r1.stdout)
        self.assertEqual(d1['verdict'], 'PASS')
        self.assertEqual(d1['attempt'], 1)
        self.assertTrue(Path(d1['report_path']).is_file())

        # 2. Audit with P1 finding -> AUDIT_FAIL
        findings_file = self.ws / 'findings.json'
        findings_file.write_text(json.dumps([
            {'id': 'SEC-01', 'severity': 'P1', 'domain': 'Auth', 'title': 'Token leak'}
        ]))
        r2 = call(sys.executable, str(AUDIT_RUNNER), '--task-id', 'TASK-TEST-002',
                  '--commit-sha', 'fedcba987654', '--audits-dir', str(audits_dir),
                  '--manifest-file', str(manifest_file), '--evidence-file', str(evidence_file),
                  '--findings-file', str(findings_file))
        self.assertEqual(r2.returncode, 1)
        d2 = json.loads(r2.stdout)
        self.assertEqual(d2['verdict'], 'AUDIT_FAIL')
        self.assertEqual(d2['attempt'], 2)

    def test_workspace_manifest_docs_discovery(self):
        # Place workspace.yaml at workspace root
        ws_yaml = self.ws / 'workspace.yaml'
        ws_yaml.write_text("""documentation:
  canonical_repo: acme-docs
  task_ledger: acme-docs/agent-work/TASKS.md
""")
        val = self.probe()
        self.assertEqual(val.get('canonical_docs_repo'), 'acme-docs')
        self.assertEqual(val.get('workspace_manifest'), 'workspace.yaml')


if __name__ == '__main__':
    unittest.main()
