#!/usr/bin/env python3
"""Generate a collision-free hash decision ID: DEC-AW-YYYYMMDD-<hex4>.

Reads an existing DECISIONS.md ledger (if present) and picks a random 4-digit
lowercase hex suffix that does not match any `DEC-AW-*` ID already in the file.
Python 3.10+, standard library only.

Usage:
  new_decision_id.py --decisions-file PATH [--date YYYYMMDD] [--json]
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import secrets
import sys

DECISION_ID_RE = re.compile(r"\bDEC-AW-(?:\d{8}-[0-9a-f]{4}|\d+)\b", re.IGNORECASE)
DATE_RE = re.compile(r"^\d{8}$")
MAX_ATTEMPTS = 1024


def validate_date(raw_date: str | None) -> str:
    """Return a validated YYYYMMDD date string (UTC today when omitted)."""
    if raw_date is None or raw_date == "":
        return datetime.now(timezone.utc).strftime("%Y%m%d")
    candidate = raw_date.strip()
    if not DATE_RE.fullmatch(candidate):
        raise ValueError(f"--date must be YYYYMMDD, got {raw_date!r}")
    try:
        datetime.strptime(candidate, "%Y%m%d")
    except ValueError as error:
        raise ValueError(f"--date is not a valid calendar date: {raw_date!r}") from error
    return candidate


def collect_existing_ids(decisions_file: Path) -> tuple[set[str], bool]:
    """Return (lowercased existing DEC-AW IDs, whether the file exists)."""
    if not decisions_file.exists():
        return set(), False
    if not decisions_file.is_file():
        raise OSError(f"decisions path is not a regular file: {decisions_file}")
    text = decisions_file.read_text(encoding="utf-8")
    return {match.group(0).lower() for match in DECISION_ID_RE.finditer(text)}, True


def generate_decision_id(
    decisions_file: Path,
    date_str: str | None = None,
    *,
    max_attempts: int = MAX_ATTEMPTS,
) -> tuple[str, dict]:
    """Generate a unique DEC-AW-YYYYMMDD-<hex4> ID avoiding collisions in decisions_file."""
    day = validate_date(date_str)
    existing, file_exists = collect_existing_ids(decisions_file)
    for _ in range(max_attempts):
        suffix = secrets.token_hex(2)
        candidate = f"DEC-AW-{day}-{suffix}"
        if candidate.lower() not in existing:
            return candidate, {
                "decision_id": candidate,
                "date": day,
                "decisions_file": str(decisions_file),
                "existing_count": len(existing),
                "file_exists": file_exists,
            }
    raise RuntimeError(
        f"Failed to generate a unique DEC-AW-{day}-<hex4> ID after {max_attempts} attempts"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--decisions-file",
        required=True,
        type=Path,
        help="Path to agent-work/DECISIONS.md",
    )
    parser.add_argument(
        "--date",
        default=None,
        help="Date prefix in YYYYMMDD format (default: today UTC)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Output JSON metadata instead of plain ID",
    )
    args = parser.parse_args(argv)

    try:
        decision_id, metadata = generate_decision_id(args.decisions_file, args.date)
    except ValueError as error:
        print(f"new_decision_id: error: {error}", file=sys.stderr)
        return 2
    except OSError as error:
        print(f"new_decision_id: error: {error}", file=sys.stderr)
        return 2
    except RuntimeError as error:
        print(f"new_decision_id: error: {error}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(metadata, indent=2, ensure_ascii=False))
    else:
        print(decision_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
