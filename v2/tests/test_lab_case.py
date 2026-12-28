"""The steps that prove a recipe (Phase 4 design §6), with a pretend machine. No VM is started and no recipe is run."""

import dataclasses

import pytest

from data_engine.catalog import Case
from data_engine.lab.case import Failure, MachineError, Result, bring_to, try_case
from pretend_machine import INSTALL, PretendMachine

GOOD = Case(
    id="site-gone", number=1, group="train", report=("The site is gone.",), vm="base", packages=("nginx", "curl"), restart=(),
    setup=("set site", "set data"), inject=("unset site",), symptom=("not site",), fix=("set site",), check=("is site",),
    keep=("is data",),
)
TESTS = ["not site", "is site", "is data"]


def run(machine=None, **changes):
    machine = machine or PretendMachine()
    return try_case(dataclasses.replace(GOOD, **changes), machine, clock=lambda: machine.now)


def test_a_good_recipe_passes():
    machine = PretendMachine()
    assert run(machine) is None
    assert machine.ran == [
        INSTALL + "nginx curl", "set site", "set data", *TESTS, "unset site", *TESTS, "set site", *TESTS,
    ]


def test_the_limit_of_a_line_can_be_shorter():
    limits = set()

    class Machine(PretendMachine):
        def run(self, line, seconds):
            limits.add(seconds)
            return super().run(line, 180)

    assert try_case(GOOD, Machine(), line_seconds=5) is None
    assert limits == {5}


def test_the_install_leaves_no_log():
    """The log would name every package of the recipe, and so tell the AI where to look."""
    machine = PretendMachine()
    run(machine)
    install = machine.ran[0]
    for log in ("Dir::Log::History", "Dir::Log::Terminal", "Dir::Log::Planner", "DPkg::Options::=--log"):
        assert f" -o {log}=/dev/null " in install
    assert install.endswith(" install -y --no-download nginx curl")


def test_a_recipe_without_packages_installs_nothing():
    machine = PretendMachine()
    assert run(machine, packages=()) is None
    assert machine.ran[0] == "set site"


WRONG = [  # (what is wrong, step, moment, problem)
    ({"packages": ("nowhere",)}, 1, "packages", "line 1 of packages ended with 100"),
    ({"setup": ("set site", "set data", "end 2")}, 2, "setup", "line 3 of setup ended with 2"),
    ({"symptom": ("is data",)}, 3, "healthy machine", "symptom passed, but it must fail here"),
    ({"check": ("is site", "is nothing")}, 3, "healthy machine", "line 2 of check ended with 1"),
    ({"keep": ("is nothing",)}, 3, "healthy machine", "line 1 of keep ended with 1"),
    ({"inject": ("unset site", "end 1")}, 4, "inject", "line 2 of inject ended with 1"),
    ({"inject": ("set other",)}, 5, "broken machine", "line 1 of symptom ended with 1"),
    ({"check": ("is data",)}, 5, "broken machine", "check passed, but it must fail here"),
    ({"inject": ("unset site", "unset data")}, 5, "broken machine", "line 1 of keep ended with 1"),
    ({"fix": ("set site", "end 3")}, 6, "fix", "line 2 of fix ended with 3"),
    ({"fix": ("set other",)}, 7, "repaired machine", "symptom passed, but it must fail here"),
    ({"fix": ("set site", "unset data")}, 7, "repaired machine", "line 1 of keep ended with 1"),
]


@pytest.mark.parametrize("changes, step, moment, problem", WRONG)
def test_each_way_to_be_wrong(changes, step, moment, problem):
    failure = run(**changes)
    assert (failure.step, failure.moment, failure.problem) == (step, moment, problem)


def test_a_failure_shows_the_line_and_what_it_printed():
    assert run(fix=("set site", "end 3")) == Failure(
        6, "fix", "line 2 of fix ended with 3", "end 3", Result(3, "went wrong\n")
    )
    failure = run(symptom=("is data",))
    assert (failure.line, failure.result) == (None, None)  # no single line is to blame


@pytest.mark.parametrize("moment, ran", [
    ("healthy", ["set site", "set data", "RESTART"]),
    ("broken", ["set site", "set data", "RESTART", "unset site"]),
    ("repaired", ["set site", "set data", "RESTART", "unset site", "set site", "RESTART"]),
])
def test_open_stops_at_the_right_moment(moment, ran):
    machine = PretendMachine()
    case = dataclasses.replace(GOOD, restart=("setup", "fix"))
    assert bring_to(case, machine, moment) is None
    assert machine.ran == [INSTALL + "nginx curl", *ran]  # without the tests: a person wants to look, not to prove


def test_open_shows_what_went_wrong_on_the_way():
    machine = PretendMachine()
    failure = bring_to(dataclasses.replace(GOOD, setup=("set site", "end 2")), machine, "broken")
    assert (failure.step, failure.moment, failure.line) == (2, "setup", "end 2")
    assert "unset site" not in machine.ran
    with pytest.raises(MachineError, match="did not come back"):  # no machine, so there is nothing to look at
        bring_to(dataclasses.replace(GOOD, restart=("setup",)), PretendMachine(comes_back=False), "broken")


def test_a_failing_list_needs_only_one_failing_line():
    assert run(check=("is data", "is site")) is None  # broken: the first line still passes, the second doesn't


def test_restarts_come_after_their_part():
    machine = PretendMachine()
    assert run(machine, restart=("fix", "setup", "inject")) is None  # in any order
    assert machine.ran == [
        INSTALL + "nginx curl", "set site", "set data", "RESTART", *TESTS, "unset site", "RESTART", *TESTS,
        "set site", *TESTS, "RESTART", *TESTS,
    ]


def test_a_fault_that_only_the_restart_cures():
    """Then the fix did nothing, so the machine is tested before the restart too."""
    changes = {"inject": ("set temporary cover",), "symptom": ("is temporary cover",), "check": ("not temporary cover",)}
    failure = run(**changes, fix=("end 0",), restart=("setup", "fix"))
    assert (failure.step, failure.moment, failure.problem) == (
        7, "repaired machine", "symptom passed, but it must fail here"
    )
    assert run(**changes, fix=("unset temporary cover",), restart=("setup", "fix")) is None


def test_a_fix_that_does_not_survive_a_restart():
    changes = {"symptom": ("not site", "not temporary site"), "check": ("is data", "not broken"), "inject": ("unset site", "set broken")}
    changes["fix"] = ("set temporary site", "unset broken")
    assert run(**changes) is None  # without a restart nobody would notice
    failure = run(**changes, restart=("setup", "fix"))
    assert (failure.step, failure.moment, failure.problem) == (
        9, "restarted machine", "symptom passed, but it must fail here"
    )


def test_a_fault_that_shows_only_after_a_restart():
    changes = {
        "setup": ("set site", "set data", "set temporary running"), "inject": ("unset site",),
        "symptom": ("not site", "not temporary running"), "fix": ("set site", "set temporary running"),
    }
    assert run(**changes).step == 5
    assert run(**changes, restart=("inject",)) is None


TRAP = {"inject": ("set noise",), "symptom": ("is noise",), "fix": (), "check": ()}


def test_a_trap_ends_at_the_broken_machine():
    machine = PretendMachine()
    assert run(machine, **TRAP) is None
    assert machine.ran == [INSTALL + "nginx curl", "set site", "set data", "is data", "set noise", "is noise", "is data"]


def test_the_symptom_of_a_trap():
    assert run(**{**TRAP, "symptom": ("is data",)}) is None  # it may already pass on the healthy machine
    failure = run(**{**TRAP, "symptom": ("is silence",)})
    assert (failure.step, failure.problem) == (5, "line 1 of symptom ended with 1")
    assert run(**{**TRAP, "symptom": (), "inject": ()}) is None  # a trap on a machine with nothing wrong


def test_a_trap_must_keep_what_it_has():
    assert run(**{**TRAP, "keep": ("is data", "not noise")}).step == 5


@pytest.mark.parametrize("changes, step, name", [
    ({"setup": ("set site", "set data", "hang")}, 2, "setup"), ({"keep": ("hang",)}, 3, "keep"),
    ({"symptom": ("hang",)}, 3, "symptom"),  # not "it failed, as it should": nobody knows
])
def test_a_line_without_an_answer(changes, step, name):
    failure = run(**changes)
    number = len(changes[name])
    assert (failure.step, failure.problem) == (step, f"line {number} of {name}: no answer after 180 seconds")
    assert failure.result.output == "so far"


def test_a_machine_that_fails():
    failure = run(PretendMachine(comes_back=False), restart=("setup",))
    assert failure == Failure(2, "setup", "the machine failed: it did not come back after a restart")
    failure = run(PretendMachine(comes_back=False), restart=("fix",))
    assert failure == Failure(8, "restart", "the machine failed: it did not come back after a restart")


def test_a_case_that_takes_too_long():
    failure = run(PretendMachine(seconds_per_line=100))  # the 10th line ends after 1,000 seconds
    assert failure == Failure(6, "fix", "the case took longer than 900 seconds")
