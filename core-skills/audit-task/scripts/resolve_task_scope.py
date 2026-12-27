#!/usr/bin/env python3
"""Resolve task scope, check workspace eligibility, and freeze audit manifest.

Validates task ID, checks status in TASKS.md, inspects affected repositories,
verifies clean worktrees, resolves base and target SHAs, and writes manifest.json.
"""

import argparse
import datetime
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from classify_change import (  # noqa: E402
    _role_map_from_workspace,
    audit_depth_for,
    classify,
    collect_changes,
    dependency_cone,
    domain_applicability,
    effective_classification,
)
from workspace_state import (  # noqa: E402
    Change,
    config_repos_for,
    find_task_row,
    is_generated_record,
    load_project_config,
    normalize_status,
    read_plan_header,
    repos_for,
    sha256_file,
    spec_ids,
    spec_paths,
)


def compute_sha256(file_path: Path) -> str:
    return sha256_file(file_path)


def git_cmd(repo_path: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo_path), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def parse_tasks_ledger(tasks_file: Path, task_id: str) -> dict:
    """Ledger row for `task_id`, matched on the Task cell only (never on Depends on or Description)."""
    if not tasks_file.is_file():
        return {}
    row = find_task_row(tasks_file, task_id)
    if row is None:
        return {}
    return {
        "task_id": row.task_id,
        "repo_column": row.repo,
        "description": row.description,
        "depends_on": row.depends_on,
        "spec": row.spec,
        "gate": row.gate,
        "status": row.raw_status,
        "lead": row.lead,
        "assignee": row.assignee,
        "branch": row.branch,
        "audit_status": row.audit_status,
    }


def _change_from_label(label: str) -> Change:
    repo, _separator, path = label.partition(":")
    return Change(repo, path, "M")


def resolve_scope(workspace_root: Path, task_id: str) -> dict:
    ineligibility_reasons = []
    cfg = load_project_config(workspace_root)
    if cfg.source == "missing":
        return {
            "task_id": task_id,
            "eligible": False,
            "ineligibility_reasons": ["No .agent/team.yaml or task ledger found. Scan workspace, ask user, and create .agent/team.yaml."],
            "repositories": {},
            "changed_files": [],
        }
    docs_root = cfg.docs_path(workspace_root)
    tasks_file = docs_root / "agent-work" / "TASKS.md"
    task_info = parse_tasks_ledger(tasks_file, task_id)

    if not task_info:
        ineligibility_reasons.append(f"Task {task_id} not found in {tasks_file}")

    task_status = normalize_status(task_info.get("status", ""))
    if task_status and task_status != "IMPLEMENTED_AWAITING_AUDIT":
        ineligibility_reasons.append(
            f"Task status is '{task_status}', expected 'IMPLEMENTED_AWAITING_AUDIT'"
        )

    # Resolve SPEC and Plan. A Spec cell of "—", "None" or "TBD…" names no SPEC; an anchor such as
    # "SPEC-E00 §data" or an addendum name resolves to its own file under specs/.
    spec_cell = task_info.get("spec", "")
    spec_files = spec_paths(spec_cell, docs_root)
    spec_sha256 = ""
    for spec_file in spec_files:
        digest = compute_sha256(spec_file)
        if not digest:
            ineligibility_reasons.append(f"SPEC file missing or empty: specs/{spec_file.name}")
        elif not spec_sha256:
            spec_sha256 = digest

    plan_path = docs_root / "agent-work" / "plans" / f"{task_id}.md"
    plan_sha256 = compute_sha256(plan_path)
    if not plan_sha256:
        ineligibility_reasons.append(f"Implementation plan missing: agent-work/plans/{task_id}.md")

    # Determine affected repositories; the docs repository always carries the plan and audit records.
    target_repo_names = config_repos_for(task_info.get("repo_column", ""), cfg)
    if cfg.docs_repo and cfg.docs_repo not in target_repo_names:
        target_repo_names.append(cfg.docs_repo)

    repos_manifest = {}
    all_changed_files = []

    for r_name in target_repo_names:
        r_path = cfg.repo_dir(workspace_root, r_name)
        if not r_path.is_dir() or not (r_path / ".git").is_dir():
            ineligibility_reasons.append(f"Repository {r_name} not found or not a git repo at {r_path}")
            continue

        # Check working tree cleanliness
        status_res = git_cmd(r_path, "status", "--porcelain")
        dirty = bool(status_res.stdout.strip())
        if dirty:
            ineligibility_reasons.append(f"Repository {r_name} has uncommitted changes (dirty worktree)")

        branch_res = git_cmd(r_path, "branch", "--show-current")
        branch = branch_res.stdout.strip()

        head_res = git_cmd(r_path, "rev-parse", "HEAD")
        target_sha = head_res.stdout.strip()
        if not target_sha:
            ineligibility_reasons.append(f"Failed to resolve target HEAD SHA for {r_name}")

        # Base SHA: merge base with origin/main or main
        base_res = git_cmd(r_path, "merge-base", "origin/main", "HEAD")
        if base_res.returncode != 0:
            base_res = git_cmd(r_path, "merge-base", "main", "HEAD")
        base_sha = base_res.stdout.strip() or target_sha

        # List changed files between base and target
        diff_files_res = git_cmd(r_path, "diff", "--name-status", f"{base_sha}..{target_sha}" if base_sha != target_sha else "HEAD~1..HEAD")
        changed = []
        if diff_files_res.returncode == 0 and diff_files_res.stdout.strip():
            for line in diff_files_res.stdout.splitlines():
                parts = line.strip().split(maxsplit=1)
                if len(parts) == 2:
                    change_type, f_rel = parts
                    changed.append({"repository": r_name, "path": f_rel, "change_type": change_type})
                    all_changed_files.append({"repository": r_name, "path": f_rel, "change_type": change_type})

        # Commits on branch
        log_res = git_cmd(r_path, "log", "--oneline", f"{base_sha}..{target_sha}" if base_sha != target_sha else "-n", "1")
        commits = [c.strip() for c in log_res.stdout.splitlines() if c.strip()]

        repos_manifest[r_name] = {
            "path": f"../{r_name}",
            "branch": branch,
            "base_sha": base_sha,
            "target_sha": target_sha,
            "dirty": dirty,
            "commits": commits,
            "changed_files_count": len(changed),
        }

    now_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Classification and domain applicability come from the real task diff, never from the plan alone.
    # Generated task records under <docs_root>/agent-work (plans, audits, reviews, epic audits, evidence) are
    # not the change; the governance ledgers are (the same filter as task_reviewer.py and audit_preflight.py).
    header = read_plan_header(plan_path.read_text(encoding="utf-8") if plan_path.is_file() else "")
    diff_changes, diff_lines, diff_warnings = collect_changes(workspace_root, list(repos_manifest))
    docs_repo = cfg.docs_repo if cfg.source != "missing" else "docs"
    docs_subpath = cfg.docs_subpath if cfg.source != "missing" else ""
    diff_changes = [
        c for c in diff_changes if not is_generated_record(c.repo, c.path, docs_repo=docs_repo, docs_subpath=docs_subpath)
    ]
    diff_lines = {
        k: v for k, v in diff_lines.items() if not is_generated_record(*k, docs_repo=docs_repo, docs_subpath=docs_subpath)
    }
    role_map = _role_map_from_workspace(workspace_root)
    cone = dependency_cone(workspace_root, diff_changes)
    related = [_change_from_label(label) for label in cone["consumers"]]
    applicability = domain_applicability(diff_changes, diff_lines, related=related, role_map=role_map)
    if diff_warnings:
        # An unreadable diff proves nothing, so it must neither lower the class nor seed any N/A record.
        ineligibility_reasons.append("The task diff cannot be read: " + "; ".join(diff_warnings))
        computed_class, requires_pg, risk_signals = "UNVERIFIED", False, []
        effective = effective_classification(header.classification, "HEAVY")
        applicability = [
            {**item, "applies": True, "reason": "the task diff cannot be read, so every domain is treated as applicable"} for item in applicability
        ]
    else:
        computed = classify(diff_changes, diff_lines, role_map=role_map)
        computed_class, requires_pg, risk_signals = computed.classification, computed.requires_pg_evidence, computed.risk_signals
        effective = effective_classification(header.classification, computed_class)

    manifest = {
        "$schema": "https://example.invalid/schemas/audit-manifest.schema.json",
        "schema_version": 2,
        "task_id": task_id,
        "spec_id": ", ".join(spec_ids(spec_cell)),
        "spec_sha256": spec_sha256,
        "plan_path": str(plan_path.relative_to(workspace_root)) if plan_path and plan_path.is_file() else f"{cfg.docs_root}/agent-work/plans/{task_id}.md",
        "plan_sha256": plan_sha256,
        "audit_started_at": now_utc,
        "is_eligible": len(ineligibility_reasons) == 0,
        "ineligibility_reasons": ineligibility_reasons,
        "classification_declared": header.classification,
        "classification_computed": computed_class,
        "classification": effective,
        "audit_depth": audit_depth_for(effective),
        "requires_pg_evidence": requires_pg,
        "risk_signals": risk_signals,
        "classification_warnings": diff_warnings,
        "domain_applicability": applicability,
        "repositories": repos_manifest,
        "changed_files": all_changed_files,
        "dependency_cone": cone,
    }

    return manifest


def seed_evidence_records(manifest: dict) -> list[dict]:
    """One auto-generated N/A coverage record for every domain the diff does not touch."""
    return [
        {
            "type": "domain_coverage",
            "domain": item["domain"],
            "status": "N/A",
            "applicability_reason": item["reason"],
            "auto_generated": True,
            "rule_id": item["rule_id"],
            "evidence_refs": [],
            "finding_refs": [],
        }
        for item in manifest.get("domain_applicability", [])
        if not item["applies"]
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-id", required=True, help="Task ID (e.g. TASK-E01-002)")
    parser.add_argument("--workspace", type=Path, default=Path("."), help="Workspace root directory")
    parser.add_argument("--output", type=Path, default=None, help="Output manifest.json path")
    parser.add_argument(
        "--seed-evidence", type=Path, default=None,
        help="Write auto-generated N/A coverage records (one per untouched domain) to this evidence.jsonl path",
    )
    args = parser.parse_args()

    workspace_root = args.workspace.resolve()
    if args.seed_evidence and args.seed_evidence.is_file() and args.seed_evidence.stat().st_size > 0:
        # Phase 6 appends command and coverage records to this file; truncating it would lose them.
        print(
            f"error: refusing to overwrite {args.seed_evidence}, which already holds evidence; "
            "delete it first or seed a new file",
            file=sys.stderr,
        )
        return 2
    manifest = resolve_scope(workspace_root, args.task_id)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"Manifest written to {args.output}")

    if args.seed_evidence:
        args.seed_evidence.parent.mkdir(parents=True, exist_ok=True)
        records = seed_evidence_records(manifest)
        args.seed_evidence.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
        print(f"Seeded {len(records)} auto N/A record(s) to {args.seed_evidence}", file=sys.stderr)

    print(json.dumps(manifest, indent=2))
    return 0 if manifest["is_eligible"] else 1


if __name__ == "__main__":
    sys.exit(main())
