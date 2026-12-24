"""data_engine.catalog, the list: what a fault type is, and which lists are rejected (Phase 2 design §6)."""

import ast
import json
import re
from pathlib import Path

import pytest

from data_engine.catalog import CatalogError, FaultType, parse_catalog

DATA_ENGINE = Path(__file__).parents[1] / "data_engine"

DISK = {
    "id": "disk-full-log", "title": "A runaway log file fills the disk", "category": "disk",
    "family": "disk-full-log", "kind": "fault", "split": "train", "status": "planned",
}
TRAP = {
    "id": "res-cache-looks-full", "title": "Memory looks full, but it is only disk cache", "category": "resources",
    "family": "res-cache-looks-full", "kind": "trap", "split": "benchmark", "status": "planned",
}


def catalog(*types, **top):
    return json.dumps({"seed": 1, "types": list(types), **top})


def without(entry, field):
    return {name: value for name, value in entry.items() if name != field}


INVALID = [  # (text, message)
    ("{", "not valid JSON"),
    ('{"seed": 1, "seed": 2, "types": []}', "duplicate key: seed"),
    (catalog(DISK, extra=1), "the catalog must have exactly: seed, types"),
    (catalog(without(DISK, "title")), "disk-full-log: missing field: title"),
    (catalog({**DISK, "note": "x"}), "disk-full-log: unexpected field: note"),
    (catalog({**DISK, "title": "  "}), "disk-full-log: title must be a non-empty string"),
    (catalog({**DISK, "title": "a" + chr(0x202E) + "b"}), "disk-full-log: title contains a hidden or control character"),
    (catalog({**DISK, "category": "printers"}), "disk-full-log: unknown category: printers"),
    (catalog({**DISK, "kind": "maybe"}), "disk-full-log: unknown kind: maybe"),
    (catalog({**DISK, "split": "test"}), "disk-full-log: unknown split: test"),
    (catalog({**DISK, "status": "done"}), "disk-full-log: unknown status: done"),
    (catalog({**DISK, "id": "Disk_Full"}), "Disk_Full: id must be lowercase words joined by -"),
    (catalog({**DISK, "family": "disk full"}), "disk-full-log: family must be lowercase words joined by -"),
    (catalog(DISK, DISK), "duplicate id: disk-full-log"),
    (catalog(DISK, without(TRAP, "id")), "type 2: missing field: id"),
]


def test_valid_catalog_parses():
    assert parse_catalog(catalog(DISK, TRAP)) == (FaultType(**DISK), FaultType(**TRAP))


@pytest.mark.parametrize("text, message", INVALID)
def test_bad_catalogs_are_rejected(text, message):
    with pytest.raises(CatalogError, match="^" + re.escape(message)):
        parse_catalog(text)


# What single files may import on top of the list below. Anything that can start a program stands here, for all to see.
EXTRA_IMPORTS = {
    "lab/__main__.py": {
        "__future__", "argparse", "contextlib", "functools", "os", "shutil", "signal", "sys", "tempfile", "termios", "tty",
    },
    "lab/case.py": {"__future__", "time"},
    "lab/images.py": {"__future__", "hashlib", "os", "tempfile"},
    # runs lines, but only inside a VM of the lab: it stops on any other machine
    "lab/inside.py": {
        "__future__", "fcntl", "os", "selectors", "signal", "struct", "subprocess", "sys", "termios", "threading", "time",
    },
    "lab/live.py": {"__future__", "sys", "time"},
    # starts QEMU and the tools that make its disks, and nothing else
    "lab/machine.py": {
        "__future__", "os", "secrets", "selectors", "shutil", "signal", "subprocess", "tempfile", "threading", "time",
    },
    "lab/runner.py": {"__future__", "concurrent", "contextlib", "signal", "threading", "time"},
    "lab/selftest.py": {"__future__"},
    "lab/tested.py": {"__future__", "hashlib"},
}


def test_data_engine_imports_are_limited():
    """Nothing else in v2/data_engine can run a command: the catalog's commands break machines (design §10)."""
    allowed = {
        "collections", "dataclasses", "json", "pathlib", "random", "re", "shlex", "types", "typing",
        "unicodedata", "data_engine", "linux_ai",
    }
    files = sorted(DATA_ENGINE.glob("**/*.py"))
    assert DATA_ENGINE / "catalog.py" in files  # a wrong path would scan nothing and pass
    assert set(EXTRA_IMPORTS) <= {file.relative_to(DATA_ENGINE).as_posix() for file in files}
    for file in files:
        extra = EXTRA_IMPORTS.get(file.relative_to(DATA_ENGINE).as_posix(), set())
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                roots = {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom):
                roots = {(node.module or "").split(".")[0]}
            else:
                roots = set()
            assert roots <= allowed | extra, f"{file.name} imports {roots - allowed}"
            if isinstance(node, ast.Name):
                assert node.id not in {"eval", "exec", "__import__"}, f"{file.name} uses {node.id}"
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "os":
                assert not node.attr.startswith(("system", "popen", "exec", "spawn", "posix_spawn", "fork")), node.attr
            if isinstance(node, ast.ImportFrom):
                assert node.module != "os", f"{file.name}: write os.name, so that this test sees it"
