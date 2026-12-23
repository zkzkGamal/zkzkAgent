"""The gate on the real disk: v1's results, case for case (tests/test_gate.py)."""

import os

import pytest

from zkzk_shared.infrastructure.command_gate import command_argv, needs_confirmation

# Copied verbatim from v1's tests/test_gate.py, as fixed expected results
V1_SAFE = [
    "uname -r", "mkdir -p /tmp/x/static", "find . -name project_code.txt", "ls -la ~/Desktop",
    "find . -name '*.py' -type f -maxdepth 2",
]
V1_RISKY = [
    "sudo apt install -y cowsay", "pip install fastapi", "rm -rf build", "cat a > b",
    "ls && rm x", "find . -delete", "find . -exec rm {} ;", "python3 -c 'import os'",
    "echo $(whoami)", "uname -r; reboot", "", "ls | xargs rm", "/bin/rm -rf x",
    # bash expansions that turn a safe-looking word into -delete / -exec (final review C1)
    "find ~ $'-delete'", "find ~ $X-delete", "find ~ {-delete,-true}", "find ~ ${X:--delete}",
    "find . $'-exec' rm -rf DIR {} +", "find /tmp -maxdepth 0 -fprint0 ~/.bashrc",
    "echo ${x:=$'\\x24\\x28CMD\\x29'}${x@P}", "echo $[x]", "find . -name x -fls out",
]


@pytest.mark.parametrize("command", V1_SAFE)
def test_v1_safe_commands_run_without_asking(command):
    assert needs_confirmation(command) is False


@pytest.mark.parametrize("command", V1_RISKY)
def test_v1_risky_commands_ask(command):
    assert needs_confirmation(command) is True


def test_glob_matching_an_option_asks(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.txt").write_text("a")
    assert needs_confirmation("ls *.txt") is False
    (tmp_path / "-delete").write_text("")
    assert needs_confirmation("ls *") is True  # the glob would expand to an option


def test_v1_argv_is_exact(tmp_path):
    assert command_argv("ls -la ~/Desktop") == ["ls", "-la", os.path.expanduser("~/Desktop")]
    assert command_argv("find . -name '*.py' -type f -maxdepth 2") == [
        "find", ".", "-name", "*.py", "-type", "f", "-maxdepth", "2",
    ]
    (tmp_path / "a.txt").write_text("a")
    assert command_argv("ls *.txt", cwd=tmp_path) == ["ls", "a.txt"]


def test_local_paths_real_follows_links(tmp_path):
    from zkzk_shared.infrastructure.command_gate import LocalPaths

    (tmp_path / "target").write_text("x")
    (tmp_path / "link").symlink_to(tmp_path / "target")
    target = str((tmp_path / "target").resolve())
    paths = LocalPaths(cwd=tmp_path)
    assert paths.real("link") == target  # relative: from cwd, not from the process's folder
    assert paths.real(str(tmp_path / "link")) == target
    assert paths.real(str(tmp_path / "sub" / ".." / "target")) == target
