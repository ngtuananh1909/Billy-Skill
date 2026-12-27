#!/usr/bin/env python3
"""Atomic concurrency claim manager for project tasks.

Prevents concurrent execution of the same task by multiple agents or team members.
Uses atomic file creation (O_CREAT | O_EXCL) to guarantee single-claimant exclusivity.
"""

import argparse
import datetime
import json
import os
from pathlib import Path
import sys


def get_claim_path(claims_dir: Path, task_id: str) -> Path:
    normalized_id = task_id.strip()
    return claims_dir / f"{normalized_id}.json"


def claim_task(claims_dir: Path, task_id: str, member_id: str, force: bool = False) -> dict:
    claims_dir.mkdir(parents=True, exist_ok=True)
    claim_path = get_claim_path(claims_dir, task_id)
    utc_now = datetime.datetime.now(datetime.timezone.utc).isoformat()

    claim_data = {
        "task_id": task_id,
        "member_id": member_id,
        "claimed_at": utc_now,
        "status": "ACTIVE",
    }

    if claim_path.exists() and not force:
        try:
            with open(claim_path, "r", encoding="utf-8") as f:
                existing = json.load(f)
            if existing.get("status") == "ACTIVE":
                if existing.get("member_id") == member_id:
                    return {
                        "success": True,
                        "status": "RECLAIMED_BY_SELF",
                        "claim": existing,
                        "message": f"Task {task_id} is already claimed by you ({member_id}).",
                    }
                else:
                    return {
                        "success": False,
                        "status": "CLAIM_CONFLICT",
                        "claim": existing,
                        "message": (
                            f"Task {task_id} is actively claimed by another member: "
                            f"{existing.get('member_id')} at {existing.get('claimed_at')}."
                        ),
                    }
        except (json.JSONDecodeError, OSError) as exc:
            return {
                "success": False,
                "status": "CORRUPT_CLAIM",
                "message": f"Existing claim file is corrupted: {exc}",
            }

    flags = os.O_CREAT | os.O_WRONLY | (0 if force else os.O_EXCL)
    try:
        fd = os.open(claim_path, flags, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(claim_data, f, indent=2)
        return {
            "success": True,
            "status": "CLAIMED",
            "claim": claim_data,
            "message": f"Successfully claimed task {task_id} for member {member_id}.",
        }
    except FileExistsError:
        try:
            with open(claim_path, "r", encoding="utf-8") as f:
                existing = json.load(f)
            return {
                "success": False,
                "status": "CLAIM_CONFLICT",
                "claim": existing,
                "message": (
                    f"Task {task_id} was claimed concurrently by {existing.get('member_id')}."
                ),
            }
        except Exception:
            return {
                "success": False,
                "status": "CLAIM_CONFLICT",
                "message": f"Task {task_id} claim file exists and could not be locked.",
            }


def release_task(claims_dir: Path, task_id: str, member_id: str, force: bool = False) -> dict:
    claim_path = get_claim_path(claims_dir, task_id)
    if not claim_path.exists():
        return {
            "success": True,
            "status": "NO_CLAIM",
            "message": f"Task {task_id} has no claim to release.",
        }

    try:
        with open(claim_path, "r", encoding="utf-8") as f:
            existing = json.load(f)
    except Exception as exc:
        if force:
            claim_path.unlink(missing_ok=True)
            return {
                "success": True,
                "status": "FORCED_RELEASE",
                "message": f"Forced release of corrupt claim for {task_id}.",
            }
        return {"success": False, "status": "ERROR", "message": f"Cannot read claim file: {exc}"}

    if existing.get("member_id") != member_id and not force:
        return {
            "success": False,
            "status": "PERMISSION_DENIED",
            "message": (
                f"Cannot release claim owned by {existing.get('member_id')} without --force."
            ),
        }

    claim_path.unlink(missing_ok=True)
    return {
        "success": True,
        "status": "RELEASED",
        "message": f"Claim for task {task_id} successfully released.",
    }


def check_task(claims_dir: Path, task_id: str) -> dict:
    claim_path = get_claim_path(claims_dir, task_id)
    if not claim_path.exists():
        return {
            "exists": False,
            "status": "UNCLAIMED",
            "task_id": task_id,
            "message": f"Task {task_id} is unclaimed.",
        }

    try:
        with open(claim_path, "r", encoding="utf-8") as f:
            claim = json.load(f)
        return {
            "exists": True,
            "status": claim.get("status", "UNKNOWN"),
            "task_id": task_id,
            "member_id": claim.get("member_id"),
            "claimed_at": claim.get("claimed_at"),
            "claim": claim,
        }
    except Exception as exc:
        return {
            "exists": True,
            "status": "CORRUPT",
            "task_id": task_id,
            "error": str(exc),
        }


def list_claims(claims_dir: Path) -> dict:
    if not claims_dir.exists():
        return {"claims": []}

    claims = []
    for p in claims_dir.glob("*.json"):
        try:
            with open(p, "r", encoding="utf-8") as f:
                c = json.load(f)
            claims.append(c)
        except Exception:
            claims.append({"task_id": p.stem, "status": "CORRUPT"})
    return {"claims": claims}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--claims-dir", type=Path, required=True, help="Directory storing claims")
    parser.add_argument("--task-id", type=str, required=False, help="Target task ID")
    parser.add_argument("--member-id", type=str, required=False, help="Member ID of claimant")
    parser.add_argument(
        "--action",
        choices=["claim", "release", "check", "list"],
        default="claim",
        help="Action to perform",
    )
    parser.add_argument("--force", action="store_true", help="Force claim or release override")

    args = parser.parse_args()

    if args.action in ["claim", "release", "check"] and not args.task_id:
        parser.error(f"--task-id is required for action '{args.action}'")

    if args.action in ["claim", "release"] and not args.member_id and not args.force:
        parser.error(f"--member-id is required for action '{args.action}' unless --force is set")

    if args.action == "claim":
        res = claim_task(args.claims_dir, args.task_id, args.member_id or "unknown", force=args.force)
        print(json.dumps(res, indent=2))
        sys.exit(0 if res.get("success") else 1)

    elif args.action == "release":
        res = release_task(args.claims_dir, args.task_id, args.member_id or "unknown", force=args.force)
        print(json.dumps(res, indent=2))
        sys.exit(0 if res.get("success") else 1)

    elif args.action == "check":
        res = check_task(args.claims_dir, args.task_id)
        print(json.dumps(res, indent=2))
        sys.exit(0)

    elif args.action == "list":
        res = list_claims(args.claims_dir)
        print(json.dumps(res, indent=2))
        sys.exit(0)


if __name__ == "__main__":
    main()
