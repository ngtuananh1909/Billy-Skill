#!/usr/bin/env python3
"""Run the backend test suite against a real PostgreSQL and prove that nothing was skipped.

Roughly forty backend tests skip silently when PostgreSQL is unreachable, and four of the five
test files skip on *any* exception, so exit code 0 proves nothing. This script treats a run as
evidence only when pytest exits 0 and its summary shows no skipped, failed or errored test.

PostgreSQL comes from MIGRATION_DATABASE_URL (it takes precedence) or from a throwaway
`postgres:16-alpine` container started with --start-container. Container rules (DEC-AW-047 R6):
bound to 127.0.0.1, random password passed through the environment and never printed, removed
afterwards even when the tests crash, no sudo, and the Docker daemon is never started here.

Exit codes: 0 clean run, 1 pytest failed or skipped tests, 2 usage error, 3 PostgreSQL unavailable.
Python 3.10+, standard library only. Byte-identical copies live in audit-task and pick-task.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
from secrets import token_urlsafe
import shutil
import socket
import subprocess
import sys
import time
from typing import Callable, Iterator
from urllib.parse import urlsplit
import uuid

IMAGE = "postgres:16-alpine"
DB_USER = "smart5"
DEFAULT_TIMEOUT_S = 1200
OUTPUT_TAIL_LINES = 40
PYTEST_COMMAND = ["uv", "run", "--frozen", "pytest", "-q", "-rs", "-p", "no:cacheprovider"]

_COUNT_RE = re.compile(r"(\d+) (passed|failed|skipped|errors?|xfailed|xpassed|deselected)\b")
_SUMMARY_LINE_RE = re.compile(r"(\b\d+ (?:passed|failed|skipped|errors?|xfailed|xpassed|deselected)\b.*\bin [\d.]+s|no tests ran)")
_URL_PASSWORD_RE = re.compile(r"(://[^:/\s@]+:)[^@\s]+@")


# Summary parsing --------------------------------------------------------------------


@dataclass
class PytestSummary:
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    errors: int = 0
    xfailed: int = 0
    xpassed: int = 0
    deselected: int = 0
    raw_line: str = ""

    @property
    def clean(self) -> bool:
        """Evidence quality: tests ran, none failed or errored, and none was skipped."""
        return self.passed > 0 and self.failed == 0 and self.errors == 0 and self.skipped == 0

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "failed": self.failed,
            "skipped": self.skipped,
            "errors": self.errors,
            "xfailed": self.xfailed,
            "xpassed": self.xpassed,
            "deselected": self.deselected,
            "raw_line": self.raw_line,
        }


def parse_pytest_summary(text: str) -> PytestSummary:
    """Parse the last pytest summary line, for example '626 passed, 41 skipped in 18.62s'."""
    summary = PytestSummary()
    last = ""
    for line in text.splitlines():
        match = _SUMMARY_LINE_RE.search(line)
        if match:
            last = match.group(1)
    summary.raw_line = last
    for number, word in _COUNT_RE.findall(last):
        key = "errors" if word.startswith("error") else word
        setattr(summary, key, int(number))
    return summary


def skip_reasons(text: str) -> list[str]:
    """The `SKIPPED [n] file:line: reason` lines printed by `pytest -rs`."""
    return [line.strip() for line in text.splitlines() if line.startswith("SKIPPED [")]


# Redaction --------------------------------------------------------------------------


def redact_url(url: str) -> str:
    return _URL_PASSWORD_RE.sub(r"\1***@", url)


def redact_text(text: str, secret_values: list[str] | tuple[str, ...] = ()) -> str:
    """Mask passwords in URLs and every secret value of four or more characters."""
    text = _URL_PASSWORD_RE.sub(r"\1***@", text)
    for secret in secret_values:
        if secret and len(secret) >= 4:
            text = text.replace(secret, "***")
    return text


# Running pytest ---------------------------------------------------------------------

PytestRunner = Callable[[list[str], Path, dict, int], "tuple[int, str]"]


def default_pytest_runner(cmd: list[str], cwd: Path, env: dict, timeout: int) -> tuple[int, str]:
    try:
        done = subprocess.run(
            cmd, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False
        )
    except FileNotFoundError:
        return 127, f"command not found: {cmd[0]}"
    except subprocess.TimeoutExpired as expired:
        partial = expired.stdout or b""
        text = partial.decode("utf-8", "replace") if isinstance(partial, bytes) else partial
        return 124, text
    return done.returncode, (done.stdout or "") + (done.stderr or "")


@dataclass
class PgRunResult:
    ok: bool
    exit_code: int
    summary: PytestSummary
    command_redacted: str
    duration_s: float
    reason: str = ""
    skip_reasons: list[str] = field(default_factory=list)
    output_tail: str = ""

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "exit_code": self.exit_code,
            "summary": self.summary.to_dict(),
            "command_redacted": self.command_redacted,
            "duration_s": round(self.duration_s, 1),
            "reason": self.reason,
            "skip_reasons": self.skip_reasons,
            "output_tail": self.output_tail,
        }


def run_pg_tests(
    backend: Path,
    url: str,
    *,
    runner: PytestRunner | None = None,
    secrets: list[str] | tuple[str, ...] = (),
    timeout_s: int = DEFAULT_TIMEOUT_S,
) -> PgRunResult:
    """Run the backend suite against `url` and judge the summary, not just the exit code."""
    hidden = list(secrets)
    runner = runner or default_pytest_runner
    env = dict(os.environ)
    env["MIGRATION_DATABASE_URL"] = url
    env["TEST_DATABASE_URL"] = url
    command_redacted = (
        f"MIGRATION_DATABASE_URL={redact_url(url)} TEST_DATABASE_URL={redact_url(url)} " + " ".join(PYTEST_COMMAND)
    )
    started = time.monotonic()
    exit_code, output = runner(list(PYTEST_COMMAND), backend, env, timeout_s)
    duration = time.monotonic() - started
    output = redact_text(output, hidden)
    summary = parse_pytest_summary(output)
    reasons = skip_reasons(output)
    tail = "\n".join(output.strip().splitlines()[-OUTPUT_TAIL_LINES:])

    problems: list[str] = []
    if exit_code == 124:
        problems.append(f"pytest timed out after {timeout_s}s")
    elif exit_code == 127:
        problems.append("uv was not found on PATH")
    elif exit_code != 0:
        problems.append(f"pytest exited with code {exit_code}")
    if not summary.raw_line:
        problems.append("no pytest summary line was found")
    else:
        if summary.skipped:
            problems.append(f"{summary.skipped} test(s) skipped; a skipped test proves nothing")
        if summary.failed:
            problems.append(f"{summary.failed} test(s) failed")
        if summary.errors:
            problems.append(f"{summary.errors} test(s) errored")
        if summary.passed == 0:
            problems.append("no test passed")
    ok = exit_code == 0 and summary.clean and not problems
    return PgRunResult(
        ok=ok,
        exit_code=exit_code,
        summary=summary,
        command_redacted=command_redacted,
        duration_s=duration,
        reason="; ".join(problems),
        skip_reasons=reasons,
        output_tail=tail,
    )


# Throwaway PostgreSQL ---------------------------------------------------------------


class PostgresUnavailable(RuntimeError):
    """PostgreSQL cannot be provided. The message is always a single line without secrets."""


DockerRunner = Callable[..., "tuple[int, str, str]"]


def default_docker(argv: list[str], env: dict | None = None, timeout: int = 60) -> tuple[int, str, str]:
    full_env = dict(os.environ)
    full_env.update(env or {})
    try:
        done = subprocess.run(
            argv, env=full_env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False
        )
    except FileNotFoundError:
        return 127, "", "docker not found"
    except subprocess.TimeoutExpired:
        return 124, "", f"docker timed out after {timeout}s"
    return done.returncode, done.stdout.strip(), done.stderr.strip()


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@dataclass
class PostgresHandle:
    url: str
    container: str
    secrets: list[str]


def _one_line(text: str, hidden: list[str]) -> str:
    cleaned = redact_text(text, hidden).strip().splitlines()
    first = cleaned[0].strip() if cleaned else "no error output"
    return first if len(first) <= 160 else first[:157] + "..."


@contextmanager
def throwaway_postgres(
    docker: DockerRunner | None = None,
    which: Callable[[str], "str | None"] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    free_port: Callable[[], int] = find_free_port,
    token: Callable[[], str] = lambda: token_urlsafe(24),
    ready_attempts: int = 30,
    port_attempts: int = 3,
) -> Iterator[PostgresHandle]:
    """Start `postgres:16-alpine` on 127.0.0.1 with a random password; always remove it afterwards."""
    docker = docker or default_docker
    which = which or shutil.which
    if not which("docker"):
        raise PostgresUnavailable("docker is not installed or not on PATH")
    code, _out, err = docker(["docker", "info", "--format", "{{.ServerVersion}}"], None, 30)
    if code != 0:
        raise PostgresUnavailable(
            "Docker daemon is not running; start it yourself, this tool never starts it "
            f"({_one_line(err, [])})"
        )

    password = token()
    hidden = [password]
    name = f"smart5-pgtest-{uuid.uuid4().hex[:8]}"
    started = False
    port = 0
    try:
        last_error = ""
        for _attempt in range(port_attempts):
            port = free_port()
            code, _out, err = docker(
                [
                    "docker", "run", "-d", "--name", name,
                    "-e", f"POSTGRES_USER={DB_USER}", "-e", "POSTGRES_PASSWORD",
                    "-p", f"127.0.0.1:{port}:5432", IMAGE,
                ],
                {"POSTGRES_PASSWORD": password},
                120,
            )
            if code == 0:
                started = True
                break
            last_error = _one_line(err, hidden)
            docker(["docker", "rm", "-f", name], None, 30)
            if not re.search(r"port is already allocated|address already in use", err, re.IGNORECASE):
                raise PostgresUnavailable(f"could not start {IMAGE}: {last_error}")
        if not started:
            raise PostgresUnavailable(f"could not start {IMAGE} after {port_attempts} port attempts: {last_error}")

        for _attempt in range(ready_attempts):
            code, _out, _err = docker(
                ["docker", "exec", name, "pg_isready", "-U", DB_USER, "-h", "127.0.0.1"], None, 30
            )
            if code == 0:
                break
            sleep(1)
        else:
            raise PostgresUnavailable(f"container {name} did not become ready after {ready_attempts} checks")
        url = f"postgresql+asyncpg://{DB_USER}:{password}@127.0.0.1:{port}/postgres"
        yield PostgresHandle(url=url, container=name, secrets=hidden)
    finally:
        if started:
            code, _out, err = docker(["docker", "rm", "-f", name], None, 60)
            if code != 0:
                # A container that outlives the run still holds the password in its environment.
                print(f"warning: could not remove container {name}: {_one_line(err, hidden)}; run `docker rm -f {name}`", file=sys.stderr)


# Command line -----------------------------------------------------------------------


def format_result(result: PgRunResult, source: str) -> str:
    lines = [f"PG EVIDENCE: {'OK' if result.ok else 'FAIL'}"]
    lines.append(f"  source:  {source}")
    lines.append(f"  summary: {result.summary.raw_line or '(none)'}")
    if result.reason:
        lines.append(f"  reason:  {result.reason}")
    for reason in result.skip_reasons[:10]:
        lines.append(f"  {reason}")
    if len(result.skip_reasons) > 10:
        lines.append(f"  ... and {len(result.skip_reasons) - 10} more skip reasons")
    lines.append(f"  command: {result.command_redacted}")
    if not result.ok and result.output_tail:
        lines.append("  last output:")
        lines.extend(f"    {line}" for line in result.output_tail.splitlines()[-15:])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--backend", type=Path, required=True, help="Path to the smart5-backend repository")
    parser.add_argument("--start-container", action="store_true", help="Start a throwaway postgres:16-alpine on 127.0.0.1")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_S, help="pytest timeout in seconds")
    parser.add_argument("--json-out", type=Path, default=None, help="Write the result as JSON (secrets redacted)")
    args = parser.parse_args()

    backend = args.backend.resolve()
    if not backend.is_dir():
        print(f"error: backend directory not found: {backend}", file=sys.stderr)
        return 2

    supplied = os.environ.get("MIGRATION_DATABASE_URL", "").strip()
    try:
        if supplied:
            password = urlsplit(supplied).password or ""
            result = run_pg_tests(backend, supplied, secrets=[password], timeout_s=args.timeout)
            source = "MIGRATION_DATABASE_URL (supplied)"
        elif args.start_container:
            with throwaway_postgres() as database:
                result = run_pg_tests(backend, database.url, secrets=database.secrets, timeout_s=args.timeout)
            source = f"throwaway container {IMAGE} on 127.0.0.1 (removed)"
        else:
            raise PostgresUnavailable("set MIGRATION_DATABASE_URL to a reachable PostgreSQL, or pass --start-container")
    except PostgresUnavailable as error:
        print(f"PostgreSQL unavailable: {error}", file=sys.stderr)
        return 3

    print(format_result(result, source))
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        payload = result.to_dict()
        payload["source"] = source
        args.json_out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main())
