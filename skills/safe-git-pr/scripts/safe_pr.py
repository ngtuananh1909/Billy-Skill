#!/usr/bin/env python3
"""Reverify a successful push receipt and (after separate human approval) open PR.

IMPORTANT: --approved is a declared operator action, not independently verified
human approval. The agent MUST only pass it in response to a NEW explicit user
message after it has reported the push result. A shell script cannot authenticate
an approval expressed in a chat transcript.
"""
import argparse
import json
from pathlib import Path
import re
import shutil
import sys
from urllib.parse import urlparse

from safe_push import (AI_SUFFIX_RE, GuardError, active_operations, branch_and_sha, clean_worktree,
                       command, ensure_root, git, remote_default, remote_head_sha,
                       remote_info, validate_branch, validate_commit_title)


def normalize_github_remote(url):
    # Support HTTPS, SCP-style SSH and ssh://. Never print credential-bearing URL.
    if re.match(r'^(?:[^@]+@)?[^/:]+:.+', url) and '://' not in url:
        host, path = url.split(':', 1)
        host = host.split('@')[-1].lower()
    else:
        u = urlparse(url)
        host, path = (u.hostname or '').lower(), u.path
    path = path.strip('/').removesuffix('.git')
    if len(path.split('/')) != 2 or not host:
        raise GuardError('Unsupported or ambiguous GitHub remote identity')
    return host, path.casefold()


def github_repo(root, remote):
    if not shutil.which('gh'):
        raise GuardError('GitHub CLI gh not installed')
    origin = git(root, 'remote', 'get-url', remote).stdout.strip()
    remote_host, remote_repo = normalize_github_remote(origin)
    # gh may be connected to an unexpected repository: compare to Git origin.
    p = command(['gh', 'repo', 'view', '--json', 'nameWithOwner,url'], root)
    try:
        info = json.loads(p.stdout)
        gh_url = info['url']
        gh_name = info['nameWithOwner']
    except (ValueError, KeyError) as e:
        raise GuardError('gh returned invalid repository identity') from e
    gh_host, gh_repo = normalize_github_remote(gh_url)
    if (remote_host, remote_repo) != (gh_host, gh_repo):
        raise GuardError('gh repository identity differs from the configured Git remote')
    if gh_name.casefold() != remote_repo:
        raise GuardError('gh repository owner/name differs from configured Git remote')
    return gh_name


def verify(receipt):
    if receipt.get('version') != 2 or receipt.get('status') != 'PUSHED_AWAITING_EXPLICIT_PR_APPROVAL':
        raise GuardError('Invalid push receipt version or state')
    root = Path(receipt['repository']).resolve()
    ensure_root(root)
    active_operations(root)
    clean_worktree(root)
    branch, sha = branch_and_sha(root)
    if branch != receipt['source_branch'] or sha != receipt['commit_sha']:
        raise GuardError('Local branch/commit changed after push; obtain a new push receipt')
    remote = receipt['remote']
    if remote_info(root, remote) != receipt['remote_url_sha256']:
        raise GuardError('Remote URL has changed after push')
    default = remote_default(root, remote)
    if default != receipt['remote_default']:
        raise GuardError('Remote default branch changed after push')
    base = receipt['base_branch']
    validate_branch(root, branch, base, default)
    remote_head_sha(root, remote, base)
    if remote_head_sha(root, remote, branch) != sha:
        raise GuardError('Remote feature branch commit changed after push; refuse stale PR')
    return root, remote, branch, base, sha


def main(argv=None):
    ap = argparse.ArgumentParser(description='Reverify feature push receipt and create PR only after separate approval')
    ap.add_argument('--receipt', required=True, help='Path returned by safe_push.py after successful push')
    ap.add_argument('--check', action='store_true', help='Only verify PR prerequisites, make no remote changes')
    ap.add_argument('--approved', action='store_true', help='Agent may use ONLY AFTER new user approval turn')
    ap.add_argument('--title', help='PR title')
    ap.add_argument('--body-file', help='Existing UTF-8 PR description file')
    ap.add_argument('--draft', action='store_true', help='Create draft PR if specifically requested')
    a = ap.parse_args(argv)
    try:
        with Path(a.receipt).expanduser().open(encoding='utf-8') as f:
            receipt = json.load(f)
        root, remote, branch, base, sha = verify(receipt)
        print(f'REPO={root}\nSOURCE={branch}\nSHA={sha}\nPR_BASE={base}\n'
              f'MODE={"CHECK_ONLY" if a.check else "CREATE_AFTER_SEPARATE_APPROVAL"}')
        if a.check:
            print('LOCAL_REMOTE_SHA_VERIFIED; PR_NOT_CREATED')
            return 0
        if not a.approved:
            raise GuardError('PR creation requires a separate user approval after push report; --approved not supplied')
        if not a.title or len(a.title.strip()) < 5:
            raise GuardError('PR title missing or too short')
        title = a.title.strip()
        validate_commit_title(title, allow_git_auto=False)
        if receipt.get('has_ai_commits') and not AI_SUFFIX_RE.search(title):
            raise GuardError('PR contains commit(s) tagged [AI]; PR title must also end with [AI]')
        body = Path(a.body_file).expanduser().resolve() if a.body_file else None
        if not body or not body.is_file() or not body.read_text(encoding='utf-8').strip():
            raise GuardError('A nonempty --body-file is required')
        repo = github_repo(root, remote)
        command(['gh', 'auth', 'status'], root)
        existing = command(['gh', '-R', repo, 'pr', 'list', '--state', 'open',
                            '--head', branch, '--base', base, '--json', 'url'], root)
        try:
            prs = json.loads(existing.stdout)
        except ValueError as e:
            raise GuardError('Could not verify existing PRs') from e
        if prs:
            print('PR_ALREADY_EXISTS; NOT_CREATING_DUPLICATE')
            for item in prs:
                print(item.get('url', '<no URL>'))
            return 3
        # One last remote SHA check immediately before the remote write.
        if remote_head_sha(root, remote, branch) != sha:
            raise GuardError('Remote feature branch changed just before PR creation')
        args = ['gh', '-R', repo, 'pr', 'create', '--base', base, '--head', branch,
                '--title', title, '--body-file', str(body)]
        if a.draft:
            args.append('--draft')
        result = command(args, root)
        print('PR_CREATED\n' + result.stdout.strip())
        return 0
    except (GuardError, OSError, ValueError, KeyError) as e:
        # Avoid echoing errors containing credential URLs from tools.
        print(f'SAFE_PR_BLOCKED: {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
