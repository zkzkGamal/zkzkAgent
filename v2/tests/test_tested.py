"""data_engine.lab.tested: what was tested, and that no recipe changed after its test (Phase 4 design §6)."""

import hashlib
import json

import pytest

from data_engine.lab import tested
from data_engine.lab.images import PINS

BUILD = PINS["debian"]["build"]
DATES = [PINS["packages"][name]["fixed"].rpartition("/")[2] for name in ("debian", "debian-security")]
CATALOG = """\
{
  "seed": 1,
  "types": [
    {"id": "web-gone", "title": "A", "category": "web", "family": "web-gone", "kind": "fault", "split": "train", "status": "written"},
    {"id": "web-gone-too", "title": "B", "category": "web", "family": "web-gone-too", "kind": "fault", "split": "train", "status": "written"},
    {"id": "web-later", "title": "C", "category": "web", "family": "web-later", "kind": "fault", "split": "train", "status": "planned"}
  ]
}
"""


@pytest.fixture
def folder(monkeypatch, tmp_path):
    """A made-up catalog with two recipes."""
    monkeypatch.setattr(tested, "FOLDER", tmp_path)
    (tmp_path / "faults").mkdir()
    (tmp_path / "catalog.json").write_text(CATALOG)
    (tmp_path / "tested.json").write_text("{}\n")
    for name in ("web-gone", "web-gone-too"):
        (tmp_path / "faults" / f"{name}.json").write_text(f"the recipe {name}\n")
    return tmp_path


def entries(folder):
    return json.loads((folder / "tested.json").read_text())


def test_record(folder):
    tested.record("web-gone-too", "the recipe web-gone-too\n")
    tested.record("web-gone", "the recipe web-gone\n")
    checksum = hashlib.sha256(b"the recipe web-gone\n").hexdigest()
    assert entries(folder)["web-gone"] == {"recipe": checksum, "image": BUILD, "packages": ", ".join(DATES)}
    assert list(entries(folder)) == ["web-gone", "web-gone-too"]  # sorted, so that a diff shows only what is new
    assert (folder / "tested.json").read_text().count("\n") == 4  # one line for each type
    assert (folder / "catalog.json").read_text() == CATALOG.replace("written", "tested")
    assert tested.problems() == []


def test_record_changes_only_its_own_type(folder):
    tested.record("web-gone", "the recipe web-gone\n")
    assert (folder / "catalog.json").read_text() == CATALOG.replace("written", "tested", 1)
    tested.record("web-gone", "the recipe web-gone\n")  # a second test of the same recipe
    assert (folder / "catalog.json").read_text() == CATALOG.replace("written", "tested", 1)
    assert list(entries(folder)) == ["web-gone"] and tested.problems() == []


@pytest.mark.parametrize("name", ["web-later", "web-unknown", "web-g.ne"])
def test_only_a_type_with_a_recipe_can_be_recorded(folder, name):
    with pytest.raises(ValueError, match=name):
        tested.record(name, "x")
    assert entries(folder) == {} and (folder / "catalog.json").read_text() == CATALOG


def test_what_was_tested_counts_not_what_the_file_says_now(folder):
    """Somebody may save the file again while the machines still run the old recipe."""
    tested.record("web-gone", "the recipe as it was tested\n")
    assert tested.problems() == ["web-gone: the recipe changed after its test"]


def test_problems(folder):
    for name in ("web-gone", "web-gone-too"):
        tested.record(name, f"the recipe {name}\n")
    good = (folder / "tested.json").read_text()

    (folder / "faults" / "web-gone.json").write_text("the recipe web-gone \n")
    assert tested.problems() == ["web-gone: the recipe changed after its test"]
    (folder / "faults" / "web-gone.json").write_text("the recipe web-gone\n")

    (folder / "tested.json").write_text(good.replace(BUILD, "20200101-1", 1))
    assert tested.problems() == [f"web-gone: tested with Debian 20200101-1, but the lab now uses {BUILD}"]

    (folder / "tested.json").write_text(good.replace(DATES[1], "20200101T000000Z", 1))
    assert tested.problems() == [
        f"web-gone: tested with the packages of {DATES[0]}, 20200101T000000Z, but the lab now uses {', '.join(DATES)}"
    ]

    (folder / "tested.json").write_text("{}")
    assert tested.problems() == [
        f"{name}: marked as tested in catalog.json, but not in tested.json" for name in ("web-gone", "web-gone-too")
    ]

    (folder / "tested.json").write_text(good)
    (folder / "catalog.json").write_text(CATALOG)
    assert tested.problems() == [
        f"{name}: in tested.json, but not marked as tested in catalog.json" for name in ("web-gone", "web-gone-too")
    ]


@pytest.mark.parametrize("name", ["debian", "debian-security"])
def test_new_package_versions_must_be_tested_again(folder, monkeypatch, name):
    tested.record("web-gone", "the recipe web-gone\n")
    assert tested.problems() == []
    address = PINS["packages"][name]["fixed"]
    monkeypatch.setitem(PINS["packages"][name], "fixed", address.replace("/2026", "/2027"))
    assert len(tested.problems()) == 1


def test_an_entry_from_before_the_dates_were_stored(folder):
    tested.record("web-gone", "the recipe web-gone\n")
    old = entries(folder)
    del old["web-gone"]["packages"]
    (folder / "tested.json").write_text(json.dumps(old))
    assert tested.problems() == [
        f"web-gone: tested with the packages of an unknown day, but the lab now uses {', '.join(DATES)}"
    ]


def test_tested_types_are_unchanged():
    """If this fails after you changed a recipe: test it again with `python3 -m data_engine.lab try ID --record`."""
    assert (tested.FOLDER / "faults").is_dir()  # a wrong path would compare nothing and pass
    assert tested.problems() == []
