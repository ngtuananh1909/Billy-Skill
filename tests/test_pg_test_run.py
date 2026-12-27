"""Tests for pg_test_run.py (TASK-E00-013, Task 4).

The Docker CLI is replaced by a recording fake. Nothing here starts a real container, calls sudo
or touches the Docker daemon (DEC-AW-047 R6).
"""

import contextlib
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "core-skills" / "audit-task" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import pg_test_run as pg  # noqa: E402

PASSWORD = "s3cretpw0123456789abcdef"


class TestSummaryParsing(unittest.TestCase):
    def test_passed_and_skipped(self):
        s = pg.parse_pytest_summary("626 passed, 41 skipped in 18.62s")
        self.assertEqual((s.passed, s.skipped, s.failed, s.errors), (626, 41, 0, 0))
        self.assertFalse(s.clean)

    def test_clean_run_has_only_passed_tests(self):
        s = pg.parse_pytest_summary("667 passed in 20.00s")
        self.assertEqual(s.passed, 667)
        self.assertTrue(s.clean)

    def test_failed_error_and_skipped_together(self):
        s = pg.parse_pytest_summary("1 failed, 5 passed, 2 skipped, 1 error in 3.4s")
        self.assertEqual((s.failed, s.passed, s.skipped, s.errors), (1, 5, 2, 1))
        self.assertFalse(s.clean)

    def test_plural_errors_and_decorated_summary_line(self):
        s = pg.parse_pytest_summary("=========== 2 errors in 0.50s ===========")
        self.assertEqual(s.errors, 2)
        self.assertFalse(s.clean)

    def test_no_tests_ran_is_not_clean(self):
        s = pg.parse_pytest_summary("no tests ran in 0.01s")
        self.assertEqual(s.passed, 0)
        self.assertFalse(s.clean)

    def test_warnings_do_not_make_a_run_unclean(self):
        self.assertTrue(pg.parse_pytest_summary("10 passed, 3 warnings in 1.0s (0:00:01)").clean)

    def test_xfail_and_deselected_are_counted_but_do_not_fail_the_run(self):
        s = pg.parse_pytest_summary("10 passed, 1 xfailed, 2 deselected in 1.0s")
        self.assertEqual((s.xfailed, s.deselected), (1, 2))
        self.assertTrue(s.clean)

    def test_the_last_summary_line_wins(self):
        text = "tests/test_x.py::test_in_2s PASSED in 2s\n3 failed in 1.0s\n\n5 passed in 2.0s\n"
        self.assertEqual(pg.parse_pytest_summary(text).passed, 5)

    def test_empty_output_is_not_clean(self):
        s = pg.parse_pytest_summary("")
        self.assertFalse(s.clean)
        self.assertEqual(s.raw_line, "")

    def test_skip_reasons_are_collected_from_the_short_summary(self):
        text = (
            "SKIPPED [1] tests/test_migrations.py:140: Database unreachable, skipping migration tests: boom\n"
            "SKIPPED [8] tests/test_sec_rbac_matrix_http.py:177: PostgreSQL not reachable\n"
            "626 passed, 9 skipped in 5.0s\n"
        )
        reasons = pg.skip_reasons(text)
        self.assertEqual(len(reasons), 2)
        self.assertIn("Database unreachable", reasons[0])


class TestRedaction(unittest.TestCase):
    def test_url_password_is_masked(self):
        self.assertEqual(
            pg.redact_url("postgresql+asyncpg://postgres:hunter2@127.0.0.1:5432/postgres"),
            "postgresql+asyncpg://postgres:***@127.0.0.1:5432/postgres",
        )

    def test_url_without_password_is_unchanged(self):
        self.assertEqual(pg.redact_url("postgresql://127.0.0.1/db"), "postgresql://127.0.0.1/db")

    def test_secret_is_removed_from_free_text(self):
        self.assertEqual(pg.redact_text("login failed for hunter2 at x", ["hunter2"]), "login failed for *** at x")

    def test_short_or_empty_secrets_are_ignored(self):
        self.assertEqual(pg.redact_text("a b c", ["", "a"]), "a b c")


class RecordingPytest:
    """Stands in for the pytest subprocess."""

    def __init__(self, returncode=0, output="667 passed in 20.00s\n"):
        self.returncode, self.output, self.calls = returncode, output, []

    def __call__(self, cmd, cwd, env, timeout):
        self.calls.append({"cmd": list(cmd), "cwd": Path(cwd), "env": dict(env), "timeout": timeout})
        return self.returncode, self.output


class TestRunPgTests(unittest.TestCase):
    URL = f"postgresql+asyncpg://postgres:{PASSWORD}@127.0.0.1:55001/postgres"

    def run_with(self, runner, **kwargs):
        return pg.run_pg_tests(Path("/tmp/backend"), self.URL, runner=runner, secrets=[PASSWORD], **kwargs)

    def test_clean_run_is_ok_and_sets_both_url_variables(self):
        runner = RecordingPytest()
        result = self.run_with(runner)
        self.assertTrue(result.ok)
        env = runner.calls[0]["env"]
        self.assertEqual(env["MIGRATION_DATABASE_URL"], self.URL)
        self.assertEqual(env["TEST_DATABASE_URL"], self.URL)
        self.assertIn("-rs", runner.calls[0]["cmd"])
        self.assertIn("no:cacheprovider", runner.calls[0]["cmd"])
        self.assertEqual(runner.calls[0]["cmd"][:3], ["uv", "run", "--frozen"])
        self.assertEqual(runner.calls[0]["timeout"], 1200)

    def test_any_skip_makes_the_run_not_ok_even_with_exit_code_zero(self):
        out = "SKIPPED [1] tests/test_migrations.py:140: Database unreachable\n626 passed, 41 skipped in 18.62s\n"
        result = self.run_with(RecordingPytest(0, out))
        self.assertFalse(result.ok)
        self.assertEqual(result.summary.skipped, 41)
        self.assertEqual(len(result.skip_reasons), 1)
        self.assertIn("skipped", result.reason)

    def test_failures_make_the_run_not_ok(self):
        result = self.run_with(RecordingPytest(1, "1 failed, 10 passed in 2.0s\n"))
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)

    def test_exit_code_zero_without_a_summary_is_not_ok(self):
        self.assertFalse(self.run_with(RecordingPytest(0, "something odd\n")).ok)

    def test_timeout_exit_code_is_reported(self):
        result = self.run_with(RecordingPytest(124, "partial output\n"))
        self.assertFalse(result.ok)
        self.assertIn("timed out", result.reason)

    def test_password_never_appears_in_the_result(self):
        leaking = f"connect failed for {PASSWORD} and {self.URL}\n3 passed, 1 failed in 1s\n"
        result = self.run_with(RecordingPytest(1, leaking))
        blob = json.dumps(result.to_dict())
        self.assertNotIn(PASSWORD, blob)
        self.assertNotIn(PASSWORD, result.command_redacted)
        self.assertIn("***", result.output_tail)

    def test_custom_timeout_is_passed_through(self):
        runner = RecordingPytest()
        self.run_with(runner, timeout_s=30)
        self.assertEqual(runner.calls[0]["timeout"], 30)

    def test_only_the_last_lines_of_output_are_kept(self):
        out = "\n".join(f"line {i}" for i in range(500)) + "\n5 passed in 1s\n"
        result = self.run_with(RecordingPytest(0, out))
        self.assertLessEqual(len(result.output_tail.splitlines()), 40)
        self.assertIn("5 passed", result.output_tail)


class FakeDocker:
    """Records docker calls. `script` maps a sub-command to a list of (rc, out, err) answers."""

    def __init__(self, script=None):
        self.script = {key: list(value) for key, value in (script or {}).items()}
        self.calls = []

    def __call__(self, argv, env=None, timeout=60):
        self.calls.append({"argv": list(argv), "env": dict(env or {})})
        key = argv[1] if len(argv) > 1 else ""
        if key == "compose":
            key = "compose"
        answers = self.script.get(key)
        if answers:
            return answers.pop(0) if len(answers) > 1 else answers[0]
        defaults = {"info": (0, "26.1.0", ""), "run": (0, "abcdef123456", ""), "exec": (0, "accepting connections", ""), "rm": (0, "", ""), "ps": (0, "", "")}
        return defaults.get(key, (0, "", ""))

    def argv_of(self, sub):
        return [c["argv"] for c in self.calls if c["argv"][1:2] == [sub]]


def which_all(name):
    return f"/usr/bin/{name}"


def fixed_ports(*ports):
    iterator = iter(ports)
    return lambda: next(iterator)


class TestThrowawayPostgres(unittest.TestCase):
    def open(self, docker, **kwargs):
        kwargs.setdefault("which", which_all)
        kwargs.setdefault("sleep", lambda seconds: None)
        kwargs.setdefault("free_port", fixed_ports(55001, 55002, 55003))
        kwargs.setdefault("token", lambda: PASSWORD)
        return pg.throwaway_postgres(docker=docker, **kwargs)

    def test_starts_one_loopback_container_and_removes_it(self):
        docker = FakeDocker()
        with self.open(docker) as db:
            self.assertEqual(db.url, f"postgresql+asyncpg://postgres:{PASSWORD}@127.0.0.1:55001/postgres")
            self.assertTrue(db.container.startswith("billy-pgtest-"))
            self.assertEqual(db.secrets, [PASSWORD])
        run = docker.argv_of("run")[0]
        self.assertIn("127.0.0.1:55001:5432", run)
        self.assertIn("postgres:16-alpine", run)
        self.assertIn("--name", run)
        self.assertEqual(docker.argv_of("rm")[-1][:3], ["docker", "rm", "-f"])
        self.assertEqual(docker.argv_of("rm")[-1][-1], db.container)

    def test_password_is_passed_through_the_environment_never_argv(self):
        docker = FakeDocker()
        with self.open(docker):
            pass
        for call in docker.calls:
            self.assertNotIn(PASSWORD, " ".join(call["argv"]), call["argv"])
        run_call = next(c for c in docker.calls if c["argv"][1:2] == ["run"])
        self.assertEqual(run_call["env"]["POSTGRES_PASSWORD"], PASSWORD)
        self.assertIn("POSTGRES_PASSWORD", run_call["argv"])

    def test_container_is_removed_when_the_body_raises(self):
        docker = FakeDocker()
        with self.assertRaises(RuntimeError):
            with self.open(docker):
                raise RuntimeError("pytest crashed")
        self.assertEqual(len(docker.argv_of("rm")), 1)

    def test_waits_until_postgres_accepts_connections(self):
        docker = FakeDocker({"exec": [(1, "", "no response"), (1, "", "no response"), (0, "accepting connections", "")]})
        with self.open(docker):
            pass
        self.assertEqual(len(docker.argv_of("exec")), 3)

    def test_never_ready_raises_and_still_removes_the_container(self):
        docker = FakeDocker({"exec": [(1, "", "no response")]})
        with self.assertRaises(pg.PostgresUnavailable) as caught:
            with self.open(docker, ready_attempts=3):
                self.fail("body must not run")
        self.assertIn("did not become ready", str(caught.exception))
        self.assertEqual(len(docker.argv_of("rm")), 1)

    def test_docker_missing_raises_one_line(self):
        with self.assertRaises(pg.PostgresUnavailable) as caught:
            with self.open(FakeDocker(), which=lambda name: None):
                self.fail("body must not run")
        self.assertIn("docker", str(caught.exception))
        self.assertNotIn("\n", str(caught.exception))

    def test_docker_daemon_down_raises_one_line_and_never_tries_to_start_it(self):
        docker = FakeDocker({"info": [(1, "", "Cannot connect to the Docker daemon at unix:///var/run/docker.sock")]})
        with self.assertRaises(pg.PostgresUnavailable) as caught:
            with self.open(docker):
                self.fail("body must not run")
        self.assertIn("daemon", str(caught.exception))
        self.assertEqual(docker.argv_of("run"), [])
        joined = " ".join(" ".join(c["argv"]) for c in docker.calls)
        self.assertNotIn("sudo", joined)
        self.assertNotIn("systemctl", joined)

    def test_busy_port_is_retried_on_another_port(self):
        docker = FakeDocker({"run": [(125, "", "Bind for 127.0.0.1:55001 failed: port is already allocated"), (0, "abc", "")]})
        with self.open(docker) as db:
            self.assertIn(":55002/", db.url)
        runs = docker.argv_of("run")
        self.assertEqual(len(runs), 2)
        self.assertIn("127.0.0.1:55002:5432", runs[1])

    def test_other_start_failure_raises_without_retrying(self):
        docker = FakeDocker({"run": [(125, "", "pull access denied for postgres")]})
        with self.assertRaises(pg.PostgresUnavailable) as caught:
            with self.open(docker):
                self.fail("body must not run")
        self.assertIn("pull access denied", str(caught.exception))
        self.assertEqual(len(docker.argv_of("run")), 1)

    def test_start_failure_message_never_contains_the_password(self):
        docker = FakeDocker({"run": [(125, "", f"error with {PASSWORD}")]})
        with self.assertRaises(pg.PostgresUnavailable) as caught:
            with self.open(docker):
                pass
        self.assertNotIn(PASSWORD, str(caught.exception))

    def test_exhausted_port_retries_raise(self):
        docker = FakeDocker({"run": [(125, "", "port is already allocated")]})
        with self.assertRaises(pg.PostgresUnavailable):
            with self.open(docker, free_port=fixed_ports(1, 2, 3, 4, 5, 6), port_attempts=3):
                pass
        self.assertEqual(len(docker.argv_of("run")), 3)

    def test_only_the_expected_image_is_used(self):
        docker = FakeDocker()
        with self.open(docker):
            pass
        images = [a for a in docker.argv_of("run")[0] if "/" in a or ":" in a and a.startswith("postgres")]
        self.assertEqual([a for a in images if a.startswith("postgres")], ["postgres:16-alpine"])


class TestFindFreePort(unittest.TestCase):
    def test_returns_a_bindable_loopback_port(self):
        import socket

        port = pg.find_free_port()
        self.assertGreater(port, 1023)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", port))


def write_fake_uv(directory: Path, body: str) -> None:
    script = directory / "uv"
    script.write_text("#!/usr/bin/env bash\n" + body + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)


class TestCommandLine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.backend = Path(self.tmp.name) / "acme-backend"
        self.backend.mkdir()
        self.bin = Path(self.tmp.name) / "bin"
        self.bin.mkdir()

    def run_cli(self, *args, env_extra=None, path_dirs=None):
        env = {k: v for k, v in os.environ.items() if k not in {"MIGRATION_DATABASE_URL", "TEST_DATABASE_URL"}}
        env["PATH"] = os.pathsep.join([str(d) for d in (path_dirs or [self.bin])] + ["/usr/bin", "/bin"])
        env.update(env_extra or {})
        return subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "pg_test_run.py"), "--backend", str(self.backend), *args],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )

    def test_without_a_url_or_flag_exits_three_with_one_line(self):
        result = self.run_cli()
        self.assertEqual(result.returncode, 3)
        self.assertEqual(len(result.stderr.strip().splitlines()), 1)
        self.assertIn("MIGRATION_DATABASE_URL", result.stderr)
        self.assertIn("--start-container", result.stderr)

    def test_start_container_without_docker_exits_three_with_one_line(self):
        empty = Path(self.tmp.name) / "empty"
        empty.mkdir()
        result = self.run_cli("--start-container", env_extra={"PATH": str(empty)})
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual(len(result.stderr.strip().splitlines()), 1)
        self.assertIn("docker", result.stderr)

    def test_missing_backend_directory_exits_two(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "pg_test_run.py"), "--backend", str(Path(self.tmp.name) / "nope")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 2)

    def test_clean_run_with_a_supplied_url_exits_zero(self):
        write_fake_uv(self.bin, 'echo "667 passed in 20.00s"')
        url = f"postgresql+asyncpg://postgres:{PASSWORD}@127.0.0.1:1/postgres"
        result = self.run_cli(env_extra={"MIGRATION_DATABASE_URL": url})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("PG EVIDENCE: OK", result.stdout)
        self.assertIn("667 passed", result.stdout)

    def test_skipped_tests_exit_one_and_list_the_reasons(self):
        write_fake_uv(self.bin, 'echo "SKIPPED [1] tests/test_migrations.py:140: Database unreachable"; echo "626 passed, 41 skipped in 18.62s"')
        url = f"postgresql+asyncpg://postgres:{PASSWORD}@127.0.0.1:1/postgres"
        result = self.run_cli(env_extra={"MIGRATION_DATABASE_URL": url})
        self.assertEqual(result.returncode, 1)
        self.assertIn("PG EVIDENCE: FAIL", result.stdout)
        self.assertIn("41 skipped", result.stdout)
        self.assertIn("Database unreachable", result.stdout)

    def test_the_password_never_reaches_stdout_stderr_or_json(self):
        write_fake_uv(self.bin, 'echo "boom $MIGRATION_DATABASE_URL"; echo "1 failed, 2 passed in 1s"; exit 1')
        url = f"postgresql+asyncpg://postgres:{PASSWORD}@127.0.0.1:1/postgres"
        out = Path(self.tmp.name) / "result.json"
        result = self.run_cli("--json-out", str(out), env_extra={"MIGRATION_DATABASE_URL": url})
        self.assertEqual(result.returncode, 1)
        for blob in (result.stdout, result.stderr, out.read_text(encoding="utf-8")):
            self.assertNotIn(PASSWORD, blob)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["ok"], False)

    def test_a_supplied_url_wins_over_the_start_container_flag(self):
        write_fake_uv(self.bin, 'echo "5 passed in 1s"')
        url = f"postgresql+asyncpg://postgres:{PASSWORD}@127.0.0.1:1/postgres"
        result = self.run_cli("--start-container", env_extra={"MIGRATION_DATABASE_URL": url})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("MIGRATION_DATABASE_URL", result.stdout)



class TestReviewFixes(unittest.TestCase):
    def test_output_with_an_invalid_utf8_byte_does_not_crash_the_runner(self):
        code, output = pg.default_pytest_runner(
            [sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'caf\\xe9 5 passed in 1.0s')"],
            Path.cwd(), dict(os.environ), 30,
        )
        self.assertEqual(code, 0)
        self.assertIn("5 passed in 1.0s", output)

    def test_docker_output_with_an_invalid_byte_does_not_crash(self):
        code, out, _err = pg.default_docker([sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'x\\xe9y')"], None, 30)
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("x"))

    def test_a_failed_container_removal_is_reported_on_stderr(self):
        docker = FakeDocker({"rm": [(1, "", "removal of container is already in progress")]})
        captured = io.StringIO()
        with contextlib.redirect_stderr(captured):
            with pg.throwaway_postgres(docker=docker, which=which_all, sleep=lambda s: None, free_port=fixed_ports(55001), token=lambda: PASSWORD):
                pass
        message = captured.getvalue()
        self.assertIn("could not remove container", message)
        self.assertNotIn(PASSWORD, message)


if __name__ == "__main__":
    unittest.main()
