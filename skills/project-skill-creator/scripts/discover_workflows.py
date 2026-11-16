#!/usr/bin/env python3
"""Read-only heuristic discovery of candidate repeatable skills from actual repo files.

Candidates are NOT approvals, nor verified safe execution commands. The agent must
read source, docs and script bodies before proposing or running anything.
"""
import argparse
import json
from pathlib import Path
import sys


def propose(repo):
    repo = repo.resolve()
    if not repo.is_dir():
        raise ValueError('Repository does not exist')
    candidates = {}

    def add(name, evidence, reason, category, risk):
        item = candidates.setdefault(name, {'name': name, 'category': category, 'risk': risk,
                                            'evidence': [], 'reason': reason,
                                            'commands_verified': False,
                                            'status': 'PROPOSAL_ONLY_NEEDS_HUMAN_APPROVAL'})
        if evidence not in item['evidence']:
            item['evidence'].append(evidence)

    package = repo / 'package.json'
    if package.is_file() and not package.is_symlink():
        try:
            data = json.loads(package.read_text(encoding='utf-8')[:500000])
        except (ValueError, UnicodeError, OSError):
            data = {}
        scripts = data.get('scripts', {})
        if not isinstance(scripts, dict):
            scripts = {}
        for name in scripts:
            low = name.lower()
            if low.startswith(('test', 'check', 'lint', 'typecheck')):
                add('project-test', 'package.json:scripts.'+name,
                    'Existing quality script; inspect implementation before running', 'testing', 'local-read-write-side-effects-unknown')
            if any(s in low for s in ['e2e', 'playwright', 'cypress']):
                add('verify-e2e', 'package.json:scripts.'+name,
                    'Potential end-to-end workflow requiring environment and fixtures', 'testing', 'environment-dependent')
            if any(s in low for s in ['deploy', 'publish', 'release']):
                add('deploy-workflow', 'package.json:scripts.'+name,
                    'Deployment workflow needs an explicit approval gate', 'deployment', 'high-approval-required')
        deps = data.get('dependencies') or {}
        dev_deps = data.get('devDependencies') or {}
        all_deps = {**(deps if isinstance(deps, dict) else {}), **(dev_deps if isinstance(dev_deps, dict) else {})}
        if any(str(k).lower() in ('playwright', '@playwright/test', 'cypress') for k in all_deps):
            add('verify-e2e', 'package.json:dependencies',
                'E2E dependency declared; verify actual test configuration', 'testing', 'environment-dependent')

    try:
        top = [p for p in repo.iterdir() if not p.is_symlink()]
    except (OSError, PermissionError):
        top = []
    for path in top:
        low = path.name.lower()
        if low.endswith(('.sln', '.slnx', '.csproj', '.fsproj')) or low in {'pyproject.toml', 'cargo.toml', 'go.mod', 'pom.xml', 'makefile', 'taskfile.yml'}:
            add('project-test', path.name, 'Build/test workflow likely exists; verify commands', 'testing', 'local-read-write-side-effects-unknown')
        if low in {'docker-compose.yml', 'compose.yml', 'dockerfile'}:
            add('verify-local-stack', path.name, 'Local service stack candidate; inspect container side effects', 'integration', 'environment-dependent')
        if low in {'k8s', 'kubernetes', 'helm', 'terraform', 'deploy', 'deployment'} and path.is_dir():
            add('deploy-workflow', path.name+'/', 'Deployment assets present; inspect environment/credentials',
                'deployment', 'high-approval-required')
        if low in {'test', 'tests', 'e2e', '__tests__'} and path.is_dir():
            add('project-test', path.name+'/', 'Test directory present; map tests before running',
                'testing', 'local-read-write-side-effects-unknown')
    if (repo / '.github/workflows').is_dir():
        add('ci-parity-check', '.github/workflows/', 'Validate local checks against CI workflows',
            'quality', 'read-only-first')
    docs = [p.name for p in top if p.is_dir() and ('knowledge' in p.name.lower() or p.name.lower() in ('docs','adr'))]
    result = {'repo': str(repo), 'knowledge_entrypoints': docs,
              'candidates': sorted(candidates.values(), key=lambda d: d['name']),
              'warning': 'Heuristic proposals only; no commands executed, no skills created, no external packages installed.'}
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo', default='.')
    args = p.parse_args(argv)
    try:
        print(json.dumps(propose(Path(args.repo)), ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError) as exc:
        print(f'DISCOVERY_BLOCKED: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
