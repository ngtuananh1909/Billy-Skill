#!/usr/bin/env python3
"""Main branch synchronization helper for Smart5 pick-task workflow.

Enforces:
1. Verifying clean worktree before syncing.
2. Fetching latest remote `main` from origin.
3. Fast-forward pulling / updating local `main` so planning and coding always
   build on the latest codebase.
4. Detecting divergence or conflicts and stopping immediately without destructive actions.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys


def find_workspace_root(start_dir: Path | None = None) -> Path:
    current = (start_dir or Path.cwd()).resolve()
    for p in [current, *current.parents]:
        if (p / "smart5-docs").is_dir() and (p / "Smart5-Skill").is_dir():
            return p
    return current


def run_git(repo_dir: Path, *args: str) -> tuple[int, str, str]:
    res = subprocess.run(
        ["git", "-C", str(repo_dir), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    return res.returncode, res.stdout.strip(), res.stderr.strip()


def sync_repository_main(
    repo_dir: Path,
    remote: str = "origin",
    branch: str = "main",
    check_only: bool = False,
) -> dict:
    repo_name = repo_dir.name

    if not repo_dir.is_dir() or not (repo_dir / ".git").is_dir():
        return {
            "repo": repo_name,
            "status": "SKIPPED",
            "message": f"{repo_name} is not a Git repository.",
        }

    # 1. Check current branch
    code, current_branch, err = run_git(repo_dir, "branch", "--show-current")
    if code != 0:
        return {
            "repo": repo_name,
            "status": "ERROR",
            "message": f"Failed to get current branch: {err}",
        }

    # 2. Check worktree cleanliness
    code, status_out, _ = run_git(repo_dir, "status", "--porcelain")
    is_dirty = bool(status_out.strip())

    # 3. Check if remote exists
    code, remotes_out, _ = run_git(repo_dir, "remote")
    remotes = remotes_out.splitlines()
    if remote not in remotes:
        return {
            "repo": repo_name,
            "status": "NO_REMOTE",
            "current_branch": current_branch,
            "message": f"Remote '{remote}' not configured for {repo_name}. Skipping remote sync.",
        }

    # 4. Fetch latest branch from remote
    code, _, fetch_err = run_git(repo_dir, "fetch", remote, branch)
    if code != 0:
        return {
            "repo": repo_name,
            "status": "FETCH_FAILED",
            "current_branch": current_branch,
            "message": f"Failed to fetch {remote}/{branch}: {fetch_err}",
        }

    # 5. Get local main SHA and remote main SHA
    _, local_main_sha, _ = run_git(repo_dir, "rev-parse", f"refs/heads/{branch}")
    _, remote_main_sha, _ = run_git(repo_dir, "rev-parse", f"refs/remotes/{remote}/{branch}")

    if not remote_main_sha:
        return {
            "repo": repo_name,
            "status": "REMOTE_BRANCH_NOT_FOUND",
            "message": f"Remote tracking branch {remote}/{branch} not found.",
        }

    if local_main_sha == remote_main_sha:
        return {
            "repo": repo_name,
            "status": "UP_TO_DATE",
            "current_branch": current_branch,
            "commit_sha": local_main_sha,
            "message": f"Local {branch} is already up to date with {remote}/{branch} ({local_main_sha[:7]}).",
        }

    # Check relationship
    code, merge_base, _ = run_git(repo_dir, "merge-base", f"refs/heads/{branch}", f"refs/remotes/{remote}/{branch}")
    is_ancestor = (merge_base == local_main_sha)

    if not is_ancestor:
        return {
            "repo": repo_name,
            "status": "DIVERGED",
            "current_branch": current_branch,
            "local_sha": local_main_sha,
            "remote_sha": remote_main_sha,
            "message": f"Local {branch} has diverged from {remote}/{branch}. Manual reconciliation required.",
        }

    if check_only:
        return {
            "repo": repo_name,
            "status": "BEHIND",
            "current_branch": current_branch,
            "local_sha": local_main_sha,
            "remote_sha": remote_main_sha,
            "message": f"Local {branch} is behind {remote}/{branch}. Fast-forward pull required.",
        }

    # Perform synchronization
    if current_branch == branch:
        if is_dirty:
            return {
                "repo": repo_name,
                "status": "DIRTY_WORKTREE",
                "current_branch": current_branch,
                "message": f"Cannot pull on {branch} because worktree has uncommitted changes.",
            }
        code, pull_out, pull_err = run_git(repo_dir, "pull", "--ff-only", remote, branch)
        if code != 0:
            return {
                "repo": repo_name,
                "status": "PULL_FAILED",
                "message": f"Fast-forward pull failed: {pull_err}",
            }
        _, new_sha, _ = run_git(repo_dir, "rev-parse", "HEAD")
        return {
            "repo": repo_name,
            "status": "PULLED",
            "current_branch": current_branch,
            "old_sha": local_main_sha,
            "new_sha": new_sha,
            "message": f"Successfully pulled latest {remote}/{branch} ({local_main_sha[:7]} -> {new_sha[:7]}).",
        }
    else:
        # Not on main branch. Safely fast-forward local main ref directly without switching checkout
        code, update_out, update_err = run_git(repo_dir, "fetch", remote, f"{branch}:{branch}")
        if code == 0:
            _, new_sha, _ = run_git(repo_dir, "rev-parse", f"refs/heads/{branch}")
            return {
                "repo": repo_name,
                "status": "REF_UPDATED",
                "current_branch": current_branch,
                "old_sha": local_main_sha,
                "new_sha": new_sha,
                "message": f"Fast-forwarded local {branch} ref to {remote}/{branch} ({new_sha[:7]}).",
            }
        else:
            return {
                "repo": repo_name,
                "status": "REF_UPDATE_FAILED",
                "current_branch": current_branch,
                "message": f"Failed to fast-forward local {branch} ref: {update_err}",
            }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", default=None, help="Workspace root directory")
    parser.add_argument("--repos", nargs="*", default=None, help="List of repository names to sync")
    parser.add_argument("--remote", default="origin", help="Git remote name (default: origin)")
    parser.add_argument("--branch", default="main", help="Base branch name (default: main)")
    parser.add_argument("--check-only", action="store_true", help="Only check synchronization status without pulling")

    args = parser.parse_args()
    workspace_root = find_workspace_root(Path(args.workspace) if args.workspace else None)

    repos_to_sync = args.repos
    if not repos_to_sync:
        repos_to_sync = [
            "smart5-backend",
            "smart5-frontend",
            "smart5-gateway",
            "smart5-docs",
            "smart5-kb",
            "Smart5-Skill",
        ]

    results = []
    has_error = False

    print(f"=== Synchronizing '{args.branch}' across {len(repos_to_sync)} repositories ===")
    for r in repos_to_sync:
        repo_dir = workspace_root / r
        if not repo_dir.is_dir():
            continue

        res = sync_repository_main(repo_dir, remote=args.remote, branch=args.branch, check_only=args.check_only)
        results.append(res)
        status = res.get("status")
        msg = res.get("message")
        print(f"[{status:12}] {r}: {msg}")

        if status in ("FETCH_FAILED", "DIVERGED", "DIRTY_WORKTREE", "PULL_FAILED", "REF_UPDATE_FAILED"):
            has_error = True

    print("\nSummary: " + json.dumps({
        "total": len(results),
        "synced_or_ok": sum(1 for r in results if r.get("status") in ("UP_TO_DATE", "PULLED", "REF_UPDATED", "NO_REMOTE")),
        "errors": sum(1 for r in results if r.get("status") in ("FETCH_FAILED", "DIVERGED", "DIRTY_WORKTREE", "PULL_FAILED", "REF_UPDATE_FAILED")),
    }))

    return 1 if has_error else 0


if __name__ == "__main__":
    sys.exit(main())
