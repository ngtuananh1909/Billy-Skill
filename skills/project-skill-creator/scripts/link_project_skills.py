#!/usr/bin/env python3
"""Create OPTIONAL project-native adapters for approved canonical .agents/skills.

Never overwrites existing agent settings or skills. Canonical source remains project-local.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys

TARGETS = {'claude': '.claude/skills', 'copilot': '.github/skills'}


def apply(repo, agents, method, dry_run):
    repo = repo.resolve()
    if not (repo / '.git').exists():
        raise ValueError('--repo must be a Git root with .git directory/file')
    srcroot = repo / '.agents/skills'
    if not srcroot.is_dir() or srcroot.is_symlink():
        raise ValueError('Missing or symlinked project canonical .agents/skills directory')
    skills = sorted(p for p in srcroot.iterdir() if p.is_dir() and not p.is_symlink()
                    and (p / 'SKILL.md').is_file())
    if not skills:
        raise ValueError('No valid project skills to link')
    actions = []
    for agent in agents:
        if agent not in TARGETS:
            raise ValueError(f'Unsupported project adapter: {agent}')
        root = repo / TARGETS[agent]
        if root.is_symlink() or root.parent.is_symlink():
            raise ValueError(f'Unsafe symlinked adapter directory: {root}')
        for source in skills:
            target = root / source.name
            if target.is_symlink() or target.exists():
                actions.append({'agent':agent,'skill':source.name,'status':'SKIP_EXISTS','path':str(target)})
                continue
            if not dry_run:
                root.mkdir(parents=True, exist_ok=True)
                if method == 'link':
                    target.symlink_to(os.path.relpath(source, root), target_is_directory=True)
                else:
                    shutil.copytree(source, target, symlinks=False)
            actions.append({'agent':agent,'skill':source.name,
                            'status':'PLAN' if dry_run else 'CREATED', 'path':str(target)})
    return actions


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo', required=True)
    p.add_argument('--agents', default='claude,copilot')
    p.add_argument('--method', choices=['link','copy'], default='link')
    p.add_argument('--dry-run', action='store_true')
    a = p.parse_args(argv)
    try:
        print(json.dumps({'actions':apply(Path(a.repo), a.agents.split(','), a.method, a.dry_run)}, indent=2))
        return 0
    except (OSError, ValueError) as exc:
        print(f'PROJECT_ADAPTER_BLOCKED: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
