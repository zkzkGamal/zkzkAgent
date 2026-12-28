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


def downloads(name):
    """Where the packages of the recipes are downloaded."""
    sets = [" ".join(packages) for packages in images.package_sets(name)]
    lines = images.build_lines(name)
    return [n for n, line in enumerate(lines) if any(line.endswith(f" --download-only {one}") for one in sets)]


def removals(name):
    return [n for n, line in enumerate(images.build_lines(name)) if " purge " in line or " autoremove " in line]


def needs_the_internet(name):
    lines = images.build_lines(name)
    return [
        n for n, line in enumerate(lines)
        if " update " in line or "apt-get" in line and " install " in line and "--no-download" not in line
    ]


@pytest.mark.parametrize("name, at_least, one", [("base", 10, " nginx curl"), ("desktop", 1, " iproute2 iputils-ping")])
def test_packages_come_from_the_recipes(name, at_least, one):
    wanted = {fault.packages for file in FAULTS.glob("*.json") if (fault := parse_fault(file.read_text())).vm == name}
    wanted.discard(())  # a recipe that needs no more packages has nothing to download
    assert set(images.package_sets(name)) == wanted and len(wanted) >= at_least
    lines = [images.build_lines(name)[n] for n in downloads(name)]
    # one line for each recipe's packages: alone they may need others than all together
    assert len(lines) == len(wanted) and any(line.endswith(one) for line in lines)


def test_nothing_is_removed_after_the_packages_are_downloaded():
    """A recipe's packages are downloaded without those that the image has. If one of these went later, it would fail."""
    assert max(removals("base")) < min(downloads("base"))


def test_the_desktop_looks_whether_every_recipe_still_has_its_packages():
    """Much is installed and removed after the downloads. So it looks afterwards."""
    lines = images.build_lines("desktop")
    after = lines[max(removals("desktop")) + 1:]
    looks = [line.split(" --download-only --no-download ")[1] for line in after if "--no-download" in line]
    assert looks and looks == [" ".join(packages) for packages in images.package_sets("desktop")]


def test_the_desktop_downloads_everything_before_it_installs_anything():
    """A build once failed after the large download: the small one that came next got no connection.

    Now the large one is the last step that needs the internet, and no new network program can disturb a download.
    """
    lines = images.build_lines("desktop")
    programs = " ".join(images.DESKTOP)
    large = lines.index(f"{images.APT} install -y --download-only {programs}")
    install = lines.index(f"{images.APT} install -y --no-download {programs}")
    assert max(downloads("desktop")) < large == max(needs_the_internet("desktop")) < install


def test_the_desktop_keeps_the_packages_that_it_did_not_install():
    """Not `apt-get clean`: that would also delete what the recipes install later."""
    lines = images.build_lines("desktop")
    install = lines.index(f"{images.APT} install -y --no-download {' '.join(images.DESKTOP)}")
    assert not any("apt-get clean" in line or "autoclean" in line for line in lines)
    assert lines[install + 1].startswith("cd /var/cache/apt/archives && ") and "grep -qx installed; then rm" in lines[install + 1]


@pytest.mark.parametrize("name", images.NAMES)
def test_the_clean_up_leaves_what_belongs_to_every_computer(name):
    """`ip` once went together with the cloud's network tool, because nothing else asked for it."""
    lines = images.build_lines(name)
    cleanups = [n for n, line in enumerate(lines) if " autoremove " in line]
    assert len(cleanups) == (2 if name == "desktop" else 1)
    for before, cleanup in zip([0, *cleanups], cleanups):
        assert any("apt-mark manual" in line for line in lines[before:cleanup]), lines[cleanup]


def test_the_desktop_has_the_name_file_of_an_offline_computer():
    """Without the file, every desktop case would look as if it had this fault too."""
    lines = images.build_lines("desktop")
    written = next(n for n, line in enumerate(lines) if "> /etc/resolv.conf" in line)
    # when nothing needs a name from the internet any more, and nothing removes the file again
    assert max(needs_the_internet("desktop")) < written and max(removals("desktop")) < written


@pytest.mark.parametrize("name", images.NAMES)
def test_the_package_lists_are_asked_for_once(name):
    """The versions of one moment. Afterwards it looks as if they came from Debian's normal servers."""
    lines = images.build_lines(name)
    [update] = [n for n, line in enumerate(lines) if " update " in line]
    # without this, apt says that all is well when a server doesn't answer, and the build fails much later
    assert lines[update].endswith(" update --error-on=any")
    fixed, normal = (next(n for n, line in enumerate(lines) if images._sources(which) in line) for which in ("fixed", "normal"))
    assert fixed < update == min(needs_the_internet(name)) and max(needs_the_internet(name)) < normal


def test_only_the_desktop_gets_a_desktop():
    assert images.wanted("desktop") != images.wanted("base")
    assert any(line.endswith(" install -y --no-download " + " ".join(images.DESKTOP)) for line in images.build_lines("desktop"))
    for line in images.build_lines("base"):
        assert not any(word in line for word in ("xfce4", "lightdm", "network-manager", "resolv.conf")), line


@pytest.mark.parametrize("name, other", [("base", "desktop"), ("desktop", "base")])
def test_an_image_does_not_depend_on_the_other(monkeypatch, name, other):
    """So a new recipe for one of them doesn't mean building, and downloading, the other one again."""
    before = images.wanted(name)
    real = images.package_sets
    monkeypatch.setitem(images.PINS["sizes"], other, "9G")
    monkeypatch.setattr(images, "package_sets", lambda asked: (("one-more",),) if asked == other else real(asked))
    if other == "desktop":
        monkeypatch.setattr(images, "DESKTOP", ("one-more",))
    assert images.wanted(name) == before


@pytest.mark.parametrize("name", images.NAMES)
def test_a_change_needs_a_new_image(monkeypatch, name):
    before = images.wanted(name)
    assert images.wanted(name) == before and len(before) == 64
    real = images.build_lines
    for change in (
        lambda patch: patch.setattr(images, "package_sets", lambda name: (("nginx", "one-more"),)),
        lambda patch: patch.setattr(images, "build_lines", lambda name: (*real(name), "one more line")),
        lambda patch: patch.setitem(images.PINS["packages"]["debian"], "fixed", "http://snapshot.debian.org/archive/debian/later"),
        lambda patch: patch.setitem(images.PINS["debian"], "sha512", "0"),
        lambda patch: patch.setitem(images.PINS["sizes"], name, "5G"),
        lambda patch: patch.setattr(images, "HELPER", images.HELPER + "\n# changed"),
        lambda patch: patch.setattr(images, "UNIT", images.UNIT + "\n# changed"),
    ):
        with monkeypatch.context() as patch:
            change(patch)
            assert images.wanted(name) != before
    assert images.wanted(name) == before


def test_an_old_image_is_named_as_such(cache):
    message = "the base image is missing or older than the recipes: run python3 -m data_engine.lab build"
    (cache / "lab").mkdir()
    (cache / "lab" / "base-0123456789abcdef.qcow2").touch()
    with pytest.raises(images.NotBuilt, match=f"^{message}$"):
        images.image("base")
    right = cache / "lab" / f"base-{images.wanted('base')[:16]}.qcow2"
    right.touch()
    assert images.image("base") == right


def test_vm_check_has_its_own_debian_image():
    """It takes Debian's newest one. Below the prepared images, another one would break them."""
    script = (Path(__file__).parents[2] / "scripts" / "vm-check.sh").read_text()
    (folder,) = re.findall(r'^cache="\$\{XDG_CACHE_HOME:-\$HOME/\.cache\}/([^"]+)"', script, re.MULTILINE)
    assert folder == "linux-ai/vm-check" and images._cache().name == "linux-ai"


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


@pytest.mark.parametrize("name, other, size", [("base", "desktop", "4G"), ("desktop", "base", "6G")])
def test_building(pretend, name, other, size):
    old, of_the_other = (pretend / "lab" / f"{one}-0123456789abcdef.qcow2" for one in (name, other))
    old.parent.mkdir()
    old.touch()
    of_the_other.touch()
    said = []
    built = images.build(name, said.append)
    assert built == images.image(name) and built.read_text() == "a prepared image"
    # only its own old one is gone
    assert sorted(file.name for file in old.parent.iterdir()) == sorted([built.name, of_the_other.name])
    assert built.stat().st_mode & 0o222 == 0  # nobody writes to it by mistake
    [vm] = PretendVM.made
    assert vm.disk == pretend / PINS["debian"]["file"] and vm.lines == list(images.build_lines(name))
    # At its first start, Debian's image takes our small program from the CD and makes its disk as large as asked
    assert vm.options["cd"] is not None and (vm.options["internet"], vm.options["size"]) == (True, size)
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
    for text in (*images.build_lines("base"), *images.build_lines("desktop"), images.UNIT):
        assert re.search(r"linux-ai|\blab\b|\bfault|\btest", text, re.IGNORECASE) is None, text
