"""Shorten command output so a small model on a weak CPU can read it (Phase 3 design §5 and §7).

First the text is made safe to show, then it is shortened by its kind, then it is
cut to its limit. Limits are in characters: about 2 of them make one token.
Pure: no I/O.
"""

from __future__ import annotations

import enum
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import cached_property
from itertools import islice

from linux_ai.domain.reply import has_hidden

FIRST_LOOK_CHARS = 2_000  # all collectors together, before the model's first turn
STEP_CHARS = 1_000  # everything one step shows: 1 to 3 commands or collectors
SMALLEST_CUT = 60  # below this there is no room for the text around the marker


class Kind(enum.Enum):
    LOG = "log"  # many lines that say the same: repeats are grouped, stack traces folded
    TABLE = "table"  # columns aligned with spaces, and every space costs tokens
    EXACT = "exact"  # a file, or anything unknown: the model may need the exact text to repair it


_LOG_READERS = frozenset({"cat", "head", "tail", "grep"})
_TABLES = frozenset({
    "df", "free", "ps", "top", "ss", "ip", "lsblk", "findmnt", "swapon", "lsof", "lvs", "vgs", "pvs", "uptime", "lsmod",
})


def kind_of(argv: tuple[str, ...]) -> Kind:
    """The kind of output a command gives, from its words and never from a guess about the text."""
    program, *words = argv
    if program == "journalctl":
        if {"--list-boots", "--list-invocations"} & set(words):
            return Kind.TABLE  # these lines differ only in numbers, and each one matters
        if any(word.startswith(("-F", "-N", "--field", "--disk-usage", "--header")) for word in words):
            return Kind.EXACT
        return Kind.LOG
    if program in _LOG_READERS and any(word.startswith("/var/log/") for word in words):
        return Kind.LOG
    if program == "systemctl":
        return Kind.EXACT if {"cat", "show"} & set(words) else Kind.TABLE
    return Kind.TABLE if program in _TABLES else Kind.EXACT


def safe(text: str) -> str:
    """Show control and hidden characters as visible escapes, so a log can't repaint the user's terminal."""
    text = text.replace("\r\n", "\n")
    return "".join(_escape(char) if _needs_escape(char) else char for char in text)


def _needs_escape(char: str) -> bool:
    # \u2028 and \u2029 are line breaks to some programs, but not hidden by category
    return char not in "\n\t" and (char in "\u2028\u2029" or has_hidden(char))


def _escape(char: str) -> str:
    code = ord(char)
    return f"\\x{code:02x}" if code < 0x100 else f"\\u{code:04x}" if code < 0x10000 else f"\\U{code:08x}"


# The time at the start of a log line: `Dec 17 10:00:01`, `2026-12-17T10:00:01.12+02:00`, `2026/12/17 10:00:01`
_TIME = re.compile(r"([A-Z][a-z]{2} [ 0-9][0-9]|[0-9]{4}[-/][0-9]{2}[-/][0-9]{2})[T ]([0-9]{2}:[0-9]{2}:[0-9]{2})\S*")
# Numbers, addresses such as 0xffff8a, and ids such as 3fa94b2c
_NUMBER = re.compile(r"0x[0-9a-fA-F]+|\b(?=[a-f]*[0-9])[0-9a-f]{8,}\b|[0-9]+")


# What a joined line names besides its first line: devices, files and services (sda2, eth1, php8.2-fpm.service),
# IP addresses and USB ports. Not plain numbers, sizes and ids, which differ in every line and say little.
# A program can write any line, so none of these patterns may become slow on a long word.
_WORD = re.compile(r"[\w.:@/+-]+")
_NAME = re.compile(
    r"[A-Za-z_/].*"
    r"|[0-9]{1,3}(\.[0-9]{1,3}){3}([:/][0-9]+)?"
    r"|[0-9]{1,2}-[0-9]{1,2}(\.[0-9]{1,2})*"
    r"|(?=.{1,40}::|([0-9a-fA-F]{1,4}:){7})[0-9][0-9a-fA-F:.]{2,45}(/[0-9]{1,3})?"  # 2001:db8::1, not 10:00:01
)
_ID = re.compile(r"(?<![0-9a-f])(?=[a-f]*[0-9])[0-9a-f]{8,}")
_ONLY_ID = re.compile(r"[0-9a-f-]+")
_MOST_NAMES = 3
_LONGEST_NAME = 40


@dataclass
class _Repeats:
    """The lines that differ only in their numbers."""

    first: str
    last: str
    count: int = 0
    others: dict[str, None] = field(default_factory=dict)  # the names that the first line doesn't have, in order

    def add(self, line: str, said: str) -> None:
        self.last = line
        self.count += 1
        if said != self._first_said:
            self.others.update((name, None) for name in _names(said) if name not in self._first_names)

    @cached_property
    def _first_said(self) -> str:
        return _said(self.first)

    @cached_property
    def _first_names(self) -> set[str]:
        return set(_names(self._first_said))

    def text(self) -> str:
        if self.count == 1:
            return self.first
        about = [f"{self.count} times"]
        start, end = _TIME.match(self.first), _TIME.match(self.last)
        if start and end:
            about.append(f"last {end[2]}" if start[1] == end[1] else f"last {end[1]} {end[2]}")
        if self.others:
            about.append(f"also {self._others()}")
        return f"{self.first} ({', '.join(about)})"

    def _others(self) -> str:
        short = (name for name in self.others if len(name) <= _LONGEST_NAME and not _ID.search(name))
        shown = list(islice(short, _MOST_NAMES))
        more = len(self.others) - len(shown)
        return " and ".join(part for part in (", ".join(shown), f"{more} more" if more else "") if part)


def group_repeats(text: str) -> str:
    """Join the lines that differ only in their numbers, in the order they first appeared."""
    groups: dict[str, _Repeats] = {}  # the line without its numbers -> the lines
    for line in text.split("\n"):
        if not line.strip():
            continue
        said = _said(line)
        groups.setdefault(_NUMBER.sub("N", said), _Repeats(line, line)).add(line, said)
    return "\n".join(group.text() for group in groups.values())


def _said(line: str) -> str:
    """The line without the time at its start."""
    time = _TIME.match(line)
    return line[time.end():] if time else line


def _names(said: str) -> list[str]:
    words = (word.rstrip(".:-") for word in _WORD.findall(said))
    return [word for word in words if _NAME.fullmatch(word) and not (_ONLY_ID.fullmatch(word) and _ID.search(word))]


# A line of the kernel, in the journal or in /var/log/kern.log: the time, perhaps the machine, perhaps its own clock
_KERNEL = re.compile(rf"{_TIME.pattern}(?: \S+)? kernel: (?:\[[ 0-9.]+\] )?")
_TRACE_START = re.compile(r"\s*Call [Tt]race:")
_TRACE_END = re.compile(r"\s*</TASK>")
_TRACE_LINE = re.compile(
    r"\s*(\? )?\S+\+0x[0-9a-f]+/0x[0-9a-f]+( \[[^]]*\])*\s*"  # a function: ` ? do_idle+0x269/0x2a0 [module]`
    r"|\s*</?[A-Z]+>\s*"  # <TASK>, </IRQ>
    r"|(RIP|Code|RSP|RAX|RDX|RBP|R10|R13): .*"  # the registers of the program that called the kernel
)
_LONGEST_TRACE = 200


def fold_traces(text: str) -> str:
    """Show each stack trace of the kernel as one line. It is for kernel developers, and one can be 30 lines long.

    Only lines that look like a part of the trace are left out: other lines can stand between them.
    """
    lines = text.split("\n")
    said = [line[found.end():] if (found := _KERNEL.match(line)) else None for line in lines]
    hidden: set[int] = set()
    kept = []
    for at, line in enumerate(lines):
        if said[at] is not None and _TRACE_START.match(said[at]):
            trace = _trace(said, at)
            hidden.update(trace)
            before = line[: len(line) - len(said[at])]
            kept.append(f"{before}(stack trace, {len(trace)} line{'' if len(trace) == 1 else 's'} not shown)")
        elif at not in hidden:
            kept.append(line)
    return "\n".join(kept)


def _trace(said: Sequence[str | None], start: int) -> list[int]:
    """Where the lines of the trace are that starts at `start`."""
    until_break = until_end = [start]
    broken = False
    for at in range(start + 1, min(start + _LONGEST_TRACE, len(said))):
        line = said[at]
        if line is None:  # another program's
            continue
        if _TRACE_START.match(line):
            break
        if not _TRACE_LINE.fullmatch(line):
            broken = True
            continue
        until_end = [*until_end, at]
        if not broken:
            until_break = until_end
        if _TRACE_END.match(line):
            return until_end
    return until_break  # it has no end, so what comes after a break may belong to something else


def squeeze(text: str) -> str:
    """Turn the runs of spaces that align a table into single spaces."""
    lines = (" ".join(line.split()) for line in text.split("\n"))
    return "\n".join(line for line in lines if line)


def cut(text: str, limit: int) -> str:
    """At most `limit` characters: the start and the end, with a marker for what is missing."""
    if len(text) <= limit:
        return text
    if limit < SMALLEST_CUT:
        raise ValueError(f"a text can't be cut to less than {SMALLEST_CUT} characters")
    lines = text.split("\n")
    room = limit - len(_marker(len(lines), "line")) - 1  # each kept line also costs its line break
    used = start = 0
    end = len(lines)
    while start < end and used + len(lines[start]) + 1 <= room // 2:
        used += len(lines[start]) + 1
        start += 1
    while end > start and used + len(lines[end - 1]) + 1 <= room:
        end -= 1
        used += len(lines[end]) + 1
    while start < end and used + len(lines[start]) + 1 <= room:
        used += len(lines[start]) + 1
        start += 1
    if start == 0 or end == len(lines):  # the first or the last line is too long to keep whole
        return _cut_inside(text, limit)
    return "\n".join([*lines[:start], _marker(end - start, "line"), *lines[end:]])


def _cut_inside(text: str, limit: int) -> str:
    kept = limit - len(_marker(len(text), "character")) - 2
    head, tail = kept - kept // 2, kept // 2
    return f"{text[:head]}{_marker(len(text) - kept, 'character')} \u2026{text[len(text) - tail:]}"


def _marker(count: int, what: str) -> str:
    return f"\u2026 (cut {count} {what}{'' if count == 1 else 's'} here)"


def shares(limit: int, sizes: Sequence[int]) -> tuple[int, ...]:
    """Share `limit` fairly: a part that needs less than its share leaves the rest to the others."""
    given = [0] * len(sizes)
    left = limit
    smallest_first = sorted(range(len(sizes)), key=lambda at: sizes[at])
    for done, at in enumerate(smallest_first):
        given[at] = min(sizes[at], left // (len(sizes) - done))
        left -= given[at]
    return tuple(given)


def tidy(text: str, kind: Kind) -> str:
    """`text` made safe to show and shortened by its kind, but not cut."""
    text = safe(text).rstrip("\n")
    if kind is Kind.LOG:
        return group_repeats(fold_traces(text))
    return squeeze(text) if kind is Kind.TABLE else text


def shorten(text: str, kind: Kind, limit: int) -> str:
    """`text` made safe to show, shortened by its kind, and at most `limit` characters long."""
    return cut(tidy(text, kind), limit)
