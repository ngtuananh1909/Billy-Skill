#!/usr/bin/env python3
"""Backwards-compatible read-only repository selector with deeper discovery."""
import argparse
import json
from pathlib import Path
from project_probe import discover, select_repositories, inventory
import sys


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--workspace', default='.')
    ap.add_argument('--repo', action='append', default=[])
    ap.add_argument('--depth', type=int, default=12)
    a = ap.parse_args(argv)
    workspace = Path(a.workspace).expanduser().resolve()
    if not workspace.is_dir() or not 1 <= a.depth <= 40:
        ap.error('Invalid workspace or depth')
    roots, warnings, visited = discover(workspace, a.depth)
    try:
        chosen = select_repositories(roots, workspace, a.repo)
    except ValueError as exc:
        ap.error(str(exc))
    base = inventory(workspace, roots, chosen, warnings, visited)
    result = {'workspace': str(workspace), 'selection': a.repo or ['ALL'],
              'repository_count': len(chosen), 'available_repositories': [str(p) for p in roots],
              'shared_knowledge_entrypoints': base['workspace_documents'],
              'discovery_warnings': warnings,
              'repositories': [{'name': r['name'], 'path': r['path'], 'current_branch': r['branch'] or '',
                                'knowledge_entrypoints': [str(Path(r['path']) / e) + ('/' if e.endswith('/') else '') for e in r['documentation_entrypoints']],
                                'source_inventory': r['source_inventory'],
                                'head_sha': r['head_sha']} for r in base['repositories']]}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not roots:
        print('WARNING: No repositories discovered', file=sys.stderr)
        return 3
    return 0


if __name__ == '__main__':
    sys.exit(main())
