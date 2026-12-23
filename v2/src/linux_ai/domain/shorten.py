"""Shorten command output so a small model on a weak CPU can read it (Phase 3 design §5 and §7).

First the text is made safe to show, then it is shortened by its kind, then it is
cut to its limit. Limits are in characters: about 2 of them make one token.
Pure: no I/O.
"""

from __future__ import annotations

import enum
import re
from collections.abc import Sequence

from linux_ai.domain.reply import has_hidden

FIRST_LOOK_CHARS = 2_000  # all collectors together, before the model's first turn
STEP_CHARS = 1_000  # everything one step shows: 1 to 3 commands or collectors
SMALLEST_CUT = 60  # below this there is no room for the text around the marker


class Kind(enum.Enum):
    LOG = "log"  # many lines that say the same: repeats are grouped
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


def group_repeats(text: str) -> str:
    """Join the lines that differ only in their numbers, in the order they first appeared."""
    groups: dict[str, list[str]] = {}  # the line without its numbers -> [first line, last line]
    counts: dict[str, int] = {}
    for line in text.split("\n"):
        if not line.strip():
            continue
        time = _TIME.match(line)
        same = _NUMBER.sub("N", line[time.end():] if time else line)
        groups.setdefault(same, [line, line])[1] = line
        counts[same] = counts.get(same, 0) + 1
    return "\n".join(_group(first, last, counts[same]) for same, (first, last) in groups.items())


def _group(first: str, last: str, count: int) -> str:
    if count == 1:
        return first
    start, end = _TIME.match(first), _TIME.match(last)
    if not start or not end:
        return f"{first} ({count} times)"
    when = end[2] if start[1] == end[1] else f"{end[1]} {end[2]}"
    return f"{first} ({count} times, last {when})"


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
        return group_repeats(text)
    return squeeze(text) if kind is Kind.TABLE else text


def shorten(text: str, kind: Kind, limit: int) -> str:
    """`text` made safe to show, shortened by its kind, and at most `limit` characters long."""
    return cut(tidy(text, kind), limit)
