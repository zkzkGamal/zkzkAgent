"""The `ai` command (also installed as `linux-ai`)."""

import io
import os
import pathlib
import subprocess
import sys
import time

import pytest

from linux_ai.application.observe import first_look, look
from linux_ai.infrastructure.paths import TimedPaths
from linux_ai.interfaces.cli.main import main
from samples import FakeShell, ok

V2 = pathlib.Path(__file__).resolve().parents[1]


def test_version(capsys):
    with pytest.raises(SystemExit) as exit_:
        main(["--version"])
    assert exit_.value.code == 0
    assert capsys.readouterr().out == "ai 0.0.1\n"


def test_no_arguments_prints_help(capsys):
    assert main([]) == 0
    assert capsys.readouterr().out.startswith("usage: ai")


def test_linux_ai_shows_its_own_name(capsys, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["/usr/bin/linux-ai"])
    with pytest.raises(SystemExit):
        main(["--version"])
    assert capsys.readouterr().out == "linux-ai 0.0.1\n"
    assert main([]) == 0
    assert capsys.readouterr().out.startswith("usage: linux-ai")


def test_python_dash_m_runs():
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(["src", "../shared/src"])}
    result = subprocess.run(
        [sys.executable, "-m", "linux_ai", "--version"],
        cwd=V2, env=env, capture_output=True, text=True, timeout=30,
    )
    assert (result.returncode, result.stdout) == (0, "ai 0.0.1\n")


# --- linux-ai observe ---


def test_observe_shows_the_first_look(capsys):
    assert main(["observe"], shell=FakeShell()) == 0
    shown = capsys.readouterr()
    assert shown.out == first_look(FakeShell()) + "\n"
    assert shown.err == f"({len(shown.out) - 1:,} of 2,000 characters)\n"  # apart from the text, for a person


def test_observe_shows_the_named_collectors(capsys):
    assert main(["observe", "disk", "errors"], shell=FakeShell()) == 0
    shown = capsys.readouterr()
    assert shown.out == look(FakeShell(), ("disk", "errors")) + "\n"
    assert shown.err.endswith("of 1,000 characters)\n")


def test_observe_works_in_a_terminal_with_an_old_encoding(capsys, monkeypatch):
    stdout = io.TextIOWrapper(io.BytesIO(), encoding="ascii")
    monkeypatch.setattr(sys, "stdout", stdout)
    long = "".join(f"Dec 17 10:00:00 caf\u00e9[{n}]: {chr(97 + n % 26) * (n % 40 + 1)}\n" for n in range(500))
    assert main(["observe", "errors"], shell=FakeShell(errors=(ok(long),))) == 0
    stdout.flush()
    assert b"\\u2026 (cut " in stdout.buffer.getvalue()


def test_observe_rejects_an_unknown_collector(capsys):
    shell = FakeShell()
    with pytest.raises(SystemExit) as exit_:
        main(["observe", "disk", "gpu"], shell=shell)
    assert exit_.value.code == 2
    assert "unknown collector: gpu" in capsys.readouterr().err
    assert shell.ran == []


# --- linux-ai check ---


@pytest.mark.parametrize("words, shown", [
    (["df -h"], "read_only: df is on the read-only list.\nIt would run exactly this: df -h\n"),
    (["df", "-h"], "read_only: df is on the read-only list.\nIt would run exactly this: df -h\n"),  # quotes forgotten
    (["cat", "/srv/my file"],
     "read_only: cat is on the read-only list.\nIt would run exactly this: cat '/srv/my file'\n"),
    (["journalctl --vacuum-si=1M"],
     "dangerous: '--vacuum-si' is not one of journalctl's read-only options.\nIt would need your explicit yes.\n"),
    (["rm -rf /"], "dangerous: 'rm' is not on the read-only list.\nIt would need your explicit yes.\n"),
])
def test_check_shows_the_tier_and_runs_nothing(words, shown, capsys):
    shell = FakeShell()
    assert main(["check", *words], shell=shell) == 0
    assert capsys.readouterr().out == shown
    assert shell.ran == []


def test_check_works_in_a_terminal_with_an_old_encoding(monkeypatch):
    stdout = io.TextIOWrapper(io.BytesIO(), encoding="ascii")
    monkeypatch.setattr(sys, "stdout", stdout)
    assert main(["check", "cat /srv/\u0645\u0644\u0641"]) == 0
    stdout.flush()
    assert b"cat '/srv/\\u0645\\u0644\\u0641'" in stdout.buffer.getvalue()


def test_check_needs_a_command(capsys):
    with pytest.raises(SystemExit) as exit_:
        main(["check"])
    assert exit_.value.code == 2


def test_check_follows_links_on_this_machine(tmp_path, capsys):
    (tmp_path / "link").symlink_to("/etc/shadow")
    assert main(["check", f"cat {tmp_path}/link"]) == 0
    assert "may hold a password" in capsys.readouterr().out


def test_check_gives_up_on_a_disk_that_never_answers(monkeypatch, capsys):
    class Gone:
        def real(self, path):
            time.sleep(60)

    monkeypatch.setattr("linux_ai.interfaces.cli.main.TimedPaths", lambda: TimedPaths(Gone(), timeout=0.2))
    assert main(["check", "cat /mnt/nas/list"]) == 0
    assert capsys.readouterr().out == (
        "dangerous: /mnt/nas/list did not answer in time: the disk may be a network disk that is gone.\n"
        "It would need your explicit yes.\n"
    )
