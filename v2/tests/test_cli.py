"""The `ai` command (also installed as `linux-ai`)."""

import os
import pathlib
import subprocess
import sys

import pytest

from linux_ai.interfaces.cli.main import main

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
