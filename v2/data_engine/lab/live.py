"""Shows a run line by line while it happens: `lab try --live`."""

from __future__ import annotations

import sys
import time

from data_engine.lab.case import Machine, Result
from linux_ai.domain.shorten import safe

MOST_LINES = 10  # of one line's output; the report shows more of a line that failed
TITLE, GOOD, BAD, DIM = "1;36", "32", "31", "2"


def say(text: str, color: str = "") -> None:
    """Print at once, in color if a person sees it."""
    print(f"\x1b[{color}m{text}\x1b[0m" if color and sys.stdout.isatty() else text, flush=True)


class Live:
    """A machine that shows each line before it runs, and what it did right after."""

    def __init__(self, machine: Machine) -> None:
        self._machine = machine

    def step(self, number: int, moment: str) -> None:
        say(f"  step {number}, {moment}", TITLE)

    def run(self, line: str, seconds: float) -> Result:
        say(f"    $ {safe(line)}")
        start = time.monotonic()
        result = self._machine.run(line, seconds)
        printed = safe(result.output).rstrip("\n").split("\n") if result.output.strip() else []
        if len(printed) > MOST_LINES:
            say(f"        ... {len(printed) - MOST_LINES} earlier lines", DIM)
        for row in printed[-MOST_LINES:]:
            say(f"        {row}", DIM)
        ended = result.note if result.code is None else f"exit code {result.code}"
        say(f"      -> {ended}, {time.monotonic() - start:.1f} s", DIM)
        return result

    def restart(self) -> None:
        say("    restarting the machine ...")
        self._machine.restart()
