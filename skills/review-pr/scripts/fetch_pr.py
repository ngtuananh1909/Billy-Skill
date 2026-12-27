#!/usr/bin/env python3
"""Read-only GitHub PR fetcher and risk-tiered BMAD classifier for review-pr.

Fetches PR metadata, diff, CI status rollup, and comments via the `gh` CLI
using argument lists (never `shell=True`), classifies content type and risk
tier, optionally correlates with a matching local workspace repository
read-only, and writes an immutable snapshot + `receipt.json` per PR (plus
`cross-pr-index.json` when fetching multiple PRs).

Python 3.10+, standard library only.
Exit codes: 0 success, 1 fetch/runtime error, 2 invalid arguments or URL.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urlparse

GH_TIMEOUT_SECONDS = 60
GIT_TIMEOUT_SECONDS = 10

_PR_PATH_RE = re.compile(r"^/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/pull/(\d+)(?:/files)?/?$")
_SAFE_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_SSH_REMOTE_RE = re.compile(r"^(?:ssh://)?git@github\.com[:/]([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$", re.IGNORECASE)
_HTTPS_REMOTE_RE = re.compile(r"^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$", re.IGNORECASE)

_DOC_TEXT_EXTS = (".md", ".txt", ".rst")
_DOC_DATA_EXTS = (".yaml", ".yml", ".json")
_DOC_DIR_RE = re.compile(r"(?:^|/)(?:docs|specs|agent-work)/", re.IGNORECASE)

_CRITICAL_PATH_RE = re.compile(
    r"(auth|rbac|security|secret|token|alembic|migration|compose|\.github/workflows|safe_push|safe_pr|ledger_merge_guard|contract)",
    re.IGNORECASE,
)
_HEAVY_PATH_RE = re.compile(
    r"(?:^|/)(?:models?|schemas?|routers?|endpoints?|database|db)(?:/|\.py$|\.ts$|\.tsx$)|api/v\d+/",
    re.IGNORECASE,
)

GH_VIEW_FIELDS = (
    "number,title,body,author,state,isDraft,baseRefName,headRefName,headRefOid,"
    "url,files,additions,deletions,changedFiles,reviews,comments,statusCheckRollup"
)

BMAD_DOCS = [
    "bmad-review:lens-structure",
    "bmad-review:lens-prose",
    "bmad-review:lens-edge-case-hunter",
]
BMAD_CODE_STANDARD = [
    "bmad-review:lens-edge-case-hunter",
    "bmad-review:lens-verification-gap",
]
BMAD_CODE_HIGH_RISK = [
    "bmad-code-review",
    "bmad-review:lens-adversarial",
    "bmad-review:lens-edge-case-hunter",
    "bmad-review:lens-verification-gap",
    "bmad-testarch-nfr",
]


class FetchPRError(Exception):
    """Domain error with an explicit CLI exit code."""

    def __init__(self, message: str, exit_code: int = 1) -> None:
        super().__init__(message)
        self.exit_code = exit_code


def parse_pr_url(raw_url: str) -> tuple[str, str, int, str]:
    """Validate and parse a canonical GitHub pull request HTTPS URL."""
    if not isinstance(raw_url, str):
        raise FetchPRError("PR URL must be a string", exit_code=2)
    cleaned = raw_url.strip()
    if not cleaned:
        raise FetchPRError("PR URL cannot be empty", exit_code=2)
    if any(ch.isspace() or ord(ch) < 32 for ch in cleaned):
        raise FetchPRError(f"PR URL contains invalid whitespace or control chars: {cleaned!r}", exit_code=2)
    if "?" in cleaned or "#" in cleaned or ";" in cleaned:
        raise FetchPRError(f"PR URL must not contain query, fragment, or params: {cleaned!r}", exit_code=2)

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() != "https":
        raise FetchPRError(f"PR URL must use https scheme: {cleaned!r}", exit_code=2)
    if parsed.netloc.lower() != "github.com":
        raise FetchPRError(f"PR URL host must be github.com (no userinfo or port): {cleaned!r}", exit_code=2)
    if parsed.username is not None or parsed.password is not None or parsed.port is not None:
        raise FetchPRError(f"PR URL must not include userinfo or port: {cleaned!r}", exit_code=2)
    if parsed.params or parsed.query or parsed.fragment:
        raise FetchPRError(f"PR URL must not contain query, fragment, or params: {cleaned!r}", exit_code=2)

    match = _PR_PATH_RE.fullmatch(parsed.path)
    if not match:
        raise FetchPRError(f"PR URL path must match /<owner>/<repo>/pull/<number>: {cleaned!r}", exit_code=2)

    owner, repo, num_str = match.group(1), match.group(2), match.group(3)
    if owner in (".", "..") or repo in (".", ".."):
        raise FetchPRError(f"PR URL contains invalid owner/repo segment: {cleaned!r}", exit_code=2)
    if not _SAFE_SLUG_RE.fullmatch(owner) or not _SAFE_SLUG_RE.fullmatch(repo):
        raise FetchPRError(f"PR URL contains unsafe characters: {cleaned!r}", exit_code=2)

    pr_number = int(num_str)
    if pr_number <= 0:
        raise FetchPRError(f"PR number must be positive: {pr_number}", exit_code=2)

    canonical_url = f"https://github.com/{owner}/{repo}/pull/{pr_number}"
    return owner, repo, pr_number, canonical_url


def _is_doc_file(path: str) -> bool:
    low = path.replace("\\", "/").lower()
    if low.endswith(_DOC_TEXT_EXTS):
        return True
    if low.endswith(_DOC_DATA_EXTS) and _DOC_DIR_RE.search(low):
        return True
    return False


def _top_level_code_areas(paths: list[str]) -> set[str]:
    areas: set[str] = set()
    for raw in paths:
        if _is_doc_file(raw):
            continue
        parts = [p for p in raw.replace("\\", "/").split("/") if p]
        if len(parts) >= 2:
            areas.add("/".join(parts[:2]).lower())
        elif parts:
            areas.add(parts[0].lower())
    return areas


def recommended_bmad_for(content_type: str, risk_tier: str) -> list[str]:
    """Return the deduplicated BMAD lens list for a (content_type, risk_tier) pair."""
    code_lenses = BMAD_CODE_HIGH_RISK if risk_tier in ("HEAVY", "CRITICAL") else BMAD_CODE_STANDARD
    if content_type == "docs":
        return list(BMAD_DOCS)
    if content_type == "code":
        return list(code_lenses)
    # mixed: union of docs + matching code tier preserving order
    return list(dict.fromkeys([*BMAD_DOCS, *code_lenses]))


def classify_pr(
    files: list[dict],
    *,
    additions: int = 0,
    deletions: int = 0,
    changed_files: int = 0,
) -> dict:
    """Classify PR content_type, risk_tier, and recommended_bmad list."""
    paths = [str(item.get("path") or "").strip() for item in files if isinstance(item, dict) and item.get("path")]
    if not paths:
        content_type = "code"
    else:
        doc_flags = [_is_doc_file(p) for p in paths]
        if all(doc_flags):
            content_type = "docs"
        elif not any(doc_flags):
            content_type = "code"
        else:
            content_type = "mixed"

    file_additions = sum(int(item.get("additions") or 0) for item in files if isinstance(item, dict))
    file_deletions = sum(int(item.get("deletions") or 0) for item in files if isinstance(item, dict))
    total_lines = max(max(0, int(additions)) + max(0, int(deletions)), file_additions + file_deletions)
    file_count = max(len(paths), max(0, int(changed_files)))

    code_paths = [p for p in paths if not _is_doc_file(p)]
    has_critical = any(_CRITICAL_PATH_RE.search(p.replace("\\", "/")) for p in paths)
    has_heavy_path = any(_HEAVY_PATH_RE.search(p.replace("\\", "/")) for p in code_paths)
    has_cross_module = len(_top_level_code_areas(paths)) >= 3 and file_count >= 3

    if has_critical:
        risk_tier = "CRITICAL"
    elif total_lines >= 400 or file_count >= 15 or has_heavy_path or has_cross_module:
        risk_tier = "HEAVY"
    elif total_lines >= 80 or file_count >= 4:
        risk_tier = "MEDIUM"
    else:
        risk_tier = "LIGHT"

    return {
        "content_type": content_type,
        "risk_tier": risk_tier,
        "recommended_bmad": recommended_bmad_for(content_type, risk_tier),
        "total_changed_lines": total_lines,
        "changed_files": file_count,
    }


def _parse_github_remote(url: str) -> tuple[str, str] | None:
    cleaned = (url or "").strip()
    for regex in (_SSH_REMOTE_RE, _HTTPS_REMOTE_RE):
        match = regex.fullmatch(cleaned)
        if match:
            return match.group(1).lower(), match.group(2).lower()
    return None


def _run_cmd(cmd: list[str], *, timeout: int, error_prefix: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except FileNotFoundError as error:
        raise FetchPRError(f"{error_prefix}: executable not found ({cmd[0]})", exit_code=1) from error
    except subprocess.TimeoutExpired as error:
        raise FetchPRError(f"{error_prefix}: timed out after {timeout}s", exit_code=1) from error
    except OSError as error:
        raise FetchPRError(f"{error_prefix}: OS error ({type(error).__name__})", exit_code=1) from error


def match_local_repo(workspace: Path | None, owner: str, repo: str, pr_head_sha: str) -> dict | None:
    """Read-only scan of immediate child git repos in workspace matching owner/repo."""
    if workspace is None or not workspace.is_dir():
        return None

    target = (owner.lower(), repo.lower())
    for child in sorted(workspace.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        if not (child / ".git").exists():
            continue
        try:
            remote_proc = _run_cmd(
                ["git", "-C", str(child), "remote", "get-url", "origin"],
                timeout=GIT_TIMEOUT_SECONDS,
                error_prefix="git remote",
            )
        except FetchPRError:
            continue
        if remote_proc.returncode != 0:
            continue
        parsed_remote = _parse_github_remote(remote_proc.stdout)
        if parsed_remote != target:
            continue

        branch_proc = subprocess.run(
            ["git", "-C", str(child), "branch", "--show-current"],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )
        head_proc = subprocess.run(
            ["git", "-C", str(child), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )
        local_branch = branch_proc.stdout.strip() if branch_proc.returncode == 0 else None
        local_head = head_proc.stdout.strip() if head_proc.returncode == 0 else None
        return {
            "local_repo_path": str(child),
            "local_branch": local_branch or None,
            "local_head_sha": local_head or None,
            "matches_pr_head": bool(pr_head_sha and local_head and local_head.lower() == pr_head_sha.lower()),
        }

    return {
        "local_repo_path": None,
        "local_branch": None,
        "local_head_sha": None,
        "matches_pr_head": False,
    }


def _summarize_ci(status_rollup: object) -> dict:
    checks = status_rollup if isinstance(status_rollup, list) else []
    counts = {"SUCCESS": 0, "FAILURE": 0, "PENDING": 0, "OTHER": 0}
    normalized: list[dict] = []
    for item in checks:
        if not isinstance(item, dict):
            continue
        conclusion = str(item.get("conclusion") or "").upper()
        state = str(item.get("state") or item.get("status") or "").upper()
        outcome = conclusion or state or "UNKNOWN"
        if outcome in ("SUCCESS", "NEUTRAL", "SKIPPED"):
            counts["SUCCESS"] += 1
        elif outcome in ("FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE"):
            counts["FAILURE"] += 1
        elif outcome in ("PENDING", "IN_PROGRESS", "QUEUED", "WAITING", "EXPECTED"):
            counts["PENDING"] += 1
        else:
            counts["OTHER"] += 1
        normalized.append(
            {
                "name": item.get("name") or item.get("context") or "",
                "status": state or None,
                "conclusion": conclusion or None,
                "details_url": item.get("detailsUrl") or item.get("targetUrl") or None,
            }
        )
    overall = (
        "FAILURE"
        if counts["FAILURE"] > 0
        else ("PENDING" if counts["PENDING"] > 0 else ("SUCCESS" if counts["SUCCESS"] > 0 else "NONE"))
    )
    return {"overall": overall, "counts": counts, "checks": normalized}


def _write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def fetch_single_pr(raw_url: str, output_dir: Path, workspace: Path | None = None) -> dict:
    """Fetch one PR via gh CLI and persist immutable snapshot artifacts."""
    owner, repo, pr_number, canonical_url = parse_pr_url(raw_url)
    repo_slug = f"{owner}/{repo}"

    view_proc = _run_cmd(
        ["gh", "pr", "view", str(pr_number), "--repo", repo_slug, "--json", GH_VIEW_FIELDS],
        timeout=GH_TIMEOUT_SECONDS,
        error_prefix="gh pr view",
    )
    if view_proc.returncode != 0:
        raise FetchPRError(
            f"gh pr view failed for {canonical_url} (exit {view_proc.returncode})",
            exit_code=1,
        )
    try:
        metadata = json.loads(view_proc.stdout)
    except json.JSONDecodeError as error:
        raise FetchPRError(f"gh pr view returned invalid JSON for {canonical_url}", exit_code=1) from error
    if not isinstance(metadata, dict):
        raise FetchPRError(f"gh pr view returned unexpected payload for {canonical_url}", exit_code=1)

    diff_proc = _run_cmd(
        ["gh", "pr", "diff", str(pr_number), "--repo", repo_slug],
        timeout=GH_TIMEOUT_SECONDS,
        error_prefix="gh pr diff",
    )
    if diff_proc.returncode != 0:
        raise FetchPRError(
            f"gh pr diff failed for {canonical_url} (exit {diff_proc.returncode})",
            exit_code=1,
        )
    diff_text = diff_proc.stdout
    diff_sha256 = hashlib.sha256(diff_text.encode("utf-8")).hexdigest()

    files = metadata.get("files") if isinstance(metadata.get("files"), list) else []
    classification = classify_pr(
        files,
        additions=int(metadata.get("additions") or 0),
        deletions=int(metadata.get("deletions") or 0),
        changed_files=int(metadata.get("changedFiles") or len(files)),
    )
    ci_summary = _summarize_ci(metadata.get("statusCheckRollup"))
    comments_payload = {
        "reviews": metadata.get("reviews") if isinstance(metadata.get("reviews"), list) else [],
        "comments": metadata.get("comments") if isinstance(metadata.get("comments"), list) else [],
    }

    head_sha = str(metadata.get("headRefOid") or "")
    local_repo = match_local_repo(workspace, owner, repo, head_sha)
    fetched_at_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    pr_dir = output_dir / f"{owner}-{repo}-pr-{pr_number}"
    pr_dir.mkdir(parents=True, exist_ok=True)
    _write_json(pr_dir / "metadata.json", metadata)
    (pr_dir / "diff.patch").write_text(diff_text, encoding="utf-8")
    _write_json(pr_dir / "ci.json", ci_summary)
    _write_json(pr_dir / "comments.json", comments_payload)

    receipt = {
        "owner": owner,
        "repo": repo,
        "pr_number": pr_number,
        "url": str(metadata.get("url") or canonical_url),
        "title": str(metadata.get("title") or ""),
        "state": str(metadata.get("state") or ""),
        "base_ref": str(metadata.get("baseRefName") or ""),
        "head_ref": str(metadata.get("headRefName") or ""),
        "head_sha": head_sha,
        "fetched_at_utc": fetched_at_utc,
        "diff_sha256": diff_sha256,
        "content_type": classification["content_type"],
        "risk_tier": classification["risk_tier"],
        "recommended_bmad": classification["recommended_bmad"],
        "changed_files": classification["changed_files"],
        "total_changed_lines": classification["total_changed_lines"],
        "ci_overall": ci_summary["overall"],
        "local_repo": local_repo,
        "output_dir": str(pr_dir),
    }
    _write_json(pr_dir / "receipt.json", receipt)
    return receipt


def build_cross_pr_index(receipts: list[dict]) -> dict:
    """Build cross-PR summary index for multi-PR reviews."""
    repos = sorted({f"{r['owner']}/{r['repo']}" for r in receipts})
    return {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "pr_count": len(receipts),
        "repositories": repos,
        "prs": [
            {
                "owner": r["owner"],
                "repo": r["repo"],
                "pr_number": r["pr_number"],
                "url": r["url"],
                "base_ref": r["base_ref"],
                "head_ref": r["head_ref"],
                "head_sha": r["head_sha"],
                "content_type": r["content_type"],
                "risk_tier": r["risk_tier"],
                "recommended_bmad": r["recommended_bmad"],
                "ci_overall": r["ci_overall"],
                "local_repo": r["local_repo"],
                "receipt_path": str(Path(r["output_dir"]) / "receipt.json"),
            }
            for r in receipts
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--output-dir", required=True, type=Path, help="Directory to write PR review snapshots")
    parser.add_argument("--workspace", default=None, type=Path, help="Optional workspace root for read-only repo matching")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")
    parser.add_argument("urls", nargs="+", help="One or more GitHub PR HTTPS URLs")
    args = parser.parse_args(argv)

    output_dir = args.output_dir.resolve()
    workspace = args.workspace.resolve() if args.workspace else None

    # Validate all URLs before making any network calls.
    try:
        for url in args.urls:
            parse_pr_url(url)
    except FetchPRError as error:
        print(f"fetch_pr: error: {error}", file=sys.stderr)
        return error.exit_code

    receipts: list[dict] = []
    try:
        for url in args.urls:
            receipts.append(fetch_single_pr(url, output_dir, workspace))
    except FetchPRError as error:
        print(f"fetch_pr: error: {error}", file=sys.stderr)
        return error.exit_code

    cross_index_path: Path | None = None
    if len(receipts) >= 2:
        cross_index_path = output_dir / "cross-pr-index.json"
        _write_json(cross_index_path, build_cross_pr_index(receipts))

    payload = {
        "ok": True,
        "pr_count": len(receipts),
        "receipts": receipts,
        "cross_pr_index": str(cross_index_path) if cross_index_path else None,
    }
    if args.as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        for r in receipts:
            print(
                f"FETCHED {r['owner']}/{r['repo']}#{r['pr_number']} "
                f"sha={r['head_sha'][:12]} type={r['content_type']} risk={r['risk_tier']} "
                f"ci={r['ci_overall']} -> {r['output_dir']}"
            )
        if cross_index_path:
            print(f"CROSS_PR_INDEX -> {cross_index_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
