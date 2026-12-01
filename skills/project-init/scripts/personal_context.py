#!/usr/bin/env python3
"""Privacy-first path/metadata inventory for an optional user Vault.

No file bodies are returned. The helper never expands beyond an explicit list
of small personal-preference entry points, never traverses symlinks, and does
not read sensitive/unclassified documents into output. NOT a permissions gate:
the human operator must authorize the AI/provider to read actual content.
"""
import argparse
import json
import os
from pathlib import Path
import sys

CANDIDATES = (
    'AI-START-HERE.md',
    '00-Meta/ai-interaction-rules.md',
    '02-Preferences/coding-standards.md',
    '02-Preferences/learning-style.md',
    '07-Environment/arch-linux-setup.md',
    '07-Environment/windows-setup.md',
)

def scalar(header, key):
    # YAML subset only, conservatively unclassified when uncertain.
    for line in header.splitlines():
        if line.startswith(key + ':'):
            raw = line.split(':', 1)[1].strip()
            return raw.strip('\"\'').lower() if raw else ''
    return None


def read_classification(path):
    # Only read YAML frontmatter lines. Never consume document body.
    with path.open('r', encoding='utf-8') as f:
        if f.readline(256).rstrip('\r\n') != '---':
            return None, None
        lines = []
        size = 0
        for _ in range(100):
            line = f.readline(512)
            if not line:
                return None, None
            size += len(line.encode('utf-8'))
            if size > 4096:
                return None, None
            if line.rstrip('\r\n') == '---':
                meta = ''.join(lines)
                return scalar(meta, 'sensitivity'), scalar(meta, 'status')
            lines.append(line)
    return None, None


def has_symlink_component(root, relative):
    path = root
    for component in relative.parts:
        path = path / component
        if path.is_symlink():
            return True
    return False

def inventory(root):
    result = {'vault': str(root), 'available': False, 'files': [],
              'note': 'Metadata-only inventory. AI/provider reading any file content needs user authorization.'}
    if not root.is_dir() or root.is_symlink():
        return result
    result['available'] = True
    actual_root = root.resolve()
    for rel in CANDIDATES:
        p = root / rel
        item = {'relative_path': rel, 'status': 'MISSING', 'eligible_low_confirmed': False}
        if not p.exists():
            result['files'].append(item)
            continue
        try:
            if has_symlink_component(root, Path(rel)) or not p.is_file() or not p.resolve().is_relative_to(actual_root):
                item['status'] = 'SKIPPED_UNSAFE_PATH'
            else:
                classification, confirmation = read_classification(p)
                item['sensitivity'] = classification or 'unclassified'
                item['confirmation'] = confirmation or 'unverified'
                if classification == 'low' and confirmation == 'confirmed':
                    item['status'] = 'ELIGIBLE_WITH_USER_PERMISSION'
                    item['eligible_low_confirmed'] = True
                else:
                    item['status'] = 'REQUIRES_EXPLICIT_PERMISSION'
        except (OSError, UnicodeError) as exc:
            item['status'] = 'UNREADABLE'
            item['reason'] = type(exc).__name__
        result['files'].append(item)
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--vault', default='~/.Vault')
    ap.add_argument('--status', action='store_true', help='Return metadata-only eligibility/status')
    args = ap.parse_args(argv)
    home = os.path.expanduser(args.vault)
    print(json.dumps(inventory(Path(home)), indent=2, ensure_ascii=False))
    return 0

if __name__ == '__main__':
    sys.exit(main())
