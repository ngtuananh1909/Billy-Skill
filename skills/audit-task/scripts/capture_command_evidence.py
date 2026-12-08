#!/usr/bin/env python3
"""Capture automated command verification evidence.

Executes a quality gate or test command in the target repository, captures
real exit codes and stdout hash, redacts sensitive secrets/tokens (in the output and in
the recorded command), and appends a structured evidence record to evidence.jsonl.
"""

import argparse
import datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


SENSITIVE_PATTERNS = [
    (re.compile(r"(Bearer\s+)[A-Za-z0-9\-_\.=]+", re.IGNORECASE), r"\1[REDACTED_TOKEN]"),
    # A URL credential such as postgresql://user:password@host (as pg_test_run.redact_url). A raw '@' inside the
    # password leaves its tail visible; a percent-encoded one (%40) does not.
    (re.compile(r"(://[^:/\s@]+:)[^@\s]+@"), r"\1***@"),
    # An environment assignment such as PGPASSWORD=... or POSTGRES_PASSWORD=..., quoted or not.
    (re.compile(r"\b([A-Z_]*PASSWORD=)\S+"), r"\1***"),
    (re.compile(r"(password\s*[:=]\s*)['\"][^'\"]+['\"]", re.IGNORECASE), r"\1'[REDACTED]'"),
    (re.compile(r"(otp_code\s*[:=]\s*)['\"]?\d{4,8}['\"]?", re.IGNORECASE), r"\1'[REDACTED_OTP]'"),
    (re.compile(r"(secret_key\s*[:=]\s*)['\"][^'\"]+['\"]", re.IGNORECASE), r"\1'[REDACTED_SECRET]'"),
    (re.compile(r"(api[_-]?key\s*[:=]\s*)['\"][^'\"]+['\"]", re.IGNORECASE), r"\1'[REDACTED_KEY]'"),
]


def redact_sensitive_data(text: str) -> tuple[str, int]:
    redactions = 0
    clean_text = text
    for pattern, replacement in SENSITIVE_PATTERNS:
        matches = len(pattern.findall(clean_text))
        if matches > 0:
            redactions += matches
            clean_text = pattern.sub(replacement, clean_text)
    return clean_text, redactions


def parse_test_counts(output: str) -> tuple[int, int, int]:
    passed = 0
    failed = 0
    skipped = 0

    # Pytest pattern: "36 passed, 2 skipped, 1 failed in 0.42s"
    m_pass = re.search(r"(\d+)\s+passed", output)
    if m_pass:
        passed = int(m_pass.group(1))
    m_fail = re.search(r"(\d+)\s+failed", output)
    if m_fail:
        failed = int(m_fail.group(1))
    m_skip = re.search(r"(\d+)\s+(?:skipped|deselected)", output)
    if m_skip:
        skipped = int(m_skip.group(1))

    # Vitest / Jest pattern: "Tests  42 passed (42)"
    m_vitest_pass = re.search(r"Tests\s+(\d+)\s+passed", output)
    if m_vitest_pass and not m_pass:
        passed = int(m_vitest_pass.group(1))
    m_vitest_fail = re.search(r"Tests\s+(\d+)\s+failed", output)
    if m_vitest_fail and not m_fail:
        failed = int(m_vitest_fail.group(1))

    return passed, failed, skipped


def capture_command(
    repo_path: Path,
    command: str,
    command_id: str,
    repository_name: str,
    output_file: Path | None = None,
) -> dict:
    started_at = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Get target SHA
    sha_res = subprocess.run(
        ["git", "-C", str(repo_path), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    commit_sha = sha_res.stdout.strip() if sha_res.returncode == 0 else "UNKNOWN_SHA"

    try:
        proc = subprocess.run(
            command,
            cwd=str(repo_path),
            shell=True,
            capture_output=True,
            text=True,
            check=False,
            timeout=300,
        )
        exit_code = proc.returncode
        raw_output = proc.stdout + "\n" + proc.stderr
    except subprocess.TimeoutExpired as te:
        exit_code = 124
        raw_output = f"Command timed out after 300s: {te}"
    except Exception as exc:
        exit_code = 1
        raw_output = f"Command execution error: {exc}"

    finished_at = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    clean_output, output_redactions = redact_sensitive_data(raw_output)
    clean_command, command_redactions = redact_sensitive_data(command)
    redacted_count = output_redactions + command_redactions

    stdout_hasher = hashlib.sha256()
    stdout_hasher.update(clean_output.encode("utf-8"))
    stdout_sha256 = stdout_hasher.hexdigest()

    passed, failed, skipped = parse_test_counts(clean_output)

    record = {
        "type": "command_evidence",
        "command_id": command_id,
        "repository": repository_name,
        "commit_sha": commit_sha,
        "working_directory": str(repo_path.resolve()),
        "command": clean_command,
        "started_at": started_at,
        "finished_at": finished_at,
        "exit_code": exit_code,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "stdout_sha256": stdout_sha256,
        "status": "EXECUTED",
        "redacted_tokens_count": redacted_count,
    }

    if output_file:
        output_file.parent.mkdir(parents=True, exist_ok=True)
        with open(output_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")

    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-path", type=Path, required=True, help="Path to repository")
    parser.add_argument("--repo-name", type=str, required=True, help="Repository name (e.g. smart5-backend)")
    parser.add_argument("--command", type=str, required=True, help="Shell command to execute")
    parser.add_argument("--command-id", type=str, default="CMD-001", help="Command identifier")
    parser.add_argument("--output", type=Path, default=None, help="Path to evidence.jsonl")

    args = parser.parse_args()
    record = capture_command(
        repo_path=args.repo_path,
        command=args.command,
        command_id=args.command_id,
        repository_name=args.repo_name,
        output_file=args.output,
    )

    print(json.dumps(record, indent=2))
    return record["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
