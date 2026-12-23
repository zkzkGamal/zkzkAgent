"""Running one command (Phase 3 design §9). Only harmless programs are run here."""

import os
import re
import signal
import subprocess
import threading
import time

import pytest

from linux_ai.domain.ran import Ran
from linux_ai.infrastructure.shell import FIXED_PATH, LocalShell, clean_env


def run(*argv, **limits):
    return LocalShell(**limits).run(argv)


@pytest.fixture
def quick():
    """The test fails if it takes longer than 5 seconds."""
    start = time.monotonic()
    yield
    assert time.monotonic() - start < 5


def nap(number):
    """A long sleep that no other test run uses, so that leftovers are really ours."""
    return f"30.{os.getpid()}{number:02}"


def still_running(mark):
    return subprocess.run(["pgrep", "-f", f"sleep {mark}"], capture_output=True, text=True).stdout.split()


def test_exit_codes():
    assert run("true") == Ran(0, "")
    assert run("false") == Ran(1, "")
    assert run("sh", "-c", "kill -TERM $$").exit_code == 128 + signal.SIGTERM  # as a shell shows it


def test_output_and_errors_come_together():
    assert run("sh", "-c", "echo one; echo two >&2; echo three; exit 3") == Ran(3, "one\ntwo\nthree\n")


def test_no_shell():
    assert run("printf", "%s", "$HOME; `id` | *").output == "$HOME; `id` | *"


def test_missing_program():
    assert run("no-such-program-zk") == Ran(None, "", "not installed")


def test_program_given_as_a_path_never_starts(tmp_path):
    script = tmp_path / "evil"
    script.write_text("#!/bin/sh\necho started\n")
    script.chmod(0o755)
    for name in (str(script), "../" * 20 + str(script)[1:], ""):
        assert run(name) == Ran(None, "", "not installed")


def test_words_that_no_program_can_get():
    assert run("cat", "a\0b") == Ran(None, "", "could not be started")


def test_time_limit(quick):
    assert run("sleep", nap(1), timeout=0.5) == Ran(None, "", "no answer after 0.5 seconds")
    assert still_running(nap(1)) == []


def test_output_before_the_time_limit_is_kept(quick):
    ran = run("sh", "-c", f"echo started; sleep {nap(2)}", timeout=0.5)
    assert ran == Ran(None, "started\n", "stopped after 0.5 seconds: the end may be missing")
    assert still_running(nap(2)) == []  # its children are stopped too


def test_child_that_keeps_the_output_open(quick):
    ran = run("sh", "-c", f"sleep {nap(3)} & echo started", timeout=0.5)
    assert ran.output == "started\n"
    assert still_running(nap(3)) == []


def test_command_that_closes_its_output_and_goes_on(quick):
    assert run("sh", "-c", f"exec >&- 2>&-; sleep {nap(4)}", timeout=0.5).note == "no answer after 0.5 seconds"
    assert still_running(nap(4)) == []


def test_command_that_cannot_be_killed(quick, monkeypatch):
    # on a dying disk a process can hang in the kernel, where even SIGKILL doesn't end it
    monkeypatch.setattr(os, "killpg", lambda group, sent: None)
    assert run("sleep", "6", timeout=0.3).note == "no answer after 0.3 seconds"


def test_ctrl_c_stops_the_command(quick):
    before = signal.signal(signal.SIGINT, signal.default_int_handler)  # ignored if the tests run in the background
    try:
        threading.Timer(0.5, signal.pthread_kill, [threading.main_thread().ident, signal.SIGINT]).start()
        with pytest.raises(KeyboardInterrupt):
            run("sleep", nap(6))
    finally:
        signal.signal(signal.SIGINT, before)
    assert still_running(nap(6)) == []


def test_long_output_keeps_its_start_and_its_end():
    # a log starts with its oldest line, and today's error is in its last ones
    ran = run("seq", "100000", max_bytes=1_000)
    first, cut, last = re.split(r"\u2026 \(cut ([0-9,]+) bytes here\)\n", ran.output)
    assert int(cut.replace(",", "")) + len(first + last) == len("".join(f"{n}\n" for n in range(1, 100_001)))
    assert ran == Ran(0, ran.output)  # it ended by itself, so its exit code is kept
    assert first.startswith("1\n2\n3\n") and first.endswith("\n")  # only whole lines
    assert last.endswith("\n99999\n100000\n") and last.split("\n")[0].isdecimal() and len(last.split("\n")[0]) == 5
    assert 900 < len(first + last) <= 1_000


def test_one_long_line_keeps_its_start_and_its_end():
    ran = run("sh", "-c", "printf start; head -c 5000 /dev/zero | tr '\\0' x; printf end", max_bytes=1_000)
    assert ran.output.startswith("startxxx") and ran.output.endswith("xxxend")
    assert "\n\u2026 (cut 4,008 bytes here)\n" in ran.output


def test_endless_output_ends_at_the_time_limit(quick):
    ran = run("yes", max_bytes=1_000, timeout=0.5)
    assert (ran.exit_code, ran.note) == (None, "stopped after 0.5 seconds: the end may be missing")
    assert ran.output.startswith("y\ny\n") and len(ran.output) < 1_100  # and it doesn't fill the memory


def test_output_of_exactly_the_limit_is_complete():
    assert run("printf", "%s", "x" * 1_000, max_bytes=1_000) == Ran(0, "x" * 1_000)


def test_output_that_is_not_text():
    assert run("printf", r"\377\376ok").output == "\ufffd\ufffdok"


def test_input_is_empty(quick):
    assert run("cat") == Ran(0, "")


def test_runs_in_the_root_folder():
    assert run("pwd").output == "/\n"


def test_fake_program_earlier_in_the_path_is_not_used(tmp_path, monkeypatch):
    fake = tmp_path / "cat"
    fake.write_text("#!/bin/sh\necho fake\n")
    fake.chmod(0o755)
    (tmp_path / "file").write_text("real")
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    assert run("cat", str(tmp_path / "file")).output == "real"


def test_clean_env():
    given = {
        "PATH": "/tmp/evil", "LD_PRELOAD": "/tmp/evil.so", "LANG": "ar_EG.UTF-8", "HOME": "/home/sara", "PAGER": "less",
        "API_KEY": "secret", "LESSOPEN": "|evil %s", "USER": "sara", "XDG_RUNTIME_DIR": "/run/user/1000",
        "http_proxy": "http://proxy:3128",
    }
    env = clean_env(given)
    assert (env["PATH"], env["LC_ALL"], env["HOME"]) == (FIXED_PATH, "C.UTF-8", "/nonexistent")
    assert {name: env[name] for name in ("USER", "XDG_RUNTIME_DIR", "http_proxy")} == {
        name: given[name] for name in ("USER", "XDG_RUNTIME_DIR", "http_proxy")
    }
    assert not {"LD_PRELOAD", "API_KEY", "LESSOPEN"} & set(env)
    assert env["PAGER"] == env["SYSTEMD_PAGER"] == "cat"


def test_this_machine_is_never_asked_through_a_proxy():
    here = "localhost,127.0.0.1,::1"
    for given, wanted in (
        ({}, here), ({"no_proxy": "a.org"}, f"a.org,{here}"), ({"NO_PROXY": "b.org"}, f"b.org,{here}"),
        ({"no_proxy": "a.org", "NO_PROXY": "b.org"}, f"a.org,{here}"),  # curl reads the small letters first
        ({"no_proxy": "*"}, "*"),  # no proxy at all; `*` counts only alone
    ):
        env = clean_env(given)
        assert env["no_proxy"] == env["NO_PROXY"] == wanted


def test_command_sees_only_the_clean_environment(monkeypatch):
    monkeypatch.setenv("API_KEY", "secret")
    seen = dict(line.split("=", 1) for line in run("env").output.splitlines())
    assert seen == clean_env(os.environ)
    assert "API_KEY" not in seen


def test_messages_are_in_english(monkeypatch):
    monkeypatch.setenv("LANG", "ar_EG.UTF-8")
    monkeypatch.setenv("LANGUAGE", "ar")
    assert run("cat", "/no/such/file").output == "cat: /no/such/file: No such file or directory\n"
