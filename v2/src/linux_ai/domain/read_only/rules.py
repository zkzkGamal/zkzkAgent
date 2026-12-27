"""The kinds of rule a program can have."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from linux_ai.domain.read_only.options import Options, Refused, read_options
from linux_ai.domain.read_only.places import (
    full_path,
    goes_through_a_program,
    holds_device,
    holds_secret,
    is_device,
    is_secret,
)
from zkzk_shared.domain.command_policy import Paths

# Raises Refused if the program's words are not read-only.
Rule = Callable[[tuple[str, ...], Paths, str], None]
MOST_IN_A_FOLDER = 10_000  # a folder with more can't be looked through quickly


def _silent(word: str) -> Refused:
    return Refused(f"{word} did not answer in time: the disk may be a network disk that is gone.")


def check_contents(word: str, paths: Paths) -> str:
    """Refuse a file whose contents may not be shown; else its real path, links followed."""
    real = check_not_device(word, paths)
    if is_secret(real):
        raise Refused(f"{word} may hold a password or a private key.")
    return real


def check_not_device(word: str, paths: Paths) -> str:
    full_path(word)
    try:
        real = paths.real(word)
    except TimeoutError:
        raise _silent(word) from None
    if is_device(real):
        raise Refused(f"{word} is a device: reading it can hang or change the machine.")
    if goes_through_a_program(word) or goes_through_a_program(real):
        raise Refused(f"{word} goes through a running program: write the file's own path.")
    return real


def check_folder(word: str, real: str, paths: Paths) -> None:
    """Refuse a folder with a file below it whose contents may not be shown."""
    if holds_device(real) or holds_secret(real):
        raise Refused(f"{word} has secret or device files in it: name a smaller folder.")
    try:
        below = paths.below(real, MOST_IN_A_FOLDER)
    except TimeoutError:
        raise _silent(word) from None
    if below is None:
        raise Refused(f"{word} has more than {MOST_IN_A_FOLDER:,} files, too many to check: name a smaller folder.")
    for path in below:
        if is_secret(path) or is_device(path) or goes_through_a_program(path):
            raise Refused(f"{word} has a file in it that may not be shown, {path!r}: name a smaller folder.")


@dataclass(frozen=True)
class FileRule:
    """A program whose other words are file names."""

    options: Options
    reads: bool = False  # shows contents: no secret places, no devices
    opens: bool = False  # opens the file but shows no contents: no devices
    pattern_first: bool = False  # the first other word is a pattern, unless -e gave one
    recursive: frozenset[str] = frozenset()  # the options that go into subfolders
    folders: bool = False  # reads the files in a folder even without such an option
    count_first: bool = False  # the first word may be a number of lines: `tail -50 FILE`

    def __call__(self, words: tuple[str, ...], paths: Paths, program: str) -> None:
        if self.count_first and words and re.fullmatch(r"-[0-9]+", words[0]):
            words = words[1:]
        found, others = read_options(words, self.options, program)
        given = {name for name, _ in found}
        if self.pattern_first and not given & {"-e", "--regexp"}:
            others = others[1:]
        recursive = bool(given & self.recursive)
        for word in others or ((".",) if recursive else ()):  # `grep -r x` alone searches this folder
            if not (self.reads or self.opens):
                full_path(word)
                continue
            real = check_contents(word, paths) if self.reads else check_not_device(word, paths)
            if self.reads and (recursive or self.folders):
                check_folder(word, real, paths)
            elif recursive and holds_device(real):
                raise Refused(f"{word} has device files in it: name a smaller folder.")


@dataclass(frozen=True)
class WordRule:
    """A program whose other words are names, such as units, packages or users, not files it shows."""

    options: Options = Options()
    needs: frozenset[str] = frozenset()  # it only reads with one of these options: `swapon --show`
    commands: frozenset[str] = frozenset()  # the first other word must be one of these: `systemctl status`
    bare: bool = False  # may also run without a command
    never_alone: frozenset[str] = frozenset()  # the commands that need a further word: `systemctl show nginx`
    words: str = ""  # the pattern every further word must match; empty: no further words
    most: int | None = None  # how many further words at most

    def __call__(self, words: tuple[str, ...], paths: Paths, program: str) -> None:
        found, others = read_options(words, self.options, program)
        if self.needs and not self.needs & {name for name, _ in found}:
            raise Refused(f"{program} is only read-only with {' or '.join(sorted(self.needs))}.")
        if self.commands and others:
            if others[0] not in self.commands:
                raise Refused(f"'{program} {others[0]}' is not on the read-only list.")
            if others[0] in self.never_alone and len(others) == 1:
                raise Refused(f"'{program} {others[0]}' needs a name: alone it can show passwords.")
            others = others[1:]
        elif self.commands and not self.bare:
            raise Refused(f"{program} needs one of its read-only commands: {', '.join(sorted(self.commands))}.")
        for at, word in enumerate(others, start=1):
            if not re.fullmatch(self.words, word) or (self.most is not None and at > self.most):
                raise Refused(f"{program} can't be read-only with {word!r} here.")


def only(*forms: str) -> Rule:
    """A program that may run only in exactly these forms, such as `configtest`. "" is the program alone."""
    allowed = [tuple(form.split()) for form in forms]

    def rule(words: tuple[str, ...], paths: Paths, program: str) -> None:
        if words not in allowed:
            shown = ", ".join(repr(f"{program} {form}".strip()) for form in forms)
            raise Refused(f"{program} is only read-only as {shown}.")

    return rule


def names(text: str) -> frozenset[str]:
    """The option names in `text`, separated by spaces."""
    return frozenset(text.split())
