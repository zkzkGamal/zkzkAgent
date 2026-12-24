"""The lab's check of itself (Phase 4 design §12). Here nothing is run: these tests check that the checks can fail."""

import re

import pytest

from data_engine.lab import selftest
from data_engine.lab.case import Failure, Result

BAD = [check for check in selftest.CHECKS if check.step]


class Answers:
    """A pretend machine that answers each line by the first pattern in it. Everything else works and prints nothing."""

    def __init__(self, **answers):
        self.answers, self.ran = answers, []

    def run(self, line, seconds):
        self.ran.append(line)
        return next((answer for pattern, answer in self.answers.items() if pattern in line), Result(0, ""))

    def restart(self):
        self.ran.append("RESTART")


def failing(step, problem, moment="somewhere"):
    return lambda *_, **__: Failure(step, moment, problem)


def test_every_bad_recipe_is_valid_text():
    """Then it fails for the reason we mean, not because of a typing mistake: building it read and checked it."""
    names = [check.name for check in selftest.CHECKS]
    assert len(set(names)) == len(names)
    assert {check.step for check in BAD} == {1, 2, 3, 4, 5, 7, 9}  # 6 is a line that fails, like 2 and 4
    good = selftest.recipe()
    for check in BAD:
        assert check.case != good, check.name


@pytest.mark.parametrize("check", BAD, ids=lambda check: check.name)
def test_selftest_fails_if_a_bad_recipe_passes(monkeypatch, check):
    monkeypatch.setattr(selftest, "try_case", lambda *_, **__: None)
    assert check.work(Answers()) == f"it passed, but it must fail at step {check.step}"
    monkeypatch.setattr(selftest, "try_case", failing(check.step, check.problem + " and more"))
    assert check.work(Answers()) is None
    monkeypatch.setattr(selftest, "try_case", failing(check.step, "line 1 of something else", "a moment"))
    assert check.work(Answers()) == f"it failed at step {check.step}, a moment: line 1 of something else"
    monkeypatch.setattr(selftest, "try_case", failing(6, check.problem, "fix"))
    assert check.work(Answers()) == f"it failed at step 6, fix: {check.problem}"


def test_only_the_endless_line_has_a_short_limit(monkeypatch):
    limits = {}
    for check in BAD:
        monkeypatch.setattr(selftest, "try_case", lambda case, vm, line_seconds: limits.update({check.name: line_seconds}))
        check.work(Answers())
    assert sorted(limits.values()) == [5, *[180] * (len(BAD) - 1)]


def test_a_restart_must_not_hide_that_a_fix_does_nothing():
    check = next(check for check in BAD if check.name == "a fault that only the restart cures")
    assert check.case.fix == ("true",) and "fix" in check.case.restart and check.step == 7


def named(part):
    return next(check for check in selftest.CHECKS if part in check.name)


@pytest.fixture
def good(monkeypatch):
    """The good recipe, on a machine where a search finds only what the check itself wrote there."""
    monkeypatch.setattr(selftest, "try_case", lambda case, vm, line_seconds: vm.run(" ".join(case.fix), 1) and None)
    return named("good recipe")


CONTROL = Result(0, "the journal\n/root/control\n")


def test_the_good_recipe_must_pass_and_leave_no_trace(good, monkeypatch):
    assert all(selftest.MARK in line for name in ("setup", "inject", "symptom", "fix", "check", "keep")
               for line in getattr(good.case, name))
    assert good.case.packages and good.case.restart == ("setup", "inject", "fix")
    machine = Answers(**{f"-F {selftest.CONTROL}": CONTROL})
    assert good.work(machine) is None
    first = next(number for number, line in enumerate(machine.ran) if f"-F {selftest.MARK}" in line)
    assert not any(selftest.CONTROL in line for line in machine.ran[:first])  # the control comes after the search

    found = Answers(**{f"-F {selftest.MARK}": Result(0, "/root/.bash_history\n"), f"-F {selftest.CONTROL}": CONTROL})
    assert good.work(found) == "a line of the recipe can be found in: /root/.bash_history"
    for half in ("", "the journal\n", "/root/control\n"):  # a search that is blind in one eye
        blind = Answers(**{f"-F {selftest.CONTROL}": Result(0, half)})
        assert good.work(blind) == "the search for traces doesn't find what is there, so it proves nothing"
    monkeypatch.setattr(selftest, "try_case", failing(7, "symptom passed", "repaired machine"))
    assert good.work(machine) == "it failed at step 7, repaired machine: symptom passed"


@pytest.fixture
def ports(monkeypatch, tmp_path):
    """Made up: 631 listens on this computer only, 6380 everywhere, 8080 on another address, 22 is only connected."""
    text = "  sl  local_address rem_address   st tx_queue\n" + "".join(
        f"   0: {address} 00000000:0000 {state} 00000000:00000000\n"
        for address, state in (("0100007F:0277", "0A"), ("00000000:18EC", "0A"), ("0101A8C0:1F90", "0A"), ("0100007F:0016", "01"))
    )
    monkeypatch.setattr(selftest, "PORTS", tmp_path / "tcp")
    (tmp_path / "tcp").write_text(text)
    return tmp_path / "tcp"


CLOSED = {"1.1.1.1/443": Result(1, "refused"), "getent": Result(2, ""), "10.0.2.2/$port": Result(0, "")}


def test_the_machine_must_be_closed_off(ports):
    closed = named("reaches neither")
    machine = Answers(**CLOSED)
    assert closed.work(machine) is None
    assert any("for port in 631 6380; do" in line for line in machine.ran)
    assert closed.work(Answers(**{**CLOSED, "10.0.2.2/$port": Result(0, "631\n")})) == "it reaches this computer, port 631"
    assert closed.work(Answers(**{**CLOSED, "1.1.1.1/443": Result(0, "")})) == "it reaches the internet"
    assert closed.work(Answers(**{**CLOSED, "getent": Result(0, "x")})) == "it finds addresses on the internet"
    # without a network card or a route, everything above would be closed too
    assert closed.work(Answers(**CLOSED, **{"ip route": Result(2, "no")})) == "it has no network, so this proves nothing"


def test_it_says_so_if_no_program_listens_here(ports):
    ports.write_text(ports.read_text().splitlines()[0] + "\n")
    assert named("reaches neither").work(Answers(**CLOSED)).startswith("no program on this computer listens on a port")


def test_the_words_of_the_checks():
    for check in selftest.CHECKS:
        assert re.fullmatch(r"[a-z][^\n]*[a-z]", check.name)
