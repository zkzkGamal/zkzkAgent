"""What came out of running one command. Pure: no I/O."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Ran:
    exit_code: int | None  # None: it did not finish, and `note` says why
    output: str  # normal output and errors together, in the order they came
    note: str | None = None  # `not installed`, `no answer after 10 seconds`, …
