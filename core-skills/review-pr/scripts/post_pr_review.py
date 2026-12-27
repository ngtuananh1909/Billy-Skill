#!/usr/bin/env python3
"""Guarded GitHub PR review poster for review-pr Phase 2.

Enforces:
- Explicit receipt validation (`owner`, `repo`, `pr_number`, `head_sha`).
- Live fail-closed check via `gh pr view`: rejects `PR_NOT_OPEN` and `SHA_DRIFT`.
- Strict event allowlist: ONLY `comment` or `request-changes`.
  NEVER supports `approve`, `merge`, or `dismiss`.
- `--check` validates state + SHA without posting.
- Posting requires `--approved`, `--event`, and a readable non-empty `--body-file`.
- Writes `posted-review-<YYYYMMDDTHHMMSSZ>.json` alongside the receipt.

Python 3.10+, standard library only.
Exit codes: 0 success, 1 gate/gh failure, 2 usage or invalid input.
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

GH_TIMEOUT_SECONDS = 60
ALLOWED_EVENTS = ("comment", "request-changes")
_SAFE_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_HEX_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,64}$")


class PostReviewError(Exception):
    """Domain error with an explicit CLI exit code and reason code."""

    def __init__(self, message: str, *, exit_code: int = 1, reason: str = "ERROR") -> None:
        super().__init__(message)
        self.exit_code = exit_code
        self.reason = reason


def load_receipt(receipt_path: Path) -> dict:
    """Load and strictly validate a fetch_pr.py receipt.json file."""
    if not receipt_path.is_file():
        raise PostReviewError(f"Receipt file not found: {receipt_path}", exit_code=2, reason="MISSING_RECEIPT")
    try:
        data = json.loads(receipt_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise PostReviewError(f"Receipt file is unreadable or invalid JSON: {receipt_path}", exit_code=2, reason="INVALID_RECEIPT") from error
    if not isinstance(data, dict):
        raise PostReviewError("Receipt payload must be a JSON object", exit_code=2, reason="INVALID_RECEIPT")

    owner = str(data.get("owner") or "").strip()
    repo = str(data.get("repo") or "").strip()
    head_sha = str(data.get("head_sha") or "").strip()
    raw_num = data.get("pr_number")

    if not _SAFE_SLUG_RE.fullmatch(owner) or owner in (".", ".."):
        raise PostReviewError(f"Invalid receipt owner: {owner!r}", exit_code=2, reason="INVALID_RECEIPT")
    if not _SAFE_SLUG_RE.fullmatch(repo) or repo in (".", ".."):
        raise PostReviewError(f"Invalid receipt repo: {repo!r}", exit_code=2, reason="INVALID_RECEIPT")
    if not isinstance(raw_num, int) or isinstance(raw_num, bool) or raw_num <= 0:
        raise PostReviewError(f"Invalid receipt pr_number: {raw_num!r}", exit_code=2, reason="INVALID_RECEIPT")
    if not _HEX_SHA_RE.fullmatch(head_sha):
        raise PostReviewError(f"Invalid receipt head_sha: {head_sha!r}", exit_code=2, reason="INVALID_RECEIPT")

    return {
        "owner": owner,
        "repo": repo,
        "pr_number": raw_num,
        "head_sha": head_sha,
        "url": str(data.get("url") or f"https://github.com/{owner}/{repo}/pull/{raw_num}"),
    }


def _run_gh(args: list[str]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["gh", *args], capture_output=True, text=True, timeout=GH_TIMEOUT_SECONDS, check=False)
    except FileNotFoundError as error:
        raise PostReviewError("gh CLI not found on PATH", exit_code=1, reason="GH_NOT_FOUND") from error
    except subprocess.TimeoutExpired as error:
        raise PostReviewError(f"gh command timed out after {GH_TIMEOUT_SECONDS}s", exit_code=1, reason="GH_TIMEOUT") from error
    except OSError as error:
        raise PostReviewError(f"gh execution failed ({type(error).__name__})", exit_code=1, reason="GH_ERROR") from error


def verify_live_pr(receipt: dict) -> dict:
    """Confirm the PR is OPEN and its live headRefOid matches receipt['head_sha']."""
    repo_slug = f"{receipt['owner']}/{receipt['repo']}"
    proc = _run_gh(
        ["pr", "view", str(receipt["pr_number"]), "--repo", repo_slug, "--json", "headRefOid,state,url"]
    )
    if proc.returncode != 0:
        raise PostReviewError(
            f"gh pr view failed for {repo_slug}#{receipt['pr_number']} (exit {proc.returncode})",
            exit_code=1,
            reason="GH_VIEW_FAILED",
        )
    try:
        live = json.loads(proc.stdout)
    except json.JSONDecodeError as error:
        raise PostReviewError("gh pr view returned invalid JSON", exit_code=1, reason="GH_INVALID_JSON") from error
    if not isinstance(live, dict):
        raise PostReviewError("gh pr view returned unexpected payload", exit_code=1, reason="GH_INVALID_JSON")

    state = str(live.get("state") or "").upper()
    live_sha = str(live.get("headRefOid") or "")
    live_url = str(live.get("url") or receipt["url"])

    if state != "OPEN":
        raise PostReviewError(
            f"PR {repo_slug}#{receipt['pr_number']} is not OPEN (state={state or 'UNKNOWN'}). Refusing to proceed.",
            exit_code=1,
            reason="PR_NOT_OPEN",
        )
    if live_sha.lower() != receipt["head_sha"].lower():
        raise PostReviewError(
            f"SHA drift detected for {repo_slug}#{receipt['pr_number']}: "
            f"receipt={receipt['head_sha'][:12]}, live={live_sha[:12] or 'UNKNOWN'}. Re-fetch and re-review.",
            exit_code=1,
            reason="SHA_DRIFT",
        )

    return {"state": state, "head_sha": live_sha, "url": live_url}


def read_body_file(body_file: Path | None) -> tuple[str, str]:
    """Validate and return (body_text, body_sha256)."""
    if body_file is None:
        raise PostReviewError("--body-file is required when posting a review", exit_code=2, reason="MISSING_BODY_FILE")
    if not body_file.is_file():
        raise PostReviewError(f"Review body file not found: {body_file}", exit_code=2, reason="MISSING_BODY_FILE")
    try:
        raw_bytes = body_file.read_bytes()
        text = raw_bytes.decode("utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise PostReviewError(f"Review body file is unreadable UTF-8: {body_file}", exit_code=2, reason="INVALID_BODY_FILE") from error
    if not text.strip():
        raise PostReviewError(f"Review body file is empty: {body_file}", exit_code=2, reason="EMPTY_BODY_FILE")
    return text, hashlib.sha256(raw_bytes).hexdigest()


def post_review(
    receipt_path: Path,
    *,
    approved: bool,
    check_only: bool,
    event: str | None = None,
    body_file: Path | None = None,
) -> dict:
    """Validate live PR state and optionally post a comment or request-changes review."""
    receipt = load_receipt(receipt_path)
    if check_only:
        live = verify_live_pr(receipt)
        return {
            "ok": True,
            "mode": "check",
            "owner": receipt["owner"],
            "repo": receipt["repo"],
            "pr_number": receipt["pr_number"],
            "url": live["url"],
            "state": live["state"],
            "head_sha": live["head_sha"],
            "message": f"READY: {receipt['owner']}/{receipt['repo']}#{receipt['pr_number']} is OPEN at {live['head_sha'][:12]}.",
        }

    if not approved:
        raise PostReviewError(
            "Refusing to post without explicit --approved flag.",
            exit_code=2,
            reason="APPROVAL_REQUIRED",
        )
    if event not in ALLOWED_EVENTS:
        raise PostReviewError(
            f"--event must be one of {', '.join(ALLOWED_EVENTS)} (got {event!r}). Approve/merge/dismiss are forbidden.",
            exit_code=2,
            reason="FORBIDDEN_EVENT",
        )
    _body_text, body_sha256 = read_body_file(body_file)
    assert body_file is not None

    live = verify_live_pr(receipt)
    repo_slug = f"{receipt['owner']}/{receipt['repo']}"
    event_flag = "--comment" if event == "comment" else "--request-changes"
    proc = _run_gh(
        [
            "pr",
            "review",
            str(receipt["pr_number"]),
            "--repo",
            repo_slug,
            event_flag,
            "--body-file",
            str(body_file.resolve()),
        ]
    )
    if proc.returncode != 0:
        raise PostReviewError(
            f"gh pr review failed for {repo_slug}#{receipt['pr_number']} (exit {proc.returncode})",
            exit_code=1,
            reason="GH_REVIEW_FAILED",
        )

    posted_at = datetime.now(timezone.utc)
    timestamp = posted_at.strftime("%Y%m%dT%H%M%SZ")
    record = {
        "ok": True,
        "mode": "posted",
        "owner": receipt["owner"],
        "repo": receipt["repo"],
        "pr_number": receipt["pr_number"],
        "url": live["url"],
        "head_sha": live["head_sha"],
        "event": event,
        "body_file": str(body_file.resolve()),
        "body_sha256": body_sha256,
        "posted_at_utc": posted_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": "POSTED",
    }
    record_path = receipt_path.resolve().parent / f"posted-review-{timestamp}.json"
    record_path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    record["record_path"] = str(record_path)
    record["message"] = (
        f"POSTED {event} review on {repo_slug}#{receipt['pr_number']} "
        f"(sha={live['head_sha'][:12]}) -> {record_path}"
    )
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--receipt", required=True, type=Path, help="Path to receipt.json created by fetch_pr.py")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true", help="Verify PR is OPEN and head SHA matches without posting")
    action.add_argument("--approved", action="store_true", help="Post review after explicit human approval")
    parser.add_argument(
        "--event",
        choices=ALLOWED_EVENTS,
        default=None,
        help="Review event (strictly comment or request-changes)",
    )
    parser.add_argument("--body-file", type=Path, default=None, help="Path to UTF-8 review body file")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")
    args = parser.parse_args(argv)

    try:
        result = post_review(
            args.receipt,
            approved=args.approved,
            check_only=args.check,
            event=args.event,
            body_file=args.body_file,
        )
    except PostReviewError as error:
        err_payload = {"ok": False, "reason": error.reason, "message": str(error)}
        if args.as_json:
            print(json.dumps(err_payload, indent=2, ensure_ascii=False))
        else:
            print(f"post_pr_review: {error.reason}: {error}", file=sys.stderr)
        return error.exit_code

    if args.as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(result["message"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
