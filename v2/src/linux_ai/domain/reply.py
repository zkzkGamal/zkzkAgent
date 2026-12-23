"""The model's reply: one strict JSON object per turn, and its shape check.

Phase 1 design §7 and §10. parse_reply checks the shape only. Which tier a
command is in comes from the command policy (tiers.py), never from the model.
Pure: no I/O.
"""

import enum
import json
import unicodedata
from dataclasses import dataclass, fields
from types import MappingProxyType
from typing import Any, Mapping, Union


class Step(enum.Enum):
    OBSERVE = "observe"
    HYPOTHESIZE = "hypothesize"
    PROBE = "probe"
    FIX = "fix"
    VERIFY = "verify"
    ROLLBACK = "rollback"
    ASK = "ask"
    DONE = "done"


# What the model may ask the runtime to collect (Phase 3 design §6).
COLLECTORS: tuple[str, ...] = (
    "system", "errors", "failed_units", "kernel", "disk", "memory", "processes", "network",
)

# Limits, in characters, and the size of every list.
WHY_MAX = 200
CAUSE_MAX = 150
CMD_MAX = 300
QUESTION_MAX = 200
SUMMARY_MAX = 800
LIST_MAX = 3


@dataclass(frozen=True)
class Observe:
    why: str
    collectors: tuple[str, ...]


@dataclass(frozen=True)
class Hypothesize:
    why: str
    causes: tuple[str, ...]


@dataclass(frozen=True)
class Probe:
    why: str
    cmds: tuple[str, ...]


@dataclass(frozen=True)
class Fix:
    why: str
    cmd: str


@dataclass(frozen=True)
class Verify:
    why: str
    cmds: tuple[str, ...]


@dataclass(frozen=True)
class Rollback:
    why: str


@dataclass(frozen=True)
class Ask:
    why: str
    question: str


@dataclass(frozen=True)
class Done:
    fixed: bool
    summary: str


Decision = Union[Observe, Hypothesize, Probe, Fix, Verify, Rollback, Ask, Done]

STEP_TYPES: Mapping[Step, type] = MappingProxyType({
    Step.OBSERVE: Observe,
    Step.HYPOTHESIZE: Hypothesize,
    Step.PROBE: Probe,
    Step.FIX: Fix,
    Step.VERIFY: Verify,
    Step.ROLLBACK: Rollback,
    Step.ASK: Ask,
    Step.DONE: Done,
})


class ReplyError(ValueError):
    """A bad reply. Its message is the one sentence sent back to the model."""


# The length limit of each text field, and of each item of each list field.
# Collectors have no length limit: each must be one of COLLECTORS.
_TEXT_LIMITS = {"why": WHY_MAX, "cmd": CMD_MAX, "question": QUESTION_MAX, "summary": SUMMARY_MAX}
_ITEM_LIMITS = {"causes": CAUSE_MAX, "cmds": CMD_MAX, "collectors": None}

# Control (Cc), format (Cf: bidi controls, zero-width, tag characters) and
# lone surrogates (Cs): the text the user reads must be the text that runs.
_HIDDEN = frozenset({"Cc", "Cf", "Cs"})
# The characters of CLAUDE.md §10 that Unicode has not assigned, so they have none of those categories.
_HIDDEN_UNASSIGNED = frozenset(map(chr, (0x2065, 0xE0000, *range(0xE0002, 0xE0020))))

_STEP_NAMES = frozenset(step.value for step in Step)


def has_hidden(text: str) -> bool:
    """True if `text` has a hidden or control character, line breaks and tabs included."""
    return any(unicodedata.category(char) in _HIDDEN or char in _HIDDEN_UNASSIGNED for char in text)


def parse_reply(text: str) -> Decision:
    """Turn the model's reply into a Decision, or raise ReplyError."""
    reply = _load(text)
    if "step" not in reply:
        raise ReplyError("missing field: step")
    step = reply["step"]
    if not isinstance(step, str) or step not in _STEP_NAMES:
        raise ReplyError(f"unknown step: {step}")
    kind = STEP_TYPES[Step(step)]
    names = [field.name for field in fields(kind)]
    for name in names:
        if name not in reply:
            raise ReplyError(f"missing field: {name}")
    for key in reply:
        if key != "step" and key not in names:
            raise ReplyError(f"unexpected field: {key}")
    return kind(*(_field(name, reply[name]) for name in names))


def _load(text: str) -> dict:
    """Exactly one JSON object and nothing else; no key twice."""
    repeated: list[str] = []

    def pairs(items: list[tuple[str, Any]]) -> dict:
        obj: dict = {}
        for key, value in items:
            if key in obj:
                repeated.append(key)
            obj[key] = value
        return obj

    try:
        reply = json.loads(text, object_pairs_hook=pairs)
    except (ValueError, RecursionError):  # also a number of over 4300 digits, or extreme nesting
        raise ReplyError("not valid JSON") from None
    if repeated:
        raise ReplyError(f"duplicate key: {repeated[0]}")
    if not isinstance(reply, dict):
        raise ReplyError("the reply must be a JSON object")
    return reply


def _field(name: str, value: Any) -> Any:
    if name == "fixed":
        if type(value) is not bool:  # 1 and 0 are not true and false
            raise ReplyError("fixed must be true or false")
        return value
    if name in _TEXT_LIMITS:
        return _text(name, value, _TEXT_LIMITS[name])
    return _list(name, value, _ITEM_LIMITS[name])


def _text(name: str, value: Any, limit: Union[int, None]) -> str:
    if not isinstance(value, str):
        raise ReplyError(f"{name} must be a string")
    if not value.strip():
        raise ReplyError(f"{name} must not be empty")
    if limit is not None and len(value) > limit:
        raise ReplyError(f"{name} is longer than {limit} characters")
    if has_hidden(value):
        raise ReplyError(f"{name} contains a hidden or control character")
    return value


def _list(name: str, value: Any, item_limit: Union[int, None]) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ReplyError(f"{name} must be a list")
    if not 1 <= len(value) <= LIST_MAX:
        raise ReplyError(f"{name} must have 1 to {LIST_MAX} items")
    items = tuple(_text(f"{name}[{i}]", item, item_limit) for i, item in enumerate(value))
    if len(set(items)) < len(items):
        raise ReplyError(f"{name} has a repeated item")
    if name == "collectors":
        for item in items:
            if item not in COLLECTORS:
                raise ReplyError(f"unknown collector: {item}")
    return items
