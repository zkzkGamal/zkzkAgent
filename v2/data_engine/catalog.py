"""The fault catalog: the list of fault types, read and checked (Phase 2 design §6).

Nothing here runs anything. The catalog's commands break machines, so this
module only reads text, checks it and returns plain data.
"""

import json
import re
from dataclasses import dataclass, fields
from types import MappingProxyType
from typing import Any, Mapping

from linux_ai.domain.reply import has_hidden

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
    _exact_fields(where, entry, [field.name for field in fields(FaultType)])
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


def _exact_fields(where: str, entry: dict, names: list[str]) -> None:
    for name in names:
        if name not in entry:
            raise CatalogError(f"{where}: missing field: {name}")
    for name in entry:
        if name not in names:
            raise CatalogError(f"{where}: unexpected field: {name}")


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
