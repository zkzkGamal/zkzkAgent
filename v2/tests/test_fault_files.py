"""v2/data_engine/faults: every fault file is valid text. Nothing is run: only Phase 4's VMs can show that it works."""

import re
from pathlib import Path

import pytest

from data_engine.catalog import cases, parse_catalog, parse_fault

DATA_ENGINE = Path(__file__).parents[1] / "data_engine"
TYPES = {t.id: t for t in parse_catalog((DATA_ENGINE / "catalog.json").read_text(encoding="utf-8"))}
FILES = sorted((DATA_ENGINE / "faults").glob("*"))


def filled(file):
    return cases(TYPES[file.stem], parse_fault(file.read_text(encoding="utf-8")))


def test_files_match_the_list():
    """A type has a file exactly when the list says it is written or tested."""
    assert [file.name for file in FILES] == sorted(f"{t.id}.json" for t in TYPES.values() if t.status != "planned")


@pytest.mark.parametrize("file", FILES, ids=lambda file: file.stem)
def test_fault_file_is_valid(file):
    assert filled(file)


def test_every_file_uses_its_variants():
    """Two variants that set up and break the machine the same way would be one case counted twice."""
    for file in FILES:
        scenes = [(case.setup, case.inject) for case in filled(file)]
        assert len(set(scenes)) == len(scenes), file.name


def test_no_file_asks_about_several_services_at_once():
    """`systemctl is-enabled a b` already says yes when only one of them is. What it prints, inside $( ), names them all."""
    several = re.compile(r"(?<!\$\()systemctl (-\S+ )*is-(enabled|active|failed)( -\S+)*( (?!-)[\w@.:{}-]+){2}")
    for file in FILES:
        fault = parse_fault(file.read_text(encoding="utf-8"))
        for line in (*fault.setup, *fault.inject, *fault.symptom, *fault.fix, *fault.check, *fault.keep):
            assert not several.search(line), f"{file.name}: {line}"
