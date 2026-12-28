"""The steps that prove a recipe: healthy, broken, repaired (Phase 4 design §6).

This module knows only "a machine that runs a line and can restart". It can't
start a program itself, so it can't run a recipe on the computer it runs on.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from data_engine.catalog import Case

LINE_SECONDS = 180
CASE_SECONDS = 900

# Without apt's and dpkg's logs: they would name the packages of the recipe, and so tell the AI where to look
INSTALL = (
    "DEBIAN_FRONTEND=noninteractive apt-get -o Dir::Log::History=/dev/null -o Dir::Log::Terminal=/dev/null"
    " -o Dir::Log::Planner=/dev/null -o DPkg::Options::=--log=/dev/null install -y --no-download"
)


@dataclass(frozen=True)
class Result:
    """What one line did."""

    code: int | None  # None: it did not finish
    output: str  # the end of what it printed
    note: str | None = None  # why it did not finish: `no answer after 180 seconds`


class MachineError(Exception):
    """The virtual machine itself failed: it never started, or did not come back."""


class Machine(Protocol):
    def run(self, line: str, seconds: float) -> Result:
        """Run one line as root in its own `bash -c`, for at most `seconds`."""

    def restart(self) -> None:
        """Really restart, and return when it is up again. Raises MachineError."""


@dataclass(frozen=True)
class Failure:
    """The first thing in a case that was not as the recipe promises."""

    step: int
    moment: str
    problem: str
    line: str | None = None  # None: no single line is to blame
    result: Result | None = None


class _Failed(Exception):
    def __init__(self, problem: str, line: str | None = None, result: Result | None = None) -> None:
        super().__init__(problem)
        self.problem, self.line, self.result = problem, line, result


def try_case(
    case: Case, machine: Machine, clock: Callable[[], float] = time.monotonic, line_seconds: float = LINE_SECONDS,
    on_step: Callable[[int, str], None] = lambda step, moment: None,
) -> Failure | None:
    """Follow the recipe on a fresh machine. None if everything is as the recipe promises.

    `on_step` is told about each step before it begins.
    """
    attempt = _Attempt(case, machine, clock, line_seconds)
    step, moment = 0, ""
    try:
        for step, (moment, action) in enumerate(attempt.steps(), start=1):
            on_step(step, moment)
            action()
    except _Failed as failed:
        return Failure(step, moment, failed.problem, failed.line, failed.result)
    except MachineError as error:
        return Failure(step, moment, f"the machine failed: {error}")
    return None


def bring_to(case: Case, machine: Machine, moment: str) -> Failure | None:
    """Do the recipe's parts up to `healthy`, `broken` or `repaired`, without the tests between them.

    For a person who looks around. Raises MachineError if there is no machine left to look at.
    """
    parts = ("packages", "setup", "inject", "fix", "restart")[: {"healthy": 2, "broken": 3, "repaired": 5}[moment]]
    attempt = _Attempt(case, machine, time.monotonic, LINE_SECONDS)
    for step, (name, action) in enumerate(attempt.steps(), start=1):
        if name in parts:
            try:
                action()
            except _Failed as failed:
                return Failure(step, name, failed.problem, failed.line, failed.result)
    return None


class _Attempt:
    def __init__(self, case: Case, machine: Machine, clock: Callable[[], float], line_seconds: float) -> None:
        self._case = case
        self._machine = machine
        self._clock = clock
        self._line_seconds = line_seconds
        self._start = clock()
        self._trap = not case.fix  # the catalog makes sure that exactly the traps have none

    def steps(self) -> list[tuple[str, Callable[[], None]]]:
        steps = [
            ("packages", self._install), ("setup", lambda: self._do("setup")), ("healthy machine", self._healthy),
            ("inject", lambda: self._do("inject")), ("broken machine", self._broken),
        ]
        if not self._trap:  # a trap has nothing to repair
            steps += [("fix", lambda: self._must_pass("fix", self._case.fix)), ("repaired machine", self._healthy)]
            if "fix" in self._case.restart:  # tested before it too: the restart alone may cure the fault
                steps += [("restart", self._machine.restart), ("restarted machine", self._healthy)]
        return steps

    def _install(self) -> None:
        if self._case.packages:
            self._must_pass("packages", (f"{INSTALL} {' '.join(self._case.packages)}",))

    def _do(self, part: str) -> None:
        self._must_pass(part, getattr(self._case, part))
        if part in self._case.restart:
            self._machine.restart()

    def _healthy(self) -> None:
        if not self._trap:  # the scene of a trap may be there from the start
            self._must_fail("symptom")
        self._must_pass("check", self._case.check)
        self._must_pass("keep", self._case.keep)

    def _broken(self) -> None:
        self._must_pass("symptom", self._case.symptom)
        if not self._trap:
            self._must_fail("check")
        self._must_pass("keep", self._case.keep)

    def _must_pass(self, name: str, lines: tuple[str, ...]) -> None:
        for number, line in enumerate(lines, start=1):
            result = self._run(name, number, line)
            if result.code != 0:
                raise _Failed(f"line {number} of {name} ended with {result.code}", line, result)

    def _must_fail(self, name: str) -> None:
        """At least one line of the list must end with something else than 0."""
        for number, line in enumerate(getattr(self._case, name), start=1):
            if self._run(name, number, line).code != 0:
                return
        raise _Failed(f"{name} passed, but it must fail here")

    def _run(self, name: str, number: int, line: str) -> Result:
        if self._clock() - self._start > CASE_SECONDS:
            raise _Failed(f"the case took longer than {CASE_SECONDS} seconds")
        result = self._machine.run(line, self._line_seconds)
        if result.code is None:  # also where a failure is wanted: nobody knows how it would have ended
            raise _Failed(f"line {number} of {name}: {result.note}", line, result)
        return result
