"""Starting, using and deleting a VM (Phase 4 design §7 and §8), with a stand-in for QEMU: CI has no VMs."""

import os
import sys
import threading
import time
from pathlib import Path

import pytest

from data_engine.lab import machine
from data_engine.lab.case import MachineError, Result

FAKE = Path(__file__).with_name("fake_vm.py")


@pytest.fixture
def start(monkeypatch, tmp_path):
    """Start a stand-in: start("mode") is a VM to use with `with`."""
    monkeypatch.setattr(machine, "tool", lambda *argv: Path(argv[-1]).touch())
    monkeypatch.setattr(machine, "START_SECONDS", 5)
    monkeypatch.setattr(machine, "GRACE_SECONDS", 0.5)
    monkeypatch.setattr(machine.tempfile, "tempdir", str(tmp_path))
    real = machine.command

    def fake(vm, mode):
        assert real(vm)  # the real options can be built too
        return [sys.executable, str(FAKE), mode, vm.serial, str(vm.folder / "lab")]

    def start(mode="normal"):
        monkeypatch.setattr(machine, "command", lambda vm: fake(vm, mode))
        return machine.VM(tmp_path / "image.qcow2")

    yield start
    machine.stop_all()


def test_a_line_and_its_answer(start):
    with start() as vm:
        assert vm.run("echo 'a \u0645 b'", 180) == Result(0, "echo 'a \u0645 b'")
        assert vm.run("no answer", 180) == Result(None, "so far", "no answer after 180 seconds")
        assert vm.run("late answer", 180) == Result(0, "its own")


def test_nothing_is_left(start, tmp_path):
    with start() as vm:
        process, folder = vm.process, vm.folder
        assert folder.parent == tmp_path and process.poll() is None
    assert process.poll() is not None and not folder.exists()
    with pytest.raises(ZeroDivisionError), start() as vm:
        process, folder = vm.process, vm.folder
        raise ZeroDivisionError
    assert process.poll() is not None and not folder.exists()


@pytest.mark.parametrize("mode", ["normal", "its program starts twice"])
def test_a_restart(start, mode):
    with start(mode) as vm:
        vm.restart()
        assert vm.boot == "boot-2"
        assert vm.run("after", 180).output == "after"


@pytest.mark.parametrize("mode, message", [
    ("never starts", "it did not start within 1 seconds"),
    ("ends at once", "it ended: qemu: a made-up reason"),
    ("another machine", "another machine answered"),
])
def test_a_machine_that_does_not_start(start, monkeypatch, tmp_path, mode, message):
    monkeypatch.setattr(machine, "START_SECONDS", 1 if mode == "never starts" else 5)
    with pytest.raises(MachineError, match=f"^{message}"), start(mode):
        pytest.fail("it started")
    assert [entry.name for entry in tmp_path.iterdir() if entry.is_dir()] == []  # nothing is left of it either


@pytest.mark.parametrize("mode, message", [
    ("does not come back", "it did not come back after a restart"), ("ends at a restart", "it ended"),
])
def test_a_machine_that_does_not_come_back(start, monkeypatch, mode, message):
    with start(mode) as vm:
        monkeypatch.setattr(machine, "START_SECONDS", 1)
        with pytest.raises(MachineError, match=f"^{message}"):
            vm.restart()


@pytest.mark.parametrize("line, message", [
    ("silence", "it did not answer"), ("end", "it ended"), ("odd", "it sent something odd"),
    ("restarts on its own", "it restarted on its own"),
])
def test_a_machine_that_fails_during_a_line(start, line, message):
    with start() as vm, pytest.raises(MachineError, match=f"^{message}"):
        vm.run(line, 0.5)


def test_power_off_keeps_the_disk(start, tmp_path):
    with start() as vm:
        (vm.folder / "disk.qcow2").write_text("what the machine wrote")
        vm.power_off(save_as=tmp_path / "new.qcow2")
        assert not vm.folder.exists()
    assert (tmp_path / "new.qcow2").read_text() == "what the machine wrote"


def test_stop_all_ends_every_machine(start):
    first, second = start().__enter__(), start().__enter__()
    problems = []

    def wait():
        try:
            first.run("silence", 180)
        except MachineError as error:
            problems.append(str(error))

    waiting = threading.Thread(target=wait)
    waiting.start()
    time.sleep(0.2)
    machine.stop_all()
    waiting.join(5)
    assert not waiting.is_alive() and problems and problems[0].startswith("it ended")
    assert first.process.poll() is not None and second.process.poll() is not None
    assert not first.folder.exists() and not second.folder.exists()
    first.__exit__(None, None, None)  # a second stop does no harm


def words(**options):
    vm = machine.VM(Path("/images/base.qcow2"), **options)
    vm.folder = Path("/work")
    return machine.command(vm)


def test_qemu_is_closed_off():
    given = words()
    text = " ".join(given)
    assert "-nic user,model=virtio-net-pci,restrict=on " in text
    assert "-sandbox on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny " in text
    for never in ("restrict=off", "hostfwd", "guestfwd", "-virtfs", "-fsdev", "virtiofs", "-monitor stdio", "-usb"):
        assert never not in text
    assert given[:1] == ["timeout"] and "qemu-system-x86_64" in given  # it ends by itself if nobody is left to stop it


def test_only_on_demand_with_internet_or_a_cd():
    assert "restrict=off" in " ".join(words(internet=True))
    assert "file=/a/code.iso,if=virtio,format=raw,readonly=on" in words(cd=Path("/a/code.iso"))
    assert "readonly" not in " ".join(words())


def test_each_machine_has_its_own_serial_number():
    serials = {machine.VM(Path("/x")).serial for _ in range(50)}
    assert len(serials) == 50 and all(serial.startswith("linux-ai-") and len(serial) == 25 for serial in serials)


def test_other_programs_are_refused():
    for program in ("rm", "bash", "/usr/bin/qemu-img", "qemu-system-x86_64"):
        with pytest.raises(ValueError, match="is not a tool of the lab"):
            machine.tool(program, "x")


def test_it_never_runs_as_root(start, monkeypatch):
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    with pytest.raises(MachineError, match="^the lab must not run as root"), start():
        pytest.fail("it started")
