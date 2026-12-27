#!/usr/bin/env python3
"""Push only current non-protected feature branch, then write an immutable push receipt.

No main/master/default/base push, no force, no unstated refspec, and no branch whose
merges dropped a `### DEC-AW-*` record of agent-work/DECISIONS.md. This client-side
script is NOT an authorization mechanism and does not replace branch rulesets.
"""
import argparse
import fnmatch
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ledger_merge_guard import DEFAULT_FILE as LEDGER_FILE, LedgerGuardError, check_range, ledger_exists  # noqa: E402

RESERVED = {'main', 'master', 'trunk', 'head', 'develop', 'development', 'production', 'prod', 'staging', 'stable'}
DEFAULT_BLOCKED_PATTERNS = ('release', 'release/*', 'support/*', 'stable/*', 'production/*')
TITLE_TYPES = r'feat|fix|refactor|perf|docs|test|style|build|ci|chore|revert'
TITLE_SLUG = r'[a-z0-9]+(-[a-z0-9]+)*'
TITLE_RE = re.compile(rf'^({TITLE_TYPES})(\({TITLE_SLUG}\))?!?: [^ ].*[^. ]$')
AI_SUFFIX_RE = re.compile(r'[^. ] \[AI\]$')
AI_ANY_RE = re.compile(r'\[[Aa][Ii]\]')
MAX_TITLE_LEN = 72


class GuardError(Exception):
    pass


def command(argv, cwd, *, required=True, timeout=90):
    try:
        p = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise GuardError(f'Command could not complete: {argv[0]} ({type(e).__name__})') from e
    if required and p.returncode:
        # Avoid printing stderr: git/remote errors may echo credential-bearing URLs.
        raise GuardError(f'Command failed: {argv[0]} {argv[1] if len(argv)>1 else ""} (exit {p.returncode})')
    return p


def git(root, *args, required=True):
    return command(['git', *args], root, required=required)


def branch_and_sha(root):
    branch = git(root, 'symbolic-ref', '-q', '--short', 'HEAD', required=False).stdout.strip()
    if not branch:
        raise GuardError('Detached HEAD or unborn branch: refusing publish')
    if git(root, 'check-ref-format', '--branch', branch, required=False).returncode:
        raise GuardError('Invalid current branch name')
    sha = git(root, 'rev-parse', '--verify', 'HEAD').stdout.strip()
    return branch, sha


def active_operations(root):
    git_dir = Path(git(root, 'rev-parse', '--absolute-git-dir').stdout.strip())
    for marker in ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'REBASE_HEAD',
                   'rebase-apply', 'rebase-merge', 'BISECT_LOG'):
        if (git_dir / marker).exists():
            raise GuardError(f'In-progress git operation: {marker}')
    if git(root, 'ls-files', '-u').stdout.strip():
        raise GuardError('Unresolved merge conflicts')


def ensure_root(root):
    if not root.is_dir():
        raise GuardError('Repository directory does not exist')
    actual = Path(git(root, 'rev-parse', '--show-toplevel').stdout.strip()).resolve()
    if root != actual:
        raise GuardError(f'--repo must be exact Git root: {actual}')


def remote_info(root, remote):
    fetch = git(root, 'remote', 'get-url', remote).stdout.strip()
    push_urls = git(root, 'remote', 'get-url', '--push', '--all', remote).stdout.splitlines()
    if not fetch or len(push_urls) != 1 or fetch != push_urls[0].strip():
        raise GuardError('Fetch and push URLs differ, or multiple push URLs exist; manual verification required')
    return sha256(fetch.encode('utf-8')).hexdigest()


def remote_default(root, remote):
    # Prefer actual remote's HEAD rather than a stale cached origin/HEAD.
    p = git(root, 'ls-remote', '--symref', remote, 'HEAD', required=False)
    if p.returncode:
        raise GuardError('Cannot query remote default branch')
    for line in p.stdout.splitlines():
        if line.startswith('ref: refs/heads/') and line.endswith('\tHEAD'):
            return line[len('ref: refs/heads/'):].split('\t', 1)[0]
    raise GuardError('Remote HEAD is not a usable branch ref; cannot verify protected default')


def remote_head_sha(root, remote, branch):
    p = git(root, 'ls-remote', '--heads', remote, f'refs/heads/{branch}', required=False)
    if p.returncode:
        raise GuardError(f'Cannot verify remote branch: {branch}')
    matches = [line.split()[0] for line in p.stdout.splitlines()
               if line.endswith('\trefs/heads/' + branch)]
    if len(matches) != 1:
        raise GuardError(f'Remote branch {branch!r} is missing or ambiguous')
    return matches[0]


def clean_worktree(root):
    # Fail-closed: untracked files may be generated or contain credentials and must be reviewed.
    status = git(root, 'status', '--porcelain=v1', '-z', '--untracked-files=normal').stdout
    if status:
        raise GuardError('Working tree is dirty (tracked/staged/untracked changes). Review and resolve before publish')


def protected_patterns(root):
    policy = root / '.agents' / 'git-safety.json'
    if not policy.exists():
        return list(DEFAULT_BLOCKED_PATTERNS)
    if policy.is_symlink() or not policy.is_file():
        raise GuardError('Symlinked or invalid git-safety policy')
    try:
        data = json.loads(policy.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise GuardError('Invalid .agents/git-safety.json; cannot safely continue') from exc
    patterns = data.get('protected_branches', [])
    if not isinstance(patterns, list) or any(not isinstance(x, str) or not x.strip() for x in patterns):
        raise GuardError('Invalid protected_branches policy list')
    return list(DEFAULT_BLOCKED_PATTERNS) + patterns


def validate_branch(root, branch, base, default):
    if not base or git(root, 'check-ref-format', '--branch', base, required=False).returncode:
        raise GuardError('Invalid PR base branch')
    blocked = RESERVED | {base.casefold(), default.casefold()}
    if branch.casefold() in blocked or any(fnmatch.fnmatchcase(branch.casefold(), p.casefold()) for p in protected_patterns(root)):
        raise GuardError(f'REFUSED: {branch!r} is a protected/default/PR-base branch')


def check_ledger(root, remote, base, base_sha):
    """Refuse to publish a branch whose merges since the PR base dropped a DECISIONS.md record."""
    try:
        base_missing = bool(git(root, 'cat-file', '-e', f'{base_sha}^{{commit}}', required=False).returncode)
        if not ledger_exists(root, 'HEAD', LEDGER_FILE):
            if base_missing or not ledger_exists(root, base_sha, LEDGER_FILE):
                return
        elif base_missing:
            raise GuardError(f'The {remote}/{base} commit {base_sha[:12]} is not in this clone, so the '
                             f'{LEDGER_FILE} records cannot be checked; run git fetch {remote} and retry')
        report = check_range(root, base_sha, 'HEAD', LEDGER_FILE)
    except LedgerGuardError as e:
        raise GuardError(f'LEDGER_CHECK_FAILED: {LEDGER_FILE} records could not be checked ({e})') from e
    if not report.ok:
        dropped = '; '.join(f'{f.record.dec_id} (merge {f.merge[:7]}, parent {f.parent[:7]})' for f in report.dropped)
        raise GuardError(f'LEDGER_RECORD_DROPPED: a merge on this branch dropped {LEDGER_FILE} record(s) {dropped}; '
                         'restore them with an append-only commit and tell the Project Lead')


def receipt_dir_path(value):
    return (Path(value).expanduser() if value else
            Path.home() / '.local/state/portable-agent-skills/safe-git-pr').resolve()


def validate_commit_title(title, *, allow_git_auto=True):
    """Validate Conventional Commit/PR title format (Section 8.1/8.2). Does NOT validate branch names."""
    if allow_git_auto and (title.startswith('Merge ') or title.startswith('Revert ')):
        return
    if not TITLE_RE.match(title):
        raise GuardError(
            f'Invalid commit/PR title {title!r}: expected "<type>(<scope>): <description> [AI]" '
            'with no trailing period'
        )
    ai_matches = AI_ANY_RE.findall(title)
    if ai_matches and (len(ai_matches) != 1 or not AI_SUFFIX_RE.search(title)):
        raise GuardError(
            f'Invalid [AI] tag in title {title!r}: [AI] must be uppercase and placed once at the end'
        )
    if len(title) > MAX_TITLE_LEN:
        raise GuardError(
            f'Commit/PR title length {len(title)} exceeds {MAX_TITLE_LEN} chars: {title!r}'
        )


def check_commit_titles(root, base_sha):
    """Validate commit subjects in base_sha..HEAD and return whether any commit ends with [AI]."""
    if git(root, 'cat-file', '-e', f'{base_sha}^{{commit}}', required=False).returncode:
        raise GuardError(
            f'Base commit {base_sha[:12]} is not in this clone, so commit titles cannot be checked; '
            'run git fetch and retry'
        )
    res = git(root, 'log', '--format=%s', f'{base_sha}..HEAD', required=False)
    if res.returncode:
        raise GuardError(f'Could not read commit log for {base_sha[:12]}..HEAD')
    has_ai_commits = False
    for line in res.stdout.splitlines():
        subject = line.strip()
        if not subject:
            continue
        validate_commit_title(subject, allow_git_auto=True)
        if AI_SUFFIX_RE.search(subject):
            has_ai_commits = True
    return has_ai_commits


def write_receipt(root, branch, base, remote, default, sha, urlhash, receipt_dir, *, has_ai_commits=False):
    receipt_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    receipt_dir.chmod(0o700)
    receipt_id = f'{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{sha[:12]}-{uuid4().hex[:8]}'
    filename = receipt_dir / (receipt_id + '.json')
    payload = {'version': 2, 'status': 'PUSHED_AWAITING_EXPLICIT_PR_APPROVAL',
               'receipt_id': receipt_id, 'repository': str(root), 'source_branch': branch,
               'base_branch': base, 'remote': remote, 'remote_default': default,
               'remote_url_sha256': urlhash, 'commit_sha': sha,
               'has_ai_commits': bool(has_ai_commits),
               'pushed_at_utc': datetime.now(timezone.utc).isoformat()}
    # Permissions restrict receipt sharing; this is a continuity record, not a secret.
    fd = os.open(filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump(payload, f, indent=2)
        f.write('\n')
    return filename


def main(argv=None):
    ap = argparse.ArgumentParser(description='Only push HEAD to the current verified non-protected feature branch')
    ap.add_argument('--repo', required=True, help='Exact Git root')
    ap.add_argument('--base', default='main', help='PR target branch (default main)')
    ap.add_argument('--remote', default='origin')
    ap.add_argument('--expected-branch', help='Refuse if current branch differs from this')
    ap.add_argument('--expected-sha', help='Refuse if local HEAD differs from this')
    ap.add_argument('--receipt-dir', help='Directory for push receipt; default user state directory')
    ap.add_argument('--dry-run', action='store_true', help='Check and simulate without publishing/receipt')
    a = ap.parse_args(argv)
    root = Path(a.repo).expanduser().resolve()
    try:
        ensure_root(root)
        branch, sha = branch_and_sha(root)
        if a.expected_branch and branch != a.expected_branch:
            raise GuardError('Current branch changed since plan')
        if a.expected_sha and sha != a.expected_sha:
            raise GuardError('HEAD changed since plan')
        active_operations(root)
        clean_worktree(root)
        urlhash = remote_info(root, a.remote)
        default = remote_default(root, a.remote)
        validate_branch(root, branch, a.base, default)
        base_sha = remote_head_sha(root, a.remote, a.base)
        check_ledger(root, a.remote, a.base, base_sha)
        has_ai_commits = check_commit_titles(root, base_sha)
        refspec = f'HEAD:refs/heads/{branch}'
        print(f'REPO={root}\nSOURCE={branch}\nSHA={sha}\nREMOTE={a.remote}'
              f'\nREMOTE_DEFAULT={default}\nPR_BASE={a.base}\nREFSPEC={refspec}'
              f'\nMODE={"DRY_RUN" if a.dry_run else "PUBLISH"}', flush=True)
        args = ['git', 'push', '--porcelain', '--no-follow-tags', '--set-upstream']
        if a.dry_run:
            args.append('--dry-run')
        args += ['--', a.remote, refspec]
        # Not exposing stdout/stderr as remote may echo URL credentials.
        command(args, root, timeout=180)
        if a.dry_run:
            print('DRY_RUN_PASSED; no data pushed; no receipt created')
            return 0
        actual = remote_head_sha(root, a.remote, branch)
        if actual != sha:
            raise GuardError('Push returned success, but remote HEAD differs from local SHA; do not create PR')
        try:
            receipt = write_receipt(root, branch, a.base, a.remote, default, sha,
                                    urlhash, receipt_dir_path(a.receipt_dir),
                                    has_ai_commits=has_ai_commits)
        except OSError as e:
            raise GuardError('Branch WAS pushed, but receipt storage failed. STOP and verify manually; '
                             f'do not create PR ({type(e).__name__})') from e
        print(f'PUSH_SUCCEEDED; PR_NOT_CREATED\nRECEIPT={receipt}\n'
              'NEXT_STEP=Report push details to user and STOP. '
              'Only a subsequent explicit user approval allows PR creation.')
        return 0
    except GuardError as e:
        print(f'SAFE_PUSH_BLOCKED: {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
