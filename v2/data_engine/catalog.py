"""The fault catalog: the list of fault types and the fault files, read and checked (Phase 2 design §6).

Nothing here runs anything. The catalog's commands break machines, so this
module only reads text, checks it and returns plain data.
"""

import json
import re
import shlex
from dataclasses import dataclass, fields
from types import MappingProxyType
from typing import Any, Mapping

from linux_ai.domain.reply import ReplyError, has_hidden, parse_reply

# Category id: (fault types, how many of them only the benchmark uses). Design §5.
CATEGORIES: Mapping[str, tuple[int, int]] = MappingProxyType({
    "disk": (12, 4),
    "network": (12, 4),
    "hardware": (12, 3),
    "packages": (11, 3),
    "services": (11, 3),
    "access": (11, 3),
    "startup": (7, 2),
    "web": (7, 2),
    "resources": (7, 2),
    "ssh": (5, 2),
    "time": (5, 2),
})
SEED = 20261217  # of the split's draw, fixed in the plan before anyone saw a draw
TRAPS = 10
BENCHMARK_TRAPS = 4

_WORDS = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
_CHOICES = {
    "category": tuple(CATEGORIES),
    "kind": ("fault", "trap"),
    "split": ("train", "benchmark"),
    "status": ("planned", "written", "tested"),
}

# How many variants a fault file has. The last of a training type's 9 is never
# trained on: it is for the familiar score.
VARIANTS: Mapping[str, tuple[int, ...]] = MappingProxyType({"train": (9,), "benchmark": (3, 4)})
_VMS = ("base", "desktop")
_RESTARTS = ("setup", "inject", "fix")  # the parts that a real restart may follow (Phase 4 design §6)
_COMMANDS = ("setup", "inject", "symptom", "fix", "check", "keep")
_LISTS = ("report", "packages", *_COMMANDS)
_SLOT = re.compile(r"\{\{([a-z][a-z0-9_]*)\}\}")
_VALUE = re.compile(r"[A-Za-z0-9._/@:][A-Za-z0-9._/@:-]*")  # can't add a command or turn into an option


class CatalogError(ValueError):
    """A mistake in the catalog. The message says where it is and what is wrong."""


@dataclass(frozen=True)
class FaultType:
    """One entry of the list. `family` joins near-twins, which stay on one side of the split."""

    id: str
    title: str
    category: str
    family: str
    kind: str
    split: str
    status: str


@dataclass(frozen=True)
class Fault:
    """One fault file: how to break a machine, see the problem, fix it and prove it. Its {{slots}} are empty."""

    id: str
    report: tuple[str, ...]
    vm: str
    packages: tuple[str, ...]
    restart: tuple[str, ...]
    setup: tuple[str, ...]
    inject: tuple[str, ...]
    symptom: tuple[str, ...]
    fix: tuple[str, ...]
    check: tuple[str, ...]
    keep: tuple[str, ...]
    variants: tuple[Mapping[str, str], ...]


@dataclass(frozen=True)
class Case:
    """One variant of a fault, every slot filled. `group` is train, familiar or benchmark."""

    id: str
    number: int
    group: str
    report: tuple[str, ...]
    vm: str
    packages: tuple[str, ...]
    restart: tuple[str, ...]
    setup: tuple[str, ...]
    inject: tuple[str, ...]
    symptom: tuple[str, ...]
    fix: tuple[str, ...]
    check: tuple[str, ...]
    keep: tuple[str, ...]


def parse_catalog(text: str) -> tuple[FaultType, ...]:
    """The fault types in catalog.json, in order, or CatalogError at the first mistake."""
    catalog = _load(text)
    if not isinstance(catalog, dict) or set(catalog) != {"seed", "types"} or not isinstance(catalog["types"], list):
        raise CatalogError("the catalog must have exactly: seed, types (a list)")
    types = tuple(_fault_type(number, entry) for number, entry in enumerate(catalog["types"], 1))
    seen: set[str] = set()
    for fault_type in types:
        if fault_type.id in seen:
            raise CatalogError(f"duplicate id: {fault_type.id}")
        seen.add(fault_type.id)
    return types


def _fault_type(number: int, entry: Any) -> FaultType:
    if not isinstance(entry, dict):
        raise CatalogError(f"type {number}: must be a JSON object")
    name = entry.get("id")
    where = name if isinstance(name, str) and name.strip() else f"type {number}"
    _exact_fields(f"{where}: ", entry, [field.name for field in fields(FaultType)])
    for field, value in entry.items():
        if not isinstance(value, str) or not value.strip():
            raise CatalogError(f"{where}: {field} must be a non-empty string")
        if has_hidden(value):
            raise CatalogError(f"{where}: {field} contains a hidden or control character")
    for field in ("id", "family"):
        if not _WORDS.fullmatch(entry[field]):
            raise CatalogError(f"{where}: {field} must be lowercase words joined by -")
    for field, choices in _CHOICES.items():
        if entry[field] not in choices:
            raise CatalogError(f"{where}: unknown {field}: {entry[field]}")
    return FaultType(**entry)


def parse_fault(text: str) -> Fault:
    """One fault file, or CatalogError at the first mistake in its shape."""
    entry = _load(text)
    if not isinstance(entry, dict):
        raise CatalogError("a fault file must be a JSON object")
    _exact_fields("", entry, [field.name for field in fields(Fault)])
    if not isinstance(entry["id"], str) or not _WORDS.fullmatch(entry["id"]):
        raise CatalogError("id must be lowercase words joined by -")
    if entry["vm"] not in _VMS:
        raise CatalogError(f"unknown vm: {entry['vm']}")
    lists = {name: _texts(name, entry[name]) for name in _LISTS}
    if not 1 <= len(lists["report"]) <= 3:
        raise CatalogError("report must have 1 to 3 items")
    if not lists["keep"]:
        raise CatalogError("keep must have at least 1 item")
    return Fault(
        id=entry["id"], vm=entry["vm"], restart=_restart(entry["restart"]), variants=_variants(entry["variants"]), **lists
    )


def cases(fault_type: FaultType, fault: Fault) -> tuple[Case, ...]:
    """Every variant of `fault` with its slots filled, checked against its entry in the list."""
    try:
        _check_kind(fault_type, fault)
        _check_variants(fault_type, fault)
        return tuple(_case(fault_type, fault, number, row) for number, row in enumerate(fault.variants, 1))
    except CatalogError as error:
        raise CatalogError(f"{fault_type.id}: {error}") from None


def _texts(name: str, value: Any) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
        raise CatalogError(f"{name} must be a list of non-empty strings")
    if any(has_hidden(item) for item in value):
        raise CatalogError(f"{name} contains a hidden or control character")
    if len(set(value)) < len(value):
        raise CatalogError(f"{name} has a repeated item")
    return tuple(value)


def _restart(value: Any) -> tuple[str, ...]:
    parts = _texts("restart", value)
    for part in parts:
        if part not in _RESTARTS:
            raise CatalogError(f"unknown restart: {part}")
    if "fix" in parts and "setup" not in parts:  # or a scene that can't survive a restart would look like a bad fix
        raise CatalogError("restart: fix needs setup")
    return parts


def _variants(value: Any) -> tuple[Mapping[str, str], ...]:
    if not isinstance(value, list) or not value:
        raise CatalogError("variants must have at least 1 item")
    for number, row in enumerate(value, 1):
        if not isinstance(row, dict) or not all(isinstance(item, str) for item in row.values()):
            raise CatalogError(f"variant {number} must be names with text values")
    return tuple(MappingProxyType(row) for row in value)


def _check_kind(fault_type: FaultType, fault: Fault) -> None:
    if fault.id != fault_type.id:
        raise CatalogError(f"the file's id is {fault.id}")
    if fault_type.kind == "trap":  # nothing to repair; a symptom may prove that the scene works
        for name in ("fix", "check"):
            if getattr(fault, name):
                raise CatalogError(f"a trap can't have {name}")
        if "fix" in fault.restart:
            raise CatalogError("a trap can't restart after fix")
    else:
        for name in ("inject", "symptom", "fix", "check"):
            if not getattr(fault, name):
                raise CatalogError(f"a fault needs {name}")


def _check_variants(fault_type: FaultType, fault: Fault) -> None:
    allowed = VARIANTS[fault_type.split]
    if len(fault.variants) not in allowed:
        raise CatalogError(f"{len(fault.variants)} variants, expected {' or '.join(map(str, allowed))}")
    used = {slot for name in _LISTS for line in getattr(fault, name) for slot in _SLOT.findall(line)}
    for number, row in enumerate(fault.variants, 1):
        for slot in sorted(used - set(row)):
            raise CatalogError(f"variant {number}: no value for {{{{{slot}}}}}")
        for slot in sorted(set(row) - used):
            raise CatalogError(f"variant {number}: {{{{{slot}}}}} is never used")
        for slot, value in row.items():
            if not _VALUE.fullmatch(value):
                raise CatalogError(f"variant {number}: {{{{{slot}}}}} has a bad value")
        for earlier, other in enumerate(fault.variants[:number - 1], 1):
            if dict(row) == dict(other):
                raise CatalogError(f"variant {number} repeats variant {earlier}")


def _case(fault_type: FaultType, fault: Fault, number: int, row: Mapping[str, str]) -> Case:
    filled = {name: tuple(_SLOT.sub(lambda slot: row[slot[1]], line) for line in getattr(fault, name)) for name in _LISTS}
    for name, lines in filled.items():
        if any("{{" in line or "}}" in line for line in lines):
            raise CatalogError(f"variant {number}: {name} has a malformed slot")
    for name in _COMMANDS:
        for line in filled[name]:
            try:
                shlex.split(line)
            except ValueError:
                raise CatalogError(f"variant {number}: {name} has unbalanced quotes") from None
    for line in filled["fix"]:  # our own fix must be something the model could have replied
        try:
            parse_reply(json.dumps({"step": "fix", "why": "x", "cmd": line}))
        except ReplyError as error:
            raise CatalogError(f"variant {number}: fix: {error}") from None
    last = number == len(fault.variants)
    group = "benchmark" if fault_type.split == "benchmark" else "familiar" if last else "train"
    return Case(id=fault.id, number=number, group=group, vm=fault.vm, restart=fault.restart, **filled)


def _exact_fields(prefix: str, entry: dict, names: list[str]) -> None:
    for name in names:
        if name not in entry:
            raise CatalogError(f"{prefix}missing field: {name}")
    for name in entry:
        if name not in names:
            raise CatalogError(f"{prefix}unexpected field: {name}")


def _load(text: str) -> Any:
    """The JSON value in `text`. A key typed twice is an error: json.loads would keep only the last one."""

    def pairs(items: list[tuple[str, Any]]) -> dict:
        obj: dict = {}
        for key, value in items:
            if key in obj:
                raise CatalogError(f"duplicate key: {key}")
            obj[key] = value
        return obj

    try:
        return json.loads(text, object_pairs_hook=pairs)
    except CatalogError:  # also a ValueError: let it through
        raise
    except (ValueError, RecursionError):
        raise CatalogError("not valid JSON") from None
