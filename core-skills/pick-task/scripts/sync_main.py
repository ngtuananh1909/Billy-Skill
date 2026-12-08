#!/usr/bin/env python3
"""Main branch synchronization and task branch setup helper for Smart5 pick-task workflow.

Enforces:
1. Verifying clean worktree before syncing.
2. Fetching latest remote `main` from origin.
3. Fast-forward pulling / updating local `main` so planning and coding always
   build on the latest codebase, unless a merge in the incoming range dropped a
   `### DEC-AW-*` record of agent-work/DECISIONS.md (ledger_merge_guard.py).
4. Auto-creating / checking out the task branch according to team convention:
   <member>-<YYYYMMDD>-<task_id> (or branching from existing task branch if present).
5. Updating smart5-docs/agent-work/TASKS.md and CURRENT.md automatically.
6. Detecting divergence or conflicts and stopping immediately without destructive actions.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ledger_merge_guard import DEFAULT_FILE as LEDGER_FILE, LedgerGuardError, check_range, ledger_exists  # noqa: E402
from workspace_state import config_repos_for, find_task_row, find_workspace_root as _ws_find_workspace_root, load_project_config, repos_for  # noqa: E402

# Attempt importing status_helper from common or adjacent directory
try:
    _common_path = Path(__file__).resolve().parents[2] / "common"
    if str(_common_path) not in sys.path:
        sys.path.insert(0, str(_common_path))
    from status_helper import format_status, normalize_status
except ImportError:
    def normalize_status(raw: str | None) -> str:
        if not raw:
            return "BACKLOG"
        s = raw.replace("`", "").strip()
        cleaned = re.sub(r"^[^\w]+", "", s).strip().upper()
        return cleaned if cleaned else "BACKLOG"

    def format_status(raw: str | None) -> str:
        canon = normalize_status(raw)
        icons = {
            "BACKLOG": "📥 BACKLOG",
            "BLOCKED": "⛔ BLOCKED",
            "READY": "🟢 READY",
            "SPEC_DRAFT": "📝 SPEC_DRAFT",
            "AWAITING_APPROVAL": "⏳ AWAITING_APPROVAL",
            "APPROVED": "🆗 APPROVED",
            "IN_PROGRESS": "🔄 IN_PROGRESS",
            "IMPLEMENTED_AWAITING_AUDIT": "🧪 IMPLEMENTED_AWAITING_AUDIT",
            "AUDIT_FAIL": "❌ AUDIT_FAIL",
            "READY_TO_PUBLISH": "🚀 READY_TO_PUBLISH",
            "DONE": "✅ DONE",
            "PAUSED": "⏸️ PAUSED",
        }
        return icons.get(canon, canon)


def find_workspace_root(start_dir: Path | None = None) -> Path:
    return _ws_find_workspace_root(start_dir)


def run_git(repo_dir: Path, *args: str) -> tuple[int, str, str]:
    res = subprocess.run(
        ["git", "-C", str(repo_dir), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    return res.returncode, res.stdout.strip(), res.stderr.strip()


def resolve_member_id(workspace_root: Path, member_override: str | None = None) -> str:
    if member_override and member_override.strip():
        return member_override.strip().lower()

    member_file = workspace_root / ".agent" / "member.local.yaml"
    if member_file.is_file():
        content = member_file.read_text(encoding="utf-8")
        match = re.search(r"member_id:\s*([^\s#]+)", content)
        if match:
            return match.group(1).strip().lower()

    raise ValueError(
        "Missing .agent/member.local.yaml (or --member-id). Ask the user for project_name and member identity first."
    )


# Statuses that stop the run before any task branch is set up.
SYNC_ERRORS = (
    "FETCH_FAILED", "DIVERGED", "DIRTY_WORKTREE", "PULL_FAILED", "REF_UPDATE_FAILED",
    "LEDGER_RECORD_DROPPED", "LEDGER_CHECK_FAILED",
)


def check_incoming_ledger(repo_dir: Path, local_sha: str, remote_sha: str, remote: str, branch: str) -> dict | None:
    """Refuse a remote main whose new merges dropped a DECISIONS.md record; None when there is nothing to report."""
    try:
        if not ledger_exists(repo_dir, local_sha, LEDGER_FILE) and not ledger_exists(repo_dir, remote_sha, LEDGER_FILE):
            return None
        report = check_range(repo_dir, local_sha, remote_sha, LEDGER_FILE)
    except LedgerGuardError as error:
        return {
            "status": "LEDGER_CHECK_FAILED",
            "message": f"Cannot check the {LEDGER_FILE} records of {remote}/{branch} ({error}); local {branch} was not moved.",
        }
    if report.ok:
        return None
    dropped = [f"{f.record.dec_id} '{f.record.title}' (merge {f.merge[:7]}, parent {f.parent[:7]})" for f in report.dropped]
    return {
        "status": "LEDGER_RECORD_DROPPED",
        "records": [{"dec_id": f.record.dec_id, "title": f.record.title, "merge": f.merge, "parent": f.parent} for f in report.dropped],
        "message": (
            f"{remote}/{branch} has merge(s) that dropped {len(dropped)} record(s) of {LEDGER_FILE}: {'; '.join(dropped)}. "
            f"Restore them on {branch} with an append-only commit and tell Billy; local {branch} was not moved."
        ),
    }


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

    # 2. Check worktree cleanliness (exempt atomic claims in smart5-docs created during pick-task Step 3)
    code, status_out, _ = run_git(repo_dir, "status", "--porcelain")
    dirty_lines = [
        l for l in status_out.splitlines()
        if not re.search(r"agent-work/claims/.*\.json$", l.strip())
    ]
    is_dirty = bool(dirty_lines)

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

    ledger_problem = check_incoming_ledger(repo_dir, local_main_sha, remote_main_sha, remote, branch)
    if ledger_problem:
        return {
            "repo": repo_name,
            "current_branch": current_branch,
            "local_sha": local_main_sha,
            "remote_sha": remote_main_sha,
            **ledger_problem,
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


def resolve_task_metadata(tasks_file: Path, task_id: str) -> dict:
    """Ledger facts for `task_id`, matched on the Task cell only and read by header name."""
    if not tasks_file.is_file():
        return {}
    row = find_task_row(tasks_file, task_id)
    if row is None:
        return {}
    return {
        "task_id": row.task_id,
        "repo_column": row.repo,
        "description": row.description,
        "status": normalize_status(row.raw_status),
        "lead": row.lead,
        "assignee": row.assignee,
        "existing_branch": row.branch,
    }


def map_repo_column_to_dirs(repo_col: str, workspace_root: Path | None = None) -> list[str]:
    """Repositories named by a ledger Repo cell; uses .agent/team.yaml when workspace_root is given."""
    if workspace_root is not None:
        cfg = load_project_config(workspace_root)
        return config_repos_for(repo_col, cfg)
    return repos_for(repo_col)


def setup_task_branch(
    workspace_root: Path,
    task_id: str,
    member_id: str,
    custom_branch: str | None = None,
) -> dict:
    """Setup and switch to the task branch according to team naming convention.

    Convention: <member>-<YYYYMMDD>-<task_id>
    If task already has a branch in TASKS.md, branch off from that existing branch.
    Otherwise branch off from updated main.
    """
    cfg = load_project_config(workspace_root)
    if cfg.source == "missing":
        return {
            "status": "MISSING_TEAM_CONFIG",
            "message": "No .agent/team.yaml or task ledger found. Scan workspace, ask user, and create .agent/team.yaml.",
        }
    docs_dir = cfg.docs_path(workspace_root)
    tasks_file = docs_dir / "agent-work" / "TASKS.md"
    current_file = docs_dir / "agent-work" / "CURRENT.md"

    task_meta = resolve_task_metadata(tasks_file, task_id)
    if not task_meta:
        return {
            "status": "TASK_NOT_FOUND",
            "message": f"Task {task_id} not found in {tasks_file}",
        }

    today_str = datetime.now().strftime("%Y%m%d")
    clean_task_slug = task_id.lower()
    new_branch_name = custom_branch or f"{member_id.lower()}-{today_str}-{clean_task_slug}"

    target_repos = map_repo_column_to_dirs(task_meta.get("repo_column", "Docs"), workspace_root=workspace_root)
    existing_branch = task_meta.get("existing_branch", "").strip()

    # Every repository must be clean before any of them is switched: a claim that stops halfway leaves
    # the first repositories on the task branch and the ledger unchanged. Atomic claim files created in
    # docs during pick-task Step 3 are exempt.
    claimable = []
    for r_name in target_repos:
        repo_dir = cfg.repo_dir(workspace_root, r_name)
        if not repo_dir.is_dir() or not (repo_dir / ".git").is_dir():
            continue
        code, status_out, _ = run_git(repo_dir, "status", "--porcelain")
        dirty_lines = [
            l for l in status_out.splitlines()
            if not re.search(r"agent-work/claims/.*\.json$", l.strip())
        ]
        if dirty_lines:
            return {
                "status": "DIRTY_WORKTREE",
                "repo": r_name,
                "message": f"Cannot create or switch branch in {r_name}: worktree has uncommitted changes.",
            }
        claimable.append((r_name, repo_dir))

    if target_repos and not claimable:
        return {
            "status": "NO_TARGET_REPOSITORY",
            "message": f"None of {target_repos} is cloned in {workspace_root}; clone it before claiming {task_id}.",
        }

    switched_repos = []
    for r_name, repo_dir in claimable:
        # Check if new branch already exists locally
        code, _, _ = run_git(repo_dir, "rev-parse", "--verify", f"refs/heads/{new_branch_name}")
        if code == 0:
            # Switch to existing
            code_switch, _out, err_switch = run_git(repo_dir, "switch", new_branch_name)
            if code_switch != 0:
                return {
                    "status": "BRANCH_SWITCH_FAILED",
                    "repo": r_name,
                    "message": f"Failed to switch to existing branch '{new_branch_name}' in {r_name}: {err_switch}",
                }
            switched_repos.append({"repo": r_name, "branch": new_branch_name, "action": "SWITCHED_EXISTING"})
            continue

        # Determine base branch
        base_branch = "main"
        if existing_branch and existing_branch not in ("—", "-", "None", "null", ""):
            # Check if existing branch is available locally
            code_base, _, _ = run_git(repo_dir, "rev-parse", "--verify", f"refs/heads/{existing_branch}")
            if code_base == 0:
                base_branch = existing_branch
            else:
                # Check remote tracking
                code_rem, _, _ = run_git(repo_dir, "rev-parse", "--verify", f"refs/remotes/origin/{existing_branch}")
                if code_rem == 0:
                    base_branch = f"origin/{existing_branch}"

        # Create new branch from base_branch
        code_create, out_c, err_c = run_git(repo_dir, "switch", "-c", new_branch_name, base_branch)
        if code_create != 0:
            return {
                "status": "BRANCH_CREATION_FAILED",
                "repo": r_name,
                "message": f"Failed to create branch '{new_branch_name}' from '{base_branch}': {err_c}",
            }
        switched_repos.append({"repo": r_name, "branch": new_branch_name, "base": base_branch, "action": "CREATED_NEW"})

    # Update TASKS.md: only the row whose Task cell equals the task id, cells located by header name.
    if tasks_file.is_file():
        row = find_task_row(tasks_file, task_id)
        columns = row.columns if row else {}
        if row and {"status", "assignee", "branch"} <= columns.keys():
            lines = tasks_file.read_text(encoding="utf-8").splitlines()
            parts = lines[row.line_index].split("|")
            if len(parts) > max(columns["status"], columns["assignee"], columns["branch"]):
                parts[columns["status"]] = f" {format_status('IN_PROGRESS')} "
                parts[columns["assignee"]] = f" {member_id} "
                parts[columns["branch"]] = f" {new_branch_name} "
                lines[row.line_index] = "|".join(parts)
                tasks_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # CURRENT.md is local-only state (gitignored since smart5-docs e2488aa) and absent in most clones.
    # Say so instead of skipping silently; the ledger in TASKS.md stays the authority.
    notices: list[str] = []
    if not current_file.is_file():
        notices.append("agent-work/CURRENT.md is not present in this clone, so it was not updated; TASKS.md carries the task state")

    # Update CURRENT.md
    if current_file.is_file():
        c_lines = current_file.read_text(encoding="utf-8").splitlines()
        new_c_lines = []
        in_frontmatter = False
        fm_count = 0
        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        for line in c_lines:
            if line.strip() == "```yaml":
                in_frontmatter = True
                new_c_lines.append(line)
                continue
            if in_frontmatter and line.strip() == "```":
                in_frontmatter = False
                new_c_lines.append(line)
                continue
            if in_frontmatter:
                if line.startswith("task:"):
                    new_c_lines.append(f"task: {task_id}")
                elif line.startswith("status:"):
                    new_c_lines.append("status: IN_PROGRESS")
                elif line.startswith("assignee:"):
                    new_c_lines.append(f"assignee: {member_id}")
                elif line.startswith("branch:"):
                    new_c_lines.append(f"branch: {new_branch_name}")
                elif line.startswith("updated_at_utc:"):
                    new_c_lines.append(f"updated_at_utc: {now_utc}")
                else:
                    new_c_lines.append(line)
            else:
                new_c_lines.append(line)
        current_file.write_text("\n".join(new_c_lines) + "\n", encoding="utf-8")

    return {
        "status": "SUCCESS",
        "task_id": task_id,
        "branch": new_branch_name,
        "member_id": member_id,
        "switched_repos": switched_repos,
        "notices": notices,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", default=None, help="Workspace root directory")
    parser.add_argument("--repos", nargs="*", default=None, help="List of repository names to sync")
    parser.add_argument("--remote", default="origin", help="Git remote name (default: origin)")
    parser.add_argument("--branch", default="main", help="Base branch name (default: main)")
    parser.add_argument("--check-only", action="store_true", help="Only check synchronization status without pulling")
    parser.add_argument("--task-id", default=None, help="Target Smart5 task ID to claim and setup branch for")
    parser.add_argument("--member-id", default=None, help="Member ID claiming the task (defaults to member.local.yaml or billy)")
    parser.add_argument("--custom-branch", default=None, help="Optional custom branch name override")

    args = parser.parse_args()
    workspace_root = find_workspace_root(Path(args.workspace) if args.workspace else None)
    cfg = load_project_config(workspace_root)

    repos_to_sync = args.repos
    if not repos_to_sync:
        if cfg.source == "missing":
            print(
                "ERROR: No .agent/team.yaml or task ledger found. Scan workspace, ask user, and create .agent/team.yaml.",
                file=sys.stderr,
            )
            return 2
        repos_to_sync = [r.path for r in cfg.repositories] or ([cfg.docs_repo] if cfg.docs_repo else [])

    results = []
    has_error = False

    print(f"=== Synchronizing '{args.branch}' across {len(repos_to_sync)} repositories ===")
    for r in repos_to_sync:
        repo_dir = workspace_root if r in ("", ".") else (workspace_root / r)
        if not repo_dir.is_dir():
            continue

        res = sync_repository_main(repo_dir, remote=args.remote, branch=args.branch, check_only=args.check_only)
        results.append(res)
        status = res.get("status")
        msg = res.get("message")
        print(f"[{status:12}] {r}: {msg}")

        if status in SYNC_ERRORS:
            has_error = True

    print("\nSummary: " + json.dumps({
        "total": len(results),
        "synced_or_ok": sum(1 for r in results if r.get("status") in ("UP_TO_DATE", "PULLED", "REF_UPDATED", "NO_REMOTE")),
        "errors": sum(1 for r in results if r.get("status") in SYNC_ERRORS),
    }))

    if has_error:
        print("\nERROR: Cannot proceed with branch setup because main synchronization failed.", file=sys.stderr)
        return 1

    # Task Branch Setup if --task-id is provided
    if args.task_id:
        member_id = resolve_member_id(workspace_root, args.member_id)
        print(f"\n=== Auto-Setting Up Task Branch for {args.task_id} (Member: {member_id}) ===")
        b_res = setup_task_branch(
            workspace_root=workspace_root,
            task_id=args.task_id,
            member_id=member_id,
            custom_branch=args.custom_branch,
        )
        for note in b_res.get("notices", []):
            print(f"NOTICE: {note}")
        print(json.dumps(b_res, indent=2))
        if b_res.get("status") != "SUCCESS":
            return 2

    return 0


if __name__ == "__main__":
    sys.exit(main())
