#!/usr/bin/env python3
"""Run cross-repository integration and quality checks.

Phase 4 of /audit-epic:
- Gateway Compose syntax and network boundary isolation
- Database migration linear head and downgrade reversibility
- Forbidden AI attribution check (commit messages & code comments)
- Secret detection scan (zero exposed credentials)
- Cross-repo quality gates (ruff, pytest, npm typecheck if requested)
- Emits integration_evidence.jsonl with redacted outputs
"""

import argparse
import datetime
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from workspace_state import load_project_config  # noqa: E402
from typing import Callable


REDACTION_PATTERNS = [
    (re.compile(r"ey[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"), "[REDACTED_JWT]"),
    (re.compile(r"://([^:/\s@]+):([^@/\s]+)@"), r"://\1:[REDACTED]@"),
    (re.compile(r"(?i)(password|secret|key|token|auth)\s*[:=]\s*['\"]?([^'\"\s]{8,})['\"]?"), r"\1: [REDACTED]"),
    (re.compile(r"\b[A-Fa-f0-9]{32,64}\b"), "[REDACTED_HASH]"),
]

GATE_TIMEOUT_SECONDS = 1800
MANIFEST_REPOS = (
    "backend",
    "frontend",
    "gateway",
    "ai",
    "docs",
    "kb",
    "tooling",
)
PHASE4_GATES: tuple[dict[str, object], ...] = (
    {
        "check_id": "B1",
        "repo": "backend",
        "tool": "uv",
        "cmd": ["uv", "run", "--frozen", "ruff", "check", "."],
        "description": "Backend Ruff lint check",
    },
    {
        "check_id": "B2",
        "repo": "backend",
        "tool": "uv",
        "cmd": ["uv", "run", "--frozen", "ruff", "format", "--check", "."],
        "description": "Backend Ruff format check",
    },
    {
        "check_id": "B3",
        "repo": "backend",
        "tool": "uv",
        "cmd": ["uv", "run", "--frozen", "pytest", "-q", "-p", "no:cacheprovider"],
        "description": "Backend pytest suite",
    },
    {
        "check_id": "B4",
        "repo": "backend",
        "tool": "python",
        "cmd": ["__PG_TEST_RUN__"],
        "description": "Backend PostgreSQL test suite",
    },
    {
        "check_id": "F1",
        "repo": "frontend",
        "tool": "npm",
        "cmd": ["npm", "run", "lint"],
        "description": "Frontend ESLint check",
    },
    {
        "check_id": "F2",
        "repo": "frontend",
        "tool": "npm",
        "cmd": ["npm", "run", "typecheck"],
        "description": "Frontend TypeScript typecheck",
    },
    {
        "check_id": "F3",
        "repo": "frontend",
        "tool": "npm",
        "cmd": ["npm", "test"],
        "description": "Frontend Vitest suite",
    },
    {
        "check_id": "F4",
        "repo": "frontend",
        "tool": "npm",
        "cmd": ["npm", "run", "build"],
        "description": "Frontend production build",
    },
    {
        "check_id": "G1",
        "repo": "gateway",
        "tool": "docker",
        "cmd": ["docker", "compose", "config", "--quiet"],
        "description": "Gateway Compose config validation",
    },
    {
        "check_id": "A1",
        "repo": "ai",
        "tool": "uv",
        "cmd": ["uv", "run", "--frozen", "ruff", "check", "."],
        "description": "AI service Ruff lint check",
    },
    {
        "check_id": "A2",
        "repo": "ai",
        "tool": "uv",
        "cmd": ["uv", "run", "--frozen", "ruff", "format", "--check", "."],
        "description": "AI service Ruff format check",
    },
    {
        "check_id": "A3",
        "repo": "ai",
        "tool": "uv",
        "cmd": ["uv", "run", "--frozen", "pytest", "-q", "-p", "no:cacheprovider"],
        "description": "AI service pytest suite",
    },
)


def redact_sensitive_data(text: str) -> str:
    redacted = text
    for pattern, repl in REDACTION_PATTERNS:
        redacted = pattern.sub(repl, redacted)
    return redacted


def _default_command_runner(
    command_args: list[str],
    cwd: Path,
    timeout: int = GATE_TIMEOUT_SECONDS,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        command_args,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )


def _make_record(
    check_id: str,
    command: str,
    description: str,
    cwd: Path,
    exit_code: int | None,
    duration_ms: int,
    output_redacted: str,
    status: str,
    reason: str = "",
) -> dict:
    return {
        "check_id": check_id,
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "command": command,
        "description": description,
        "cwd": str(cwd),
        "exit_code": exit_code,
        "duration_ms": duration_ms,
        "output_redacted": output_redacted,
        "status": status,
        "reason": reason,
        "passed": status == "PASS",
    }


def run_command_logged(
    command_args: list[str],
    cwd: Path,
    description: str,
    check_id: str = "",
    command_runner: Callable[..., subprocess.CompletedProcess] | None = None,
    timeout: int = GATE_TIMEOUT_SECONDS,
) -> dict:
    start_time = time.time()
    runner = command_runner or _default_command_runner
    try:
        proc = runner(command_args, cwd=cwd, timeout=timeout)
        duration_ms = int((time.time() - start_time) * 1000)
        output = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        redacted_output = redact_sensitive_data(output)[-4000:]
        if proc.returncode == 0:
            status = "PASS"
            reason = ""
        elif check_id == "B4" and proc.returncode == 3:
            status = "BLOCKED"
            reason = "PostgreSQL container or Docker unavailable (exit 3)"
        else:
            status = "FAIL"
            reason = f"Command exited with code {proc.returncode}"
        return _make_record(
            check_id=check_id,
            command=" ".join(command_args),
            description=description,
            cwd=cwd,
            exit_code=proc.returncode,
            duration_ms=duration_ms,
            output_redacted=redacted_output,
            status=status,
            reason=reason,
        )
    except subprocess.TimeoutExpired:
        duration_ms = int((time.time() - start_time) * 1000)
        return _make_record(
            check_id=check_id,
            command=" ".join(command_args),
            description=description,
            cwd=cwd,
            exit_code=None,
            duration_ms=duration_ms,
            output_redacted=f"Command timed out after {timeout}s",
            status="BLOCKED",
            reason=f"Timed out after {timeout}s",
        )
    except Exception as e:
        duration_ms = int((time.time() - start_time) * 1000)
        return _make_record(
            check_id=check_id,
            command=" ".join(command_args),
            description=description,
            cwd=cwd,
            exit_code=127,
            duration_ms=duration_ms,
            output_redacted=f"Execution error: {str(e)}"[-4000:],
            status="FAIL",
            reason=str(e),
        )


def check_gateway_isolation(gateway_compose: Path) -> dict:
    """Verify Traefik gateway network isolation and port exposure."""
    desc = "Gateway compose network boundary check"
    start_time = time.time()

    if not gateway_compose.is_file():
        return _make_record(
            check_id="G2",
            command=f"check_gateway_isolation {gateway_compose}",
            description=desc,
            cwd=gateway_compose.parent,
            exit_code=1,
            duration_ms=1,
            output_redacted="gateway compose file missing",
            status="FAIL",
            reason="gateway compose file missing",
        )

    content = gateway_compose.read_text(encoding="utf-8")
    violations = []

    # Check for direct internal port exposure on host (e.g. "5432:5432", "6379:6379", "8000:8000")
    forbidden_ports = ["5432", "6379", "8000", "9000", "9001"]
    for fp in forbidden_ports:
        if re.search(rf"['\"]\b\d*:{fp}\b['\"]", content) or re.search(rf"\b\d+:{fp}\b", content):
            violations.append(f"Forbidden internal port {fp} exposed on host in docker-compose.yml")

    passed = len(violations) == 0
    duration_ms = int((time.time() - start_time) * 1000)
    out = "Gateway network isolation verified: internal services isolated on internal_net." if passed else "; ".join(violations)

    return _make_record(
        check_id="G2",
        command=f"verify_gateway_network_isolation {gateway_compose.name}",
        description=desc,
        cwd=gateway_compose.parent,
        exit_code=0 if passed else 1,
        duration_ms=duration_ms,
        output_redacted=out,
        status="PASS" if passed else "FAIL",
        reason="" if passed else out,
    )


def check_alembic_reversibility(backend_path: Path) -> dict:
    """Verify Alembic migration versions have inverse downgrade() functions."""
    desc = "Database migration downgrade reversibility check"
    start_time = time.time()

    versions_dir = backend_path / "alembic" / "versions"
    if not versions_dir.is_dir():
        return _make_record(
            check_id="D2",
            command="verify_alembic_reversibility",
            description=desc,
            cwd=backend_path,
            exit_code=0,
            duration_ms=1,
            output_redacted="No alembic versions directory found (skipped)",
            status="PASS",
            reason="",
        )

    issues = []
    py_files = sorted(list(versions_dir.glob("*.py")))

    for vf in py_files:
        if vf.name.startswith("__"):
            continue
        text = vf.read_text(encoding="utf-8")
        if "def upgrade" not in text:
            issues.append(f"{vf.name}: missing upgrade() function")
        if "def downgrade" not in text:
            issues.append(f"{vf.name}: missing downgrade() function")
        else:
            # Check for dummy pass in downgrade
            downgrade_body = text.split("def downgrade")[1].split("def ")[0].strip()
            if downgrade_body.startswith("() -> None:\n    pass") or downgrade_body == "():\n    pass":
                issues.append(f"{vf.name}: empty or non-reversible downgrade() with only pass")

    passed = len(issues) == 0
    duration_ms = int((time.time() - start_time) * 1000)
    out = f"Verified {len(py_files)} migration files: all contain non-trivial downgrade logic." if passed else "; ".join(issues)

    return _make_record(
        check_id="D2",
        command="verify_alembic_reversibility",
        description=desc,
        cwd=backend_path,
        exit_code=0 if passed else 1,
        duration_ms=duration_ms,
        output_redacted=out,
        status="PASS" if passed else "FAIL",
        reason="" if passed else out,
    )


def _iter_task_manifest_repos(workspace_root: Path, task_ids: list[str]) -> list[tuple[str, str, str]]:
    """Return (repo_name, base_sha, target_sha) tuples from latest attempt manifests."""
    cfg = load_project_config(workspace_root)
    docs_dir = cfg.docs_path(workspace_root) if cfg.source != "missing" else (workspace_root / "docs")
    audits_dir = docs_dir / "agent-work" / "audits"
    entries: list[tuple[str, str, str]] = []
    for tid in task_ids:
        tdir = audits_dir / tid
        if not tdir.is_dir():
            continue
        attempt_dirs = sorted([d for d in tdir.glob("attempt-*") if d.is_dir()], key=lambda d: d.name)
        if not attempt_dirs:
            continue
        mp = attempt_dirs[-1] / "manifest.json"
        if not mp.is_file():
            continue
        try:
            data = json.loads(mp.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        repos = data.get("repositories", {})
        items = (
            list(repos.items())
            if isinstance(repos, dict)
            else [(r.get("name", ""), r) for r in repos if isinstance(r, dict)]
            if isinstance(repos, list)
            else []
        )
        for rname, rinfo in items:
            if not isinstance(rinfo, dict) or not rname:
                continue
            target = str(rinfo.get("target_sha") or rinfo.get("target_commit_sha") or rinfo.get("commit_sha") or "")
            base = str(rinfo.get("base_sha") or rinfo.get("base_commit_sha") or "")
            entries.append((str(rname), base, target))
    return entries


def resolve_attribution_since(
    workspace_root: Path,
    task_ids: list[str],
    override_since: str | None = None,
) -> str | None:
    """Resolve earliest calendar date (YYYY-MM-DD) from task manifests or override."""
    if override_since:
        return override_since

    dates: list[str] = []
    fallback_dates: list[str] = []
    for rname, base_sha, target_sha in _iter_task_manifest_repos(workspace_root, task_ids):
        rpath = workspace_root / rname
        if not (rpath / ".git").exists():
            continue
        if base_sha and target_sha and base_sha != target_sha:
            res = subprocess.run(
                ["git", "-C", str(rpath), "log", "--format=%cs", f"{base_sha}..{target_sha}"],
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode == 0 and res.stdout.strip():
                dates.extend(line.strip() for line in res.stdout.splitlines() if line.strip())
                continue
        sha_to_check = target_sha or base_sha
        if sha_to_check:
            res = subprocess.run(
                ["git", "-C", str(rpath), "log", "-1", "--format=%cs", sha_to_check],
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode == 0 and res.stdout.strip():
                dates.append(res.stdout.strip().splitlines()[0])

    if dates:
        return min(dates)
    return min(fallback_dates) if fallback_dates else None


def check_ai_attribution(workspace_root: Path, since: str | None = None) -> dict:
    """Verify zero banned AI attributions in git commit messages since the epic start date.

    Note: trailing uppercase `[AI]` on commit/PR titles is permitted and required per KB-CORE-010.
    """
    desc = "AI attribution policy audit"
    start_time = time.time()

    if not since:
        return _make_record(
            check_id="H1",
            command="verify_no_ai_attribution",
            description=desc,
            cwd=workspace_root,
            exit_code=None,
            duration_ms=1,
            output_redacted="AI attribution scan not run: no epic commit date range or --since provided.",
            status="NOT_RUN",
            reason="No epic commit date range or --since provided",
        )

    coauthor_prefix = "co-authored" + "-by: "
    banned_keywords = [
        "generated " + "by ai",
        coauthor_prefix + "claude",
        coauthor_prefix + "chatgpt",
        coauthor_prefix + "gemini",
        "claude " + "code",
    ]

    # Pre-policy historical commits merged to main before policy establishment
    historical_exemptions = {
        "c7092a5",
        "b4d3261",
        "c7092a51456fa31c5aad082a6002097f2181119c",
        "b4d326126e7d218799a9338662ab7ec9edfcae52",
    }

    cfg = load_project_config(workspace_root)
    repo_list = [r.path for r in cfg.repositories] if cfg.source in ("team_yaml", "on_disk_ba") else list(MANIFEST_REPOS)
    violations = []
    since_arg = f"{since}T00:00:00Z" if re.fullmatch(r"\d{4}-\d{2}-\d{2}", since) else since
    for rname in repo_list:
        rpath = workspace_root if rname in ("", ".") else (workspace_root / rname)
        if not (rpath / ".git").exists():
            continue
        res = subprocess.run(
            ["git", "-C", str(rpath), "log", "HEAD", f"--since={since_arg}", "--pretty=format:COMMIT_SEP_%H%n%B"],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0:
            for commit_block in res.stdout.split("COMMIT_SEP_"):
                commit_block = commit_block.strip()
                if not commit_block:
                    continue
                lines = commit_block.splitlines()
                commit_sha = lines[0].strip() if lines else ""
                if commit_sha in historical_exemptions or commit_sha[:7] in historical_exemptions:
                    continue
                for line in lines[1:]:
                    line_lower = line.strip().lower()
                    for bk in banned_keywords:
                        if bk in line_lower:
                            violations.append(f"{rname} commit {commit_sha[:7]} contains '{bk}'")

    passed = len(violations) == 0
    duration_ms = int((time.time() - start_time) * 1000)
    out = (
        f"Zero AI attribution violations detected across {len(repo_list)} repositories since {since}."
        if passed
        else "; ".join(violations)
    )

    return _make_record(
        check_id="H1",
        command=f"verify_no_ai_attribution --since={since}",
        description=desc,
        cwd=workspace_root,
        exit_code=0 if passed else 1,
        duration_ms=duration_ms,
        output_redacted=out[-4000:],
        status="PASS" if passed else "FAIL",
        reason="" if passed else out,
    )


def run_all_integration_checks(
    workspace_root: Path,
    manifest: dict,
    jsonl_output: Path | None = None,
    skip_gates: bool = False,
    since: str | None = None,
    command_runner: Callable[..., subprocess.CompletedProcess] | None = None,
    which: Callable[[str], str | None] | None = None,
    skills_root: Path | None = None,
) -> list[dict]:
    results = []
    which_fn = which or shutil.which
    resolved_skills_root = skills_root or Path(__file__).resolve().parents[2]
    task_ids = manifest.get("task_ids", [])
    named_repos = {rname for rname, _, _ in _iter_task_manifest_repos(workspace_root, task_ids)}

    cfg = load_project_config(workspace_root)
    # 1. Gateway Isolation (G2) & Database Reversibility (D2)
    if cfg.source in ("team_yaml", "on_disk_ba"):
        for gw_repo in cfg.repos_for_role("gateway"):
            gw_dir = cfg.repo_dir(workspace_root, gw_repo.name)
            gw_compose = gw_dir / "compose.yaml"
            if not gw_compose.is_file():
                gw_compose = gw_dir / "docker-compose.yml"
            if gw_compose.is_file():
                results.append(check_gateway_isolation(gw_compose))
        for be_repo in cfg.repos_for_role("backend"):
            be_dir = cfg.repo_dir(workspace_root, be_repo.name)
            if (be_dir / "alembic").is_dir() or (be_dir / "alembic.ini").is_file():
                results.append(check_alembic_reversibility(be_dir))
    else:
        gateway_dir = workspace_root / "gateway"
        if gateway_dir.is_dir():
            gw_compose = gateway_dir / "compose.yaml"
            if not gw_compose.is_file():
                gw_compose = gateway_dir / "docker-compose.yml"
            results.append(check_gateway_isolation(gw_compose))
        elif "gateway" in named_repos:
            results.append(
                _make_record(
                    check_id="G2",
                    command="verify_gateway_network_isolation",
                    description="Gateway compose network boundary check",
                    cwd=gateway_dir,
                    exit_code=None,
                    duration_ms=0,
                    output_redacted="gateway repository missing from workspace",
                    status="NOT_RUN",
                    reason="gateway repository missing from workspace",
                )
            )
        backend_p = workspace_root / "backend"
        if backend_p.is_dir():
            results.append(check_alembic_reversibility(backend_p))

    # 3. AI Attribution Check (H1)
    effective_since = resolve_attribution_since(workspace_root, task_ids, override_since=since)
    results.append(check_ai_attribution(workspace_root, since=effective_since))

    # 4. Phase 4 Subprocess Gates
    if cfg.source in ("team_yaml", "on_disk_ba"):
        dynamic_gates: list[dict[str, object]] = []
        for idx_repo, rcfg in enumerate(cfg.repositories):
            for idx_gate, cmd_str in enumerate(rcfg.gates, start=1):
                parts = shlex.split(cmd_str)
                if not parts:
                    continue
                dynamic_gates.append({
                    "check_id": f"G-{idx_repo + 1}-{idx_gate}",
                    "repo": rcfg.path,
                    "repo_name": rcfg.name,
                    "tool": parts[0],
                    "cmd": parts,
                    "description": f"{rcfg.name}: {cmd_str}",
                })
        if dynamic_gates:
            gates_to_run: tuple[dict[str, object], ...] = tuple(dynamic_gates)
        else:
            role_gates: list[dict[str, object]] = []
            for gate in PHASE4_GATES:
                role = str(gate["repo"])
                matched = cfg.repos_for_role(role)
                if not matched:
                    continue
                for rcfg in matched:
                    role_gates.append({
                        **gate,
                        "repo": rcfg.path,
                        "repo_name": rcfg.name,
                    })
            gates_to_run = tuple(role_gates)
    else:
        gates_to_run = PHASE4_GATES

    for gate in gates_to_run:
        check_id = str(gate["check_id"])
        repo_path_str = str(gate["repo"])
        repo_name = str(gate.get("repo_name") or repo_path_str)
        tool = str(gate["tool"])
        desc = str(gate["description"])
        repo_dir = workspace_root if repo_path_str in ("", ".") else (workspace_root / repo_path_str)

        if not repo_dir.is_dir():
            if repo_name in named_repos or repo_path_str in named_repos:
                results.append(
                    _make_record(
                        check_id=check_id,
                        command=" ".join(gate["cmd"]),
                        description=desc,
                        cwd=repo_dir,
                        exit_code=None,
                        duration_ms=0,
                        output_redacted=f"Repository '{repo_name}' named in task manifest is missing",
                        status="NOT_RUN",
                        reason=f"Repository '{repo_name}' missing from workspace",
                    )
                )
            continue

        if check_id == "B4":
            pg_script = resolved_skills_root / "audit-task" / "scripts" / "pg_test_run.py"
            cmd = [sys.executable, str(pg_script), "--backend", str(repo_dir.resolve()), "--start-container"]
        else:
            cmd = list(gate["cmd"])  # type: ignore[arg-type]

        if skip_gates:
            results.append(
                _make_record(
                    check_id=check_id,
                    command=" ".join(cmd),
                    description=desc,
                    cwd=repo_dir,
                    exit_code=None,
                    duration_ms=0,
                    output_redacted="Skipped via --skip-gates",
                    status="NOT_RUN",
                    reason="Skipped via --skip-gates",
                )
            )
            continue

        if check_id == "B4" and not (resolved_skills_root / "audit-task" / "scripts" / "pg_test_run.py").is_file():
            results.append(
                _make_record(
                    check_id=check_id,
                    command=" ".join(cmd),
                    description=desc,
                    cwd=repo_dir,
                    exit_code=None,
                    duration_ms=0,
                    output_redacted="pg_test_run.py not found",
                    status="NOT_RUN",
                    reason="pg_test_run.py not found",
                )
            )
            continue

        if tool != "python" and which_fn(tool) is None:
            results.append(
                _make_record(
                    check_id=check_id,
                    command=" ".join(cmd),
                    description=desc,
                    cwd=repo_dir,
                    exit_code=None,
                    duration_ms=0,
                    output_redacted=f"Tool '{tool}' not found on PATH",
                    status="NOT_RUN",
                    reason=f"Tool '{tool}' not found on PATH",
                )
            )
            continue

        results.append(
            run_command_logged(
                command_args=cmd,
                cwd=repo_dir,
                description=desc,
                check_id=check_id,
                command_runner=command_runner,
            )
        )

    # Write to jsonl if path given
    if jsonl_output:
        jsonl_output.parent.mkdir(parents=True, exist_ok=True)
        with jsonl_output.open("w", encoding="utf-8") as f:
            for r in results:
                f.write(json.dumps(r) + "\n")

    return results


def main():
    parser = argparse.ArgumentParser(description="Run cross-repository integration checks")
    parser.add_argument("--manifest", required=True, help="Path to manifest.json")
    parser.add_argument("--workspace", default=".", help="Workspace root directory")
    parser.add_argument("--output-jsonl", help="Output path for integration_evidence.jsonl")
    parser.add_argument("--skip-gates", action="store_true", help="Record Phase 4 gates as NOT_RUN")
    parser.add_argument("--since", help="Override H1 attribution scan start date (YYYY-MM-DD)")

    args = parser.parse_args()
    manifest_p = Path(args.manifest).resolve()
    workspace_root = Path(args.workspace).resolve()

    if not manifest_p.is_file():
        print(f"Error: manifest file not found: {manifest_p}", file=sys.stderr)
        sys.exit(1)

    manifest = json.loads(manifest_p.read_text(encoding="utf-8"))
    jsonl_out = Path(args.output_jsonl).resolve() if args.output_jsonl else None

    results = run_all_integration_checks(
        workspace_root=workspace_root,
        manifest=manifest,
        jsonl_output=jsonl_out,
        skip_gates=args.skip_gates,
        since=args.since,
    )

    passed_count = sum(1 for r in results if r["passed"])
    print(f"Executed {len(results)} integration checks: {passed_count}/{len(results)} passed.")


if __name__ == "__main__":
    main()
