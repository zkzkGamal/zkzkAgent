"""`lab try --live` shows each line while it happens. With a pretend machine: no VM is started."""

import sys
import types

import pytest

from data_engine.lab import live
from data_engine.lab.case import Result, try_case
from data_engine.lab.live import Live
from pretend_machine import PretendMachine
from test_lab_case import GOOD


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """Time stands still, so that a busy computer can't change what is printed."""
    monkeypatch.setattr(live, "time", types.SimpleNamespace(monotonic=lambda: 0.0))


class Answers:
    def __init__(self, result, capsys):
        self.result, self.capsys = result, capsys
        self.before = None

    def run(self, line, seconds):
        self.before = self.capsys.readouterr().out
        return self.result


def test_a_line_is_shown_before_it_runs(capsys):
    """Otherwise you would look at nothing while a slow line runs."""
    machine = Answers(Result(0, "one\ntwo\n"), capsys)
    assert Live(machine).run("sleep 5; echo one; echo two", 180) == machine.result
    assert machine.before == "    $ sleep 5; echo one; echo two\n"
    assert capsys.readouterr().out == "        one\n        two\n      -> exit code 0, 0.0 s\n"


@pytest.mark.parametrize("result, shown", [
    (Result(7, ""), "      -> exit code 7, 0.0 s\n"),
    (Result(None, "", "no answer after 180 seconds"), "      -> no answer after 180 seconds, 0.0 s\n"),
    (Result(0, "a \x1b[2Jb\n\n"), "        a \\x1b[2Jb\n      -> exit code 0, 0.0 s\n"),
    (Result(0, "".join(f"{n}\n" for n in range(1, 13))),
     "        ... 2 earlier lines\n" + "".join(f"        {n}\n" for n in range(3, 13)) + "      -> exit code 0, 0.0 s\n"),
])
def test_what_a_line_did(capsys, result, shown):
    Live(Answers(result, capsys)).run("x", 180)
    assert capsys.readouterr().out == shown


def test_a_whole_run(capsys):
    machine = PretendMachine()
    shown_machine = Live(machine)
    assert try_case(GOOD, shown_machine, on_step=shown_machine.step) is None
    shown = capsys.readouterr().out
    titles = [line for line in shown.splitlines() if line.startswith("  step ")]
    assert titles == [
        "  step 1, packages", "  step 2, setup", "  step 3, healthy machine", "  step 4, inject",
        "  step 5, broken machine", "  step 6, fix", "  step 7, repaired machine",
    ]
    assert [line[6:] for line in shown.splitlines() if line.startswith("    $ ")] == machine.ran
    assert shown.index("  step 4, inject") < shown.index("    $ unset site") < shown.index("  step 5, broken machine")


def test_a_restart_is_shown(capsys):
    machine = PretendMachine()
    Live(machine).restart()
    assert machine.ran == ["RESTART"] and capsys.readouterr().out == "    restarting the machine ...\n"


def test_colors_only_on_a_terminal(capsys, monkeypatch):
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)  # the other tests have no terminal, and see no colors
    shown_machine = Live(PretendMachine())
    shown_machine.step(1, "packages")
    shown_machine.run("set site", 180)
    assert "\x1b[" in capsys.readouterr().out
