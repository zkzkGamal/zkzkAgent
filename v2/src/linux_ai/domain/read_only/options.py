"""Read a program's options exactly as GNU getopt does, and refuse any that isn't listed."""

from __future__ import annotations

import re
from dataclasses import dataclass


class Refused(Exception):
    """The command is not read-only. The message is the reason shown to the user and the model."""


@dataclass(frozen=True)
class Options:
    """The options one program may use."""

    short: str = ""  # letters without a value: -l, or joined: -la
    short_valued: str = ""  # letters with a value: -n 20 or -n20
    short_optional: str = ""  # letters that take the rest of their word, never the next word: -I or -Iseconds
    long: frozenset[str] = frozenset()  # --name
    long_valued: frozenset[str] = frozenset()  # --name=value or --name value
    long_optional: frozenset[str] = frozenset()  # --name or --name=value, never the next word
    negative: frozenset[str] = frozenset()  # options whose value may be a negative number or time: --since -10m
    maybe_number: frozenset[str] = frozenset()  # options without a value that a number may follow: -b -1


_NEGATIVE = re.compile(r"-[0-9][0-9a-z ]*")
_NUMBER = re.compile(r"[-+]?[0-9]+")


def read_options(
    words: tuple[str, ...], options: Options, program: str = "this program"
) -> tuple[tuple[tuple[str, str | None], ...], tuple[str, ...]]:
    """Split `words` into the options with their values, and the other words, as GNU getopt does.

    Raises Refused for an option that isn't listed exactly, a value in a word of
    its own that looks like an option, and `--`. In --name=-x and -n-5 the value
    can't be mistaken for an option, so those are fine.
    """
    found: list[tuple[str, str | None]] = []
    others: list[str] = []

    def next_word(name: str) -> str:
        if not waiting:
            raise Refused(f"{name} needs a value.")
        text = waiting.pop()
        if text.startswith("-") and not (name in options.negative and _NEGATIVE.fullmatch(text)):
            raise Refused(f"The value of {name} starts with '-', so it could be read as an option.")
        return text

    def number_after(name: str) -> str | None:
        follows = name in options.maybe_number and waiting and _NUMBER.fullmatch(waiting[-1])
        return waiting.pop() if follows else None

    def not_listed(name: str) -> Refused:
        return Refused(f"{name!r} is not one of {program}'s read-only options.")

    waiting = list(reversed(words))  # a stack: the next word is at the end
    while waiting:
        word = waiting.pop()
        if word == "--":
            raise Refused("'--' is not allowed: leave it out.")
        if word.startswith("--"):
            name, equals, text = word.partition("=")
            if equals and name in options.long_valued | options.long_optional:
                found.append((name, text))
            elif not equals and name in options.long | options.long_optional:
                found.append((name, number_after(name)))
            elif not equals and name in options.long_valued:
                found.append((name, next_word(name)))
            else:
                raise not_listed(name)
        elif word.startswith("-") and word != "-":
            for at, letter in enumerate(word[1:], start=2):
                name = "-" + letter
                rest = word[at:]
                if name in options.maybe_number and _NUMBER.fullmatch(rest):
                    found.append((name, rest))
                    break  # the rest of the word was the value
                elif letter in options.short:
                    found.append((name, None if rest else number_after(name)))
                elif letter in options.short_optional:
                    found.append((name, rest or None))
                    break
                elif letter in options.short_valued:
                    found.append((name, rest or next_word(name)))
                    break
                else:
                    raise not_listed(name)
        else:
            others.append(word)
    return tuple(found), tuple(others)
