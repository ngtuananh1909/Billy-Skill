#!/usr/bin/env python3
"""Verify task audit ledger for an Epic.

Phase 2 of /audit-epic:
- Iterates over all tasks in the Epic declared in manifest.json.
- Checks status in TASKS.md.
- Inspects smart5-docs/agent-work/audits/<TASK-ID>/ for v2 structured artifacts or legacy v1 reports.
- Checks if task target commit SHA is an ancestor in the current target branch history.
- Produces task_ledger.json.
"""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from workspace_state import config_repos_for, load_project_config  # noqa: E402

# Attempt importing status_helper from common
try:
    _common_path = Path(__file__).resolve().parents[2] / "common"
    if str(_common_path) not in sys.path:
        sys.path.insert(0, str(_common_path))
    from status_helper import normalize_status
except ImportError:
    def normalize_status(raw: str | None) -> str:
        if not raw:
            return "BACKLOG"
        s = raw.replace("`", "").strip()
        cleaned = re.sub(r"^[^\w]+", "", s).strip().upper()
        return cleaned if cleaned else "BACKLOG"



def git_cmd(repo_path: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo_path), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def is_commit_ancestor(repo_path: Path, commit_sha: str) -> bool:
    """Check if commit_sha is an ancestor of HEAD in repo_path."""
    if not repo_path.is_dir() or not commit_sha:
        return False
    # If commit does not exist in repo, rev-parse fails
    res_parse = git_cmd(repo_path, "rev-parse", "--verify", f"{commit_sha}^{{commit}}")
    if res_parse.returncode != 0:
        return False
    # Check merge-base ancestor
    res = git_cmd(repo_path, "merge-base", "--is-ancestor", commit_sha, "HEAD")
    return res.returncode == 0


def parse_tasks_ledger_map(tasks_file: Path) -> dict[str, dict]:
    """Parse TASKS.md into a map of task_id -> dict."""
    if not tasks_file.is_file():
        return {}

    content = tasks_file.read_text(encoding="utf-8")
    task_map = {}

    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("|") and ("TASK-" in stripped):
            parts = [p.strip() for p in stripped.split("|")]
            parts = [p for p in parts if p]
            if len(parts) >= 7 and parts[0].startswith("TASK-"):
                task_map[parts[0]] = {
                    "task_id": parts[0],
                    "repo_column": parts[1],
                    "title": parts[2],
                    "depends_on": parts[3] if len(parts) > 3 else "",
                    "spec": parts[4] if len(parts) > 4 else "",
                    "gate": parts[5] if len(parts) > 5 else "",
                    "status": parts[6] if len(parts) > 6 else "",
                    "lead": parts[7] if len(parts) > 7 else "",
                    "assignee": parts[8] if len(parts) > 8 else "",
                    "branch": parts[10] if len(parts) > 10 else "",
                    "audit_status_table": parts[11] if len(parts) > 11 else "",
                    "test_evidence": parts[12] if len(parts) > 12 else "",
                }
    return task_map


RECORDED_VERDICTS = {"PASS", "PASS_WITH_WARNINGS", "AUDIT_FAIL", "BLOCKED", "INVALID_STATE", "STALE"}


def is_preexisting_finding(finding: dict) -> bool:
    """Same predicate as audit-task's workspace_state.is_preexisting (a test keeps them identical).

    A pre-existing finding is logged for the backlog and never fails a task or an epic. A finding that
    breaks a required dependency always counts, even when the underlying debt predates the task.
    """
    scope = str(finding.get("scope_classification") or "").strip().upper()
    if scope in ("REQUIRED_DEPENDENCY", "INTRODUCED_BY_TASK", "EXPOSED_BY_TASK"):
        return False
    if scope == "PRE_EXISTING_OUT_OF_SCOPE":
        return True
    return finding.get("is_preexisting") is True


def read_recorded_verdict(attempt_dir: Path) -> str:
    """The verdict audit-task wrote to verdict.json: '' when the file is absent, INVALID_STATE when it is unusable.

    A verdict file that exists but cannot be trusted is not ignored: falling back to the findings could turn a
    recorded AUDIT_FAIL into a pass.
    """
    path = attempt_dir / "verdict.json"
    if not path.is_file():
        return ""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "INVALID_STATE"
    verdict = data.get("verdict") if isinstance(data, dict) else None
    return verdict if verdict in RECORDED_VERDICTS else "INVALID_STATE"


def read_recorded_preflight(attempt_dir: Path) -> str:
    """The Phase 0 result audit-task recorded in verdict.json ('' for attempts that predate it)."""
    try:
        data = json.loads((attempt_dir / "verdict.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    value = data.get("preflight") if isinstance(data, dict) else ""
    return value if isinstance(value, str) else ""


def derive_verdict_from_findings(findings_path: Path) -> str:
    """Fallback for attempts without verdict.json: blocking findings are task-related P0-P2 findings."""
    if not findings_path.is_file():
        return "INVALID_STATE"
    try:
        findings = json.loads(findings_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "INVALID_STATE"
    if isinstance(findings, dict):
        findings = findings.get("findings", [])
    findings = [f for f in findings if isinstance(f, dict)]
    if any(f.get("severity") in ("P0", "P1", "P2") and not is_preexisting_finding(f) for f in findings):
        return "AUDIT_FAIL"
    if findings:
        return "PASS_WITH_WARNINGS"
    return "PASS"


def inspect_task_audit(
    audits_dir: Path,
    task_id: str,
    legacy_registry_file: Path | None = None,
) -> dict:
    """Inspect smart5-docs/agent-work/audits/<TASK-ID>/ to determine audit status."""
    task_audit_dir = audits_dir / task_id

    # Check legacy registry first if present
    is_known_legacy = False
    if legacy_registry_file and legacy_registry_file.is_file():
        reg_content = legacy_registry_file.read_text(encoding="utf-8")
        if task_id in reg_content:
            is_known_legacy = True

    if not task_audit_dir.is_dir():
        return {
            "audit_status": "LEGACY_V1" if is_known_legacy else "NOT_AUDITED",
            "audit_attempt": 0,
            "audit_verdict": "UNKNOWN",
            "commit_sha": "",
            "evidence_valid": False,
        }

    # Look for attempt directories (e.g. attempt-001, attempt-002)
    attempt_dirs = sorted(
        [d for d in task_audit_dir.glob("attempt-*") if d.is_dir()],
        key=lambda d: d.name,
    )

    if attempt_dirs:
        latest_attempt_dir = attempt_dirs[-1]
        manifest_p = latest_attempt_dir / "manifest.json"
        findings_p = latest_attempt_dir / "findings.json"
        evidence_p = latest_attempt_dir / "evidence.jsonl"
        report_p = latest_attempt_dir / "report.md"

        if manifest_p.is_file():
            try:
                t_manifest = json.loads(manifest_p.read_text(encoding="utf-8"))
                if t_manifest.get("schema_version") == 2:
                    # Attempt number from folder or manifest
                    match = re.search(r"attempt-(\d+)", latest_attempt_dir.name)
                    attempt_num = int(match.group(1)) if match else 1

                    # Commit SHAs from task manifest (all repositories with a SHA, dict or list form)
                    repo_commits: list[dict] = []
                    repos = t_manifest.get("repositories", {})
                    if isinstance(repos, dict):
                        repo_items = list(repos.items())
                    elif isinstance(repos, list):
                        repo_items = [
                            (repo.get("name", "") if isinstance(repo, dict) else "", repo)
                            for repo in repos
                        ]
                    else:
                        repo_items = []
                    for repo_name, repo in repo_items:
                        if isinstance(repo, dict):
                            found = repo.get("target_sha") or repo.get("target_commit_sha") or repo.get("commit_sha") or ""
                            base = repo.get("base_sha") or repo.get("base_commit_sha") or ""
                            if found or base:
                                repo_commits.append(
                                    {
                                        "repo": str(repo_name or ""),
                                        "target_sha": str(found or base),
                                        "base_sha": str(base or found),
                                    }
                                )
                    commit_sha = repo_commits[0]["target_sha"] if repo_commits else ""
                    commit_repo = repo_commits[0]["repo"] if repo_commits else ""

                    # The verdict the task audit recorded (verdict.json); older attempts have none, so the
                    # findings are judged with the same pre-existing rule the audit-task verdict engine uses.
                    verdict = read_recorded_verdict(latest_attempt_dir) or derive_verdict_from_findings(findings_p)

                    return {
                        "audit_status": "VALID_V2",
                        "audit_attempt": attempt_num,
                        "audit_verdict": verdict,
                        "commit_sha": commit_sha,
                        "commit_repo": commit_repo,
                        "repo_commits": repo_commits,
                        "preflight": read_recorded_preflight(latest_attempt_dir),
                        "evidence_valid": evidence_p.is_file() and report_p.is_file(),
                    }
            except json.JSONDecodeError:
                pass

    # Check for legacy single markdown file e.g. attempt-001.md
    legacy_files = list(task_audit_dir.glob("attempt-*.md"))
    if legacy_files or is_known_legacy:
        return {
            "audit_status": "LEGACY_V1",
            "audit_attempt": 1,
            "audit_verdict": "PASS",  # Historical claims
            "commit_sha": "",
            "evidence_valid": False,  # Missing v2 structured evidence
        }

    return {
        "audit_status": "NOT_AUDITED",
        "audit_attempt": 0,
        "audit_verdict": "UNKNOWN",
        "commit_sha": "",
        "evidence_valid": False,
    }


def map_repo_name(repo_column: str, workspace_root: Path | None = None) -> str:
    if workspace_root is not None:
        cfg = load_project_config(workspace_root)
        if cfg.source in ("team_yaml", "on_disk_ba"):
            mapped = config_repos_for(repo_column, cfg)
            if mapped:
                return mapped[0]
    col = repo_column.strip().lower()
    if "smart5-skill" in col or "tooling" in col:
        return "Smart5-Skill"
    if "smart5-kb" in col or re.search(r"\bkb\b", col):
        return "smart5-kb"
    if re.search(r"\bai\b", col) or "smart5-ai" in col:
        return "smart5-AI"
    if "backend" in col:
        return "smart5-backend"
    if "frontend" in col:
        return "smart5-frontend"
    if "gateway" in col:
        return "smart5-gateway"
    if "doc" in col or "primary" in col:
        return "smart5-docs"
    return "smart5-backend"


def _incomplete_reason(task_status: str, audit_status: str, audit_info: dict, in_target: bool, commit_sha: str) -> str:
    """Why a task does not count as completed, in one phrase the epic report can show."""
    if task_status not in ("DONE", "READY_TO_PUBLISH"):
        return f"ledger status is {task_status}"
    if audit_status != "VALID_V2":
        return f"audit status is {audit_status}"
    if audit_info.get("preflight") == "SKIPPED_NO_WORKSPACE":
        return "the latest attempt skipped the Phase 0 preflight (run without --workspace)"
    if audit_info["audit_verdict"] not in ("PASS", "PASS_WITH_WARNINGS"):
        return f"the latest attempt {audit_info.get('audit_attempt', '?')} is {audit_info['audit_verdict']}"
    if not commit_sha:
        return "no audited commit SHA is recorded"
    if not in_target:
        return "the audited commit is not in the repository's history"
    return "incomplete"


def verify_task_ledger(
    workspace_root: Path,
    manifest: dict,
) -> dict:
    cfg = load_project_config(workspace_root)
    docs_dir = cfg.docs_path(workspace_root) if cfg.source != "missing" else (workspace_root / "smart5-docs")
    tasks_file = docs_dir / "agent-work" / "TASKS.md"
    audits_dir = docs_dir / "agent-work" / "audits"
    legacy_reg = audits_dir / "LEGACY_AUDITS_REGISTRY.md"

    task_map = parse_tasks_ledger_map(tasks_file)
    task_ids = manifest.get("task_ids", [])

    tasks_evaluated = []
    completed_count = 0
    v2_audited_count = 0
    legacy_v1_count = 0
    incomplete_count = 0
    total_ancestry_checks = 0
    passed_ancestry_checks = 0

    for tid in task_ids:
        raw_info = task_map.get(
            tid,
            {
                "task_id": tid,
                "title": f"Task {tid}",
                "assignee": "unassigned",
                "status": "BACKLOG",
                "repo_column": "backend",
            },
        )

        audit_info = inspect_task_audit(audits_dir, tid, legacy_reg)
        task_status = normalize_status(raw_info.get("status", "BACKLOG"))

        repo_commits = audit_info.get("repo_commits") or []
        commit_sha = audit_info["commit_sha"]
        ancestry_checks: list[dict] = []

        if repo_commits:
            for rc in repo_commits:
                rname = rc.get("repo") or map_repo_name(raw_info.get("repo_column", ""), workspace_root=workspace_root)
                sha = rc.get("target_sha", "")
                rpath = workspace_root if rname in ("", ".") else (workspace_root / rname)
                if not sha:
                    ancestry_checks.append({"repo": rname, "commit_sha": "", "in_history": False, "reason": "missing commit SHA"})
                elif not rpath.is_dir():
                    ancestry_checks.append({"repo": rname, "commit_sha": sha, "in_history": False, "reason": f"repository directory '{rname}' not found"})
                else:
                    ok = is_commit_ancestor(rpath, sha)
                    ancestry_checks.append(
                        {
                            "repo": rname,
                            "commit_sha": sha,
                            "in_history": ok,
                            "reason": "" if ok else f"{sha[:8]} is not an ancestor of HEAD in {rname}",
                        }
                    )
            in_target = all(c["in_history"] for c in ancestry_checks)
        else:
            # Fallback to test_evidence SHA in TASKS.md when no task manifest repo_commits exist
            repo_name = audit_info.get("commit_repo") or map_repo_name(raw_info.get("repo_column", ""), workspace_root=workspace_root)
            repo_path = workspace_root if repo_name in ("", ".") else (workspace_root / repo_name)
            if not commit_sha and raw_info.get("test_evidence"):
                match = re.search(r"\b([0-9a-f]{7,40})\b", raw_info["test_evidence"])
                if match:
                    commit_sha = match.group(1)
            in_target = False
            if commit_sha:
                if repo_path.is_dir():
                    in_target = is_commit_ancestor(repo_path, commit_sha)
                    rsn = "" if in_target else f"{commit_sha[:8]} is not an ancestor of HEAD in {repo_name}"
                else:
                    rsn = f"repository directory '{repo_name}' not found"
                ancestry_checks.append(
                    {
                        "repo": repo_name,
                        "commit_sha": commit_sha,
                        "in_history": in_target,
                        "reason": rsn,
                    }
                )

        total_ancestry_checks += len(ancestry_checks)
        passed_ancestry_checks += sum(1 for c in ancestry_checks if c["in_history"])

        audit_status = audit_info["audit_status"]
        if audit_status == "VALID_V2":
            v2_audited_count += 1
        elif audit_status == "LEGACY_V1":
            legacy_v1_count += 1

        is_done = task_status in ("DONE", "READY_TO_PUBLISH")
        # A task whose latest attempt failed or is unusable is not complete, whatever the ledger status says.
        # An attempt written without --workspace never ran the Phase 0 preflight, so it cannot close a task.
        audit_passed = audit_info["audit_verdict"] in ("PASS", "PASS_WITH_WARNINGS") and audit_info.get("preflight") != "SKIPPED_NO_WORKSPACE"
        reason = ""
        if is_done and audit_status == "VALID_V2" and audit_passed and in_target:
            completed_count += 1
        else:
            incomplete_count += 1
            reason = _incomplete_reason(task_status, audit_status, audit_info, in_target, commit_sha)

        tasks_evaluated.append(
            {
                "task_id": tid,
                "title": raw_info.get("title", ""),
                "assignee": raw_info.get("assignee", ""),
                "status": task_status,
                "audit_status": audit_status,
                "audit_attempt": audit_info["audit_attempt"],
                "audit_verdict": audit_info["audit_verdict"],
                "commit_sha": commit_sha,
                "commit_in_target_history": in_target,
                "ancestry_checks": ancestry_checks,
                "preflight": audit_info.get("preflight", ""),
                "incomplete_reason": reason,
                "evidence_valid": audit_info["evidence_valid"],
            }
        )

    ledger = {
        "schema_version": 2,
        "epic_id": manifest.get("epic_id", ""),
        "total_tasks": len(tasks_evaluated),
        "completed_tasks": completed_count,
        "ancestry_summary": {
            "checks": total_ancestry_checks,
            "in_history": passed_ancestry_checks,
        },
        "tasks_summary": {
            "total": len(tasks_evaluated),
            "completed": completed_count,
            "v2_audited": v2_audited_count,
            "legacy_v1": legacy_v1_count,
            "incomplete": incomplete_count,
        },
        "tasks": tasks_evaluated,
    }

    return ledger


def main():
    parser = argparse.ArgumentParser(description="Verify task audit ledger for an Epic")
    parser.add_argument("--manifest", required=True, help="Path to manifest.json")
    parser.add_argument("--workspace", default=".", help="Workspace root directory")
    parser.add_argument("--output", help="Output path for task_ledger.json")

    args = parser.parse_args()
    manifest_p = Path(args.manifest).resolve()
    workspace_root = Path(args.workspace).resolve()

    if not manifest_p.is_file():
        print(f"Error: manifest file not found: {manifest_p}", file=sys.stderr)
        sys.exit(1)

    manifest = json.loads(manifest_p.read_text(encoding="utf-8"))
    ledger = verify_task_ledger(workspace_root=workspace_root, manifest=manifest)

    output_json = json.dumps(ledger, indent=2)
    if args.output:
        out_p = Path(args.output)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(output_json, encoding="utf-8")
        print(f"Task ledger written to {out_p}")
    else:
        print(output_json)


if __name__ == "__main__":
    main()
