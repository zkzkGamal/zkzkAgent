"""Which recipes were tested in VMs, and that none changed after its test (Phase 4 design §6).

`tested.json` holds a checksum of each tested recipe and the Debian build it was
tested with. A normal test in CI compares them, so CI needs no VMs.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from data_engine.catalog import parse_catalog
from data_engine.lab.images import PINS

FOLDER = Path(__file__).parents[1]  # with catalog.json, tested.json and the recipes in faults/


def recipe_checksum(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def record(id: str, recipe: str) -> None:
    """Mark a type as tested. `recipe` is the text that was tested: the file may have changed since."""
    catalog = _read("catalog.json")
    status = {t.id: t.status for t in parse_catalog(catalog)}.get(id)
    if status not in ("written", "tested"):
        raise ValueError(f"{id} has no recipe that could have been tested")
    lines = catalog.split("\n")  # one type on each line, and only this one may change
    number = next(n for n, line in enumerate(lines) if f'"id": "{id}"' in line)
    lines[number] = lines[number].replace(f'"status": "{status}"', '"status": "tested"')

    entries = {**_entries(), id: {"recipe": recipe_checksum(recipe), "image": PINS["debian"]["build"]}}
    text = ",\n".join(f"  {json.dumps(name)}: {json.dumps(entries[name])}" for name in sorted(entries))
    _write("tested.json", "{\n" + text + "\n}\n")
    _write("catalog.json", "\n".join(lines))


def problems() -> list[str]:
    """Where tested.json, catalog.json and the recipes don't agree. Empty if all is well."""
    entries = _entries()
    marked = {t.id for t in parse_catalog(_read("catalog.json")) if t.status == "tested"}
    build = PINS["debian"]["build"]
    found = []
    for id in sorted(marked | set(entries)):
        if id not in entries:
            found.append(f"{id}: marked as tested in catalog.json, but not in tested.json")
        elif id not in marked:
            found.append(f"{id}: in tested.json, but not marked as tested in catalog.json")
        elif entries[id]["recipe"] != recipe_checksum(_read(f"faults/{id}.json")):
            found.append(f"{id}: the recipe changed after its test")
        elif entries[id]["image"] != build:
            found.append(f"{id}: tested with Debian {entries[id]['image']}, but the lab now uses {build}")
    return found


def _entries() -> dict[str, dict[str, str]]:
    return json.loads(_read("tested.json"))


def _read(name: str) -> str:
    return (FOLDER / name).read_text(encoding="utf-8")


def _write(name: str, text: str) -> None:
    """All or nothing: a half-written catalog would be worse than an old one."""
    new = FOLDER / f"{name}.new"
    new.write_text(text, encoding="utf-8")
    new.replace(FOLDER / name)
