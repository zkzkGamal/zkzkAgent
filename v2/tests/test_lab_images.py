"""The prepared images (Phase 4 design §5), without building one: CI has no VMs and no such download."""

import hashlib
import json
import re
from pathlib import Path

import pytest

from data_engine.catalog import parse_fault
from data_engine.lab import images
from data_engine.lab.case import MachineError, Result

FAULTS = Path(images.__file__).parents[1] / "faults"
PINS = json.loads(Path(images.__file__).with_name("images.json").read_text(encoding="utf-8"))


@pytest.fixture
def cache(monkeypatch, tmp_path):
    """An empty folder for the images, with a made-up Debian image that has the right checksum."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    folder = tmp_path / "linux-ai"
    folder.mkdir()
    (folder / PINS["debian"]["file"]).write_bytes(b"made up")
    monkeypatch.setitem(images.PINS["debian"], "sha512", hashlib.sha512(b"made up").hexdigest())
    return folder


def test_the_versions_are_fixed():
    assert images.PINS == PINS
    assert PINS["debian"]["build"] in PINS["debian"]["address"]
    assert len(PINS["debian"]["sha512"]) == 128


def test_packages_come_from_the_recipes():
    wanted = {fault.packages for file in FAULTS.glob("*.json") if (fault := parse_fault(file.read_text())).vm == "base"}
    assert set(images.package_sets("base")) == wanted and len(wanted) > 10
    lines = [line for line in images.build_lines("base") if "--download-only" in line]
    # one line for each recipe's packages: alone they may need others than all together
    assert len(lines) == len(wanted) and any(line.endswith(" nginx curl") for line in lines)


def test_a_change_needs_a_new_image(monkeypatch):
    before = images.wanted("base")
    assert images.wanted("base") == before and len(before) == 64
    real = images.build_lines
    for change in (
        lambda patch: patch.setattr(images, "package_sets", lambda name: (("nginx", "one-more"),)),
        lambda patch: patch.setattr(images, "build_lines", lambda name: (*real(name), "one more line")),
        lambda patch: patch.setitem(images.PINS["packages"]["debian"], "fixed", "http://snapshot.debian.org/archive/debian/later"),
        lambda patch: patch.setitem(images.PINS["debian"], "sha512", "0"),
        lambda patch: patch.setitem(images.PINS["sizes"], "base", "5G"),
        lambda patch: patch.setattr(images, "HELPER", images.HELPER + "\n# changed"),
        lambda patch: patch.setattr(images, "UNIT", images.UNIT + "\n# changed"),
    ):
        with monkeypatch.context() as patch:
            change(patch)
            assert images.wanted("base") != before
    assert images.wanted("base") == before


def test_an_old_image_is_named_as_such(cache):
    message = "the base image is missing or older than the recipes: run python3 -m data_engine.lab build"
    (cache / "lab").mkdir()
    (cache / "lab" / "base-0123456789abcdef.qcow2").touch()
    with pytest.raises(images.NotBuilt, match=f"^{message}$"):
        images.image("base")
    right = cache / "lab" / f"base-{images.wanted('base')[:16]}.qcow2"
    right.touch()
    assert images.image("base") == right


def test_a_changed_debian_image_is_refused(cache):
    assert images.debian_image() == cache / PINS["debian"]["file"]
    (cache / PINS["debian"]["file"]).write_bytes(b"made uq")
    with pytest.raises(images.NotBuilt, match="is not Debian's build 20261217-2695: delete it and download it again"):
        images.debian_image()


def test_a_missing_debian_image_shows_the_download_command(cache):
    (cache / PINS["debian"]["file"]).unlink()
    with pytest.raises(images.NotBuilt) as error:
        images.debian_image()
    assert f"curl -fL -C - -o {cache}/{PINS['debian']['file']} {PINS['debian']['address']}" in str(error.value)


class PretendVM:
    """Remembers the lines, and fails at one that contains `fails_at`."""

    fails_at = None
    made = []

    def __init__(self, disk, **options):
        self.disk, self.options, self.lines = disk, options, []
        PretendVM.made.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def run(self, line, seconds):
        self.lines.append(line)
        failed = self.fails_at is not None and self.fails_at in line
        return Result(100, "E: made-up reason") if failed else Result(0, "")

    def power_off(self, save_as):
        save_as.write_text("a prepared image")


@pytest.fixture
def pretend(monkeypatch, cache):
    monkeypatch.setattr(images, "VM", PretendVM)
    monkeypatch.setattr(images, "tool", lambda *argv: None)
    PretendVM.fails_at, PretendVM.made = None, []
    return cache


def test_building(pretend):
    old = pretend / "lab" / "base-0123456789abcdef.qcow2"
    old.parent.mkdir()
    old.touch()
    said = []
    built = images.build("base", said.append)
    assert built == images.image("base") and built.read_text() == "a prepared image"
    assert [file.name for file in old.parent.iterdir()] == [built.name]  # the old one is gone
    assert built.stat().st_mode & 0o222 == 0  # nobody writes to it by mistake
    [vm] = PretendVM.made
    assert vm.disk == pretend / PINS["debian"]["file"] and vm.lines == list(images.build_lines("base"))
    assert (vm.options["internet"], vm.options["size"]) == (True, "4G")
    assert said


def test_a_build_that_fails_leaves_the_old_image(pretend):
    old = pretend / "lab" / "base-0123456789abcdef.qcow2"
    old.parent.mkdir()
    old.touch()
    PretendVM.fails_at = "=false update"
    with pytest.raises(MachineError, match=r"(?s)^building failed at: .*apt-get.* update.*E: made-up reason"):
        images.build("base", lambda text: None)
    assert [file.name for file in old.parent.iterdir()] == [old.name]


def test_an_unknown_image(cache):
    for function in (images.image, images.build):
        with pytest.raises(ValueError, match="^unknown image: cloud$"):
            function("cloud")


def test_the_machine_does_not_talk_about_the_lab():
    """Names of files and texts that an AI could see in the machine."""
    for text in (*images.build_lines("base"), images.UNIT):
        assert re.search(r"linux-ai|\blab\b|\bfault|\btest", text, re.IGNORECASE) is None, text
