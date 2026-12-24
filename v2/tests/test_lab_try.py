"""The lab's command line (Phase 4 design §9), with pretend machines. No VM is started and no recipe is run."""

import collections
import contextlib
import json
import os
import re
import runpy
import signal
import termios
import threading
import time
import types
from pathlib import Path

import pytest

from data_engine.lab import __main__ as lab
from data_engine.lab import runner, selftest, tested
from data_engine.lab.case import MachineError, Result
from data_engine.lab.images import NotBuilt
from pretend_machine import PretendMachine

GB = 1 << 30


class PretendVM(PretendMachine):
    """Stands in for the VM of lab/machine.py. `started` holds every machine, in order."""

    started = []
    most = 0

    def __init__(self, disk):
        super().__init__()
        self.disk, self.on = disk, False

    def __enter__(self):
        self.on = True
        self.started.append(self)
        type(self).most = max(self.most, sum(vm.on for vm in self.started))
        return self

    def __exit__(self, *_):
        self.on = False


def recipe(id, codes=("0", "0", "0"), **changes):
    """Three variants. One whose code is not 0 fails: line 2 of its `keep` ends with this code."""
    return json.dumps({
        "id": id, "report": ["The site is gone."], "vm": "base", "packages": [], "restart": [],
        "setup": ["set site", "set {{name}}"], "inject": ["unset site"], "symptom": ["not site"],
        "fix": ["set site"], "check": ["is site"], "keep": ["is {{name}}", "end {{code}}"],
        "variants": [{"name": name, "code": code} for name, code in zip("abc", codes)], **changes,
    })


def entry(id, category="web", status="written"):
    return {
        "id": id, "title": "T", "category": category, "family": id, "kind": "fault", "split": "benchmark",
        "status": status,
    }


@pytest.fixture
def data(monkeypatch, tmp_path):
    """A made-up catalog, a computer with enough of everything, and pretend machines."""
    entries = [
        entry("web-gone"), entry("web-bad"), entry("ssh-gone", "ssh"), entry("time-screen", "time"),
        entry("web-later", status="planned"), entry("disk-later", "disk", "planned"),
    ]
    lines = ",\n".join(json.dumps(one) for one in entries)
    (tmp_path / "catalog.json").write_text(f'{{"seed": 1, "types": [\n{lines}\n]}}\n')
    (tmp_path / "tested.json").write_text("{}\n")
    (tmp_path / "faults").mkdir()
    for name, text in {
        "web-gone": recipe("web-gone"), "web-bad": recipe("web-bad", ("0", "3", "0")),
        "ssh-gone": recipe("ssh-gone"), "time-screen": recipe("time-screen", vm="desktop"),
    }.items():
        (tmp_path / "faults" / f"{name}.json").write_text(text)
    (tmp_path / "meminfo").write_text("MemTotal: 16000000 kB\nMemAvailable:    12000000 kB\n")
    monkeypatch.setattr(tested, "FOLDER", tmp_path)
    monkeypatch.setattr(lab, "MEMINFO", tmp_path / "meminfo")
    monkeypatch.setattr(runner, "VM", PretendVM)
    monkeypatch.setattr(PretendVM, "started", [])
    monkeypatch.setattr(PretendVM, "most", 0)
    real = lab.image
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))  # no image is built there
    monkeypatch.setattr(lab, "image", lambda name: Path("base.qcow2") if name == "base" else real(name))
    monkeypatch.setattr(lab.shutil, "which", lambda program: f"/usr/bin/{program}")
    monkeypatch.setattr(lab.shutil, "disk_usage", lambda folder: collections.namedtuple("Usage", "free")(20 * GB))
    return tmp_path


def recorded(data):
    return sorted(json.loads((data / "tested.json").read_text()))


def test_report_of_a_good_run(data, capsys):
    assert lab.main(["try", "web-gone"]) == 0
    printed = capsys.readouterr()
    assert re.fullmatch(r"web-gone   3 variants   6 of 6 runs passed   [0-9]+ s\n", printed.out)
    assert printed.err == ""  # the counter is only for a terminal
    assert {vm.disk for vm in PretendVM.started} == {Path("base.qcow2")}


def test_report_of_a_bad_run(data, capsys, monkeypatch):
    def run(vm, line, seconds):
        if line == "end 3":
            return Result(3, "it went \x1b[2Jwrong\nand wrong again\n")
        return PretendMachine.run(vm, line, seconds)

    monkeypatch.setattr(PretendVM, "run", run)
    assert lab.main(["try", "web-bad"]) == 1
    text, _, last = capsys.readouterr().out.rstrip("\n").rpartition("\n")
    assert text == """\
web-bad   variant 2   FAILED at step 3, healthy machine (2 of 2 runs)
  line 2 of keep ended with 3:
    end 3
  output:
    it went \\x1b[2Jwrong
    and wrong again"""
    assert last.startswith("web-bad   3 variants   4 of 6 runs passed   ")


def test_a_failure_without_a_line_and_one_without_output(data, capsys):
    (data / "faults" / "web-bad.json").write_text(recipe("web-bad", symptom=["is site"]))
    assert lab.main(["try", "web-bad", "--variant", "1"]) == 1
    assert capsys.readouterr().out.startswith(
        "web-bad   variant 1   FAILED at step 3, healthy machine (2 of 2 runs)\n"
        "  symptom passed, but it must fail here\n"
        "web-bad   1 variant   0 of 2 runs passed   "
    )
    (data / "faults" / "web-bad.json").write_text(recipe("web-bad", setup=["is nothing"], keep=["is {{name}}{{code}}"]))
    assert lab.main(["try", "web-bad", "--variant", "1"]) == 1
    assert "  line 1 of setup ended with 1:\n    is nothing\n  output:\n    (nothing)\n" in capsys.readouterr().out


def test_a_failure_by_chance_is_still_a_failure(data, capsys, monkeypatch):
    """One of the two runs of variant 3 fails: exactly what the second run is for."""
    seen = []

    def run(vm, line, seconds):
        if line == "set c":
            seen.append(line)
            if len(seen) == 2:
                return Result(1, "")
        return PretendMachine.run(vm, line, seconds)

    monkeypatch.setattr(PretendVM, "run", run)
    assert lab.main(["try", "web-gone", "--record"]) == 1
    printed = capsys.readouterr().out
    assert "web-gone   variant 3   FAILED at step 2, setup (1 of 2 runs)\n" in printed
    assert "5 of 6 runs passed" in printed and recorded(data) == []


def test_a_machine_that_does_not_start(data, capsys, monkeypatch):
    def broken(vm):
        raise MachineError("it did not start within 120 seconds")

    monkeypatch.setattr(PretendVM, "__enter__", broken)
    assert lab.main(["try", "web-gone", "--variant", "2"]) == 1
    assert capsys.readouterr().out.startswith(
        "web-gone   variant 2   FAILED at step 1, start (2 of 2 runs)\n"
        "  the machine failed: it did not start within 120 seconds\n"
    )


@pytest.mark.parametrize("words, machines", [
    ([], 6), (["--once"], 3), (["--variant", "2"], 2), (["--variant", "3", "--once"], 1),
])
def test_every_variant_runs_twice(data, words, machines):
    assert lab.main(["try", "web-gone", *words]) == 0
    assert len(PretendVM.started) == machines
    assert not any(vm.on for vm in PretendVM.started)
    names = collections.Counter(name for vm in PretendVM.started for name in "abc" if f"set {name}" in vm.ran)
    assert set(names.values()) == {1 if "--once" in words else 2}  # a fresh machine for each run


@pytest.mark.parametrize("words, ids", [
    (["web-gone", "ssh-gone", "web-gone"], ["ssh-gone", "web-gone"]),
    (["--category", "ssh"], ["ssh-gone"]),
    (["--category", "web"], ["web-bad", "web-gone"]),
])
def test_what_is_tried(data, capsys, words, ids):
    lab.main(["try", "--once", *words])
    printed = capsys.readouterr().out
    assert sorted(re.findall(r"^(\S+)   3 variants", printed, re.MULTILINE)) == ids


def test_live_shows_one_run_after_the_other(data, capsys, monkeypatch):
    monkeypatch.setattr(lab.sys.stderr, "isatty", lambda: True)
    assert lab.main(["try", "web-gone", "ssh-gone", "--once", "--live"]) == 0
    assert PretendVM.most == 1 and len(PretendVM.started) == 6
    printed = capsys.readouterr()
    lines = printed.out.splitlines()
    assert [line for line in lines if line.startswith("=== ")] == [
        f"=== run {number} of 6: {id}, variant {variant} ==="
        for number, (id, variant) in enumerate([(id, variant) for id in ("web-gone", "ssh-gone") for variant in (1, 2, 3)], 1)
    ]
    assert lines.count("  PASSED") == 6 and lines.count("  step 7, repaired machine") == 6 and "    $ unset site" in lines
    report = next(number for number, line in enumerate(lines) if line.startswith("web-gone   3 variants   3 of 3 runs passed"))
    assert report < lines.index("=== run 4 of 6: ssh-gone, variant 1 ===")  # in order, nothing is mixed
    assert "runs done" not in printed.err  # the counter would stand in the middle of it


def test_live_shows_a_failure_and_records_only_what_passed(data, capsys):
    assert lab.main(["try", "web-bad", "web-gone", "--live", "--record"]) == 1
    printed = capsys.readouterr().out
    assert printed.count("  FAILED at step 3, healthy machine: line 2 of keep ended with 3\n") == 2
    assert "web-bad   variant 2   FAILED at step 3, healthy machine (2 of 2 runs)\n" in printed  # the normal report too
    assert recorded(data) == ["web-gone"]


def test_live_shows_a_machine_that_does_not_start(data, capsys, monkeypatch):
    def broken(vm):
        raise MachineError("it did not start within 120 seconds")

    monkeypatch.setattr(PretendVM, "__enter__", broken)
    assert lab.main(["try", "web-gone", "--variant", "1", "--once", "--live"]) == 1
    assert "  FAILED at step 1, start: the machine failed: it did not start within 120 seconds\n" in capsys.readouterr().out


def test_ctrl_c_stops_a_live_run(data, capsys, monkeypatch):
    def run(vm, line, seconds):
        vm.ended = threading.Event()
        os.kill(os.getpid(), signal.SIGINT)
        assert vm.ended.wait(5), "nobody stopped this machine"
        raise MachineError("it ended")

    monkeypatch.setattr(PretendVM, "run", run)
    monkeypatch.setattr(runner, "stop_all", lambda: [vm.ended.set() for vm in PretendVM.started])
    assert lab.main(["try", "web-gone", "--live"]) == 130
    assert len(PretendVM.started) == 1 and not PretendVM.started[0].on
    assert capsys.readouterr().err.endswith("lab: stopped, and every machine is deleted\n")


def test_all_and_the_summary(data, capsys):
    (data / "faults" / "time-screen.json").write_text(recipe("time-screen"))
    assert lab.main(["try", "--all", "--once"]) == 1
    assert len(PretendVM.started) == 12
    assert capsys.readouterr().out.endswith("\n3 of 4 recipes passed. Failed: web-bad\n")


WRONG = [  # (what is typed, what is said)
    ([], "say what to try"),
    (["web-gone", "--all"], "say what to try"),
    (["--all", "--category", "web"], "say what to try"),
    (["web-gome"], "unknown type: web-gome"),
    (["web-later"], "web-later has no recipe yet"),
    (["--category", "disk"], "no recipe yet in: disk"),
    (["web-gone", "--variant", "4"], "web-gone has the variants 1 to 3"),
    (["web-gone", "--variant", "0"], "web-gone has the variants 1 to 3"),
    (["web-gone", "--record", "--once"], "--record needs every variant twice"),
    (["web-gone", "--record", "--variant", "1"], "--record needs every variant twice"),
    (["time-screen"], "the desktop image is missing or older than the recipes: run"),
]


@pytest.mark.parametrize("words, message", WRONG)
def test_a_wrong_call_starts_nothing(data, capsys, words, message):
    assert lab.main(["try", *words]) == 2
    printed = capsys.readouterr()
    assert printed.err.startswith(f"lab: {message}") and printed.out == ""
    assert PretendVM.started == [] and recorded(data) == []


def test_a_mistake_in_a_recipe_starts_nothing(data, capsys):
    (data / "faults" / "web-gone.json").write_text(recipe("web-gone", fix=[]))
    assert lab.main(["try", "web-gone"]) == 2
    assert capsys.readouterr().err == "lab: web-gone: a fault needs fix\n" and PretendVM.started == []


@pytest.mark.parametrize("memory, disk, vm, machines", [
    (12_000_000, 20, "base", 4), (99_000_000, 999, "base", 4), (5_000_000, 20, "base", 2), (2_400_000, 20, "base", 1),
    (12_000_000, 16, "base", 3), (12_000_000, 5, "base", 1),  # each may fill its 4 GB, and 1 GB stays free
    (12_000_000, 20, "desktop", 3),  # 6 GB each
])
def test_how_many_at_once(data, monkeypatch, memory, disk, vm, machines):
    """At most four, and fewer if memory or disk space could run out. The first ones wait for each other, and then
    for one too many."""
    (data / "meminfo").write_text(f"MemFree: 100 kB\nMemAvailable: {memory} kB\n")
    monkeypatch.setattr(lab.shutil, "disk_usage", lambda folder: collections.namedtuple("Usage", "free")(disk * GB))
    monkeypatch.setattr(lab, "image", lambda name: Path(f"{name}.qcow2"))
    (data / "faults" / "web-gone.json").write_text(recipe("web-gone", vm=vm))
    together, too_many = threading.Barrier(machines), threading.Event()
    enter = PretendVM.__enter__

    def slow(vm):
        enter(vm)
        if vm in PretendVM.started[:machines]:
            together.wait(10)
            too_many.wait(0.3)
        else:
            too_many.set()
        return vm

    monkeypatch.setattr(PretendVM, "__enter__", slow)
    assert lab.main(["try", "web-gone"]) == 0
    assert PretendVM.most == machines and len(PretendVM.started) == 6


@pytest.mark.parametrize("words", [["try", "web-gone"], ["try", "web-gone", "--live"], ["selftest"]])
def test_too_little_memory(data, capsys, words):
    (data / "meminfo").write_text("MemFree: 8000000 kB\nMemAvailable: 2300000 kB\n")
    assert lab.main(words) == 2
    assert "less than 2.25 GB of memory is free" in capsys.readouterr().err and PretendVM.started == []


@pytest.mark.parametrize("words, needed", [
    (["try", "web-gone"], 5), (["try", "web-gone", "--live"], 5), (["selftest"], 5), (["build"], 10),
])
def test_too_little_disk_space(data, capsys, monkeypatch, words, needed):
    asked = []

    def usage(folder):
        asked.append(str(folder))
        return collections.namedtuple("Usage", "free")(needed * GB - 1)

    monkeypatch.setattr(lab.shutil, "disk_usage", usage)
    monkeypatch.setattr(lab, "build", lambda name: pytest.fail("it was built"))
    assert lab.main(words) == 2
    assert f"less than {needed} GB are free in {asked[0]}" in capsys.readouterr().err
    assert asked == [lab.tempfile.gettempdir()] and PretendVM.started == []


@pytest.mark.parametrize("words", [["try", "web-gone"], ["build"]])
def test_a_program_is_missing(data, capsys, monkeypatch, words):
    monkeypatch.setattr(lab.shutil, "which", lambda program: None if program == "genisoimage" else "/usr/bin/x")
    monkeypatch.setattr(lab, "build", lambda name: pytest.fail("it was built"))
    assert lab.main(words) == 2
    said = capsys.readouterr().err
    assert "genisoimage is missing" in said and "sudo apt install qemu-system-x86 qemu-utils genisoimage" in said


def test_the_image_is_missing(data, capsys, monkeypatch):
    def missing(name):
        raise NotBuilt(f"the {name} image is missing")

    monkeypatch.setattr(lab, "image", missing)
    assert lab.main(["try", "web-gone"]) == 2
    assert capsys.readouterr().err == "lab: the base image is missing\n" and PretendVM.started == []


def test_record(data, capsys):
    assert lab.main(["try", "web-gone", "web-bad"]) == 1
    assert recorded(data) == []  # not without --record
    assert lab.main(["try", "web-gone", "web-bad", "--record"]) == 1
    assert recorded(data) == ["web-gone"]  # only what passed
    assert "web-gone: recorded as tested\n" in capsys.readouterr().out
    assert tested.problems() == []


def test_record_stores_what_was_tested(data, monkeypatch):
    """Somebody saves the recipe again while its machines are running."""
    enter = PretendVM.__enter__

    def edit(vm):
        (data / "faults" / "web-gone.json").write_text(recipe("web-gone") + "\n")
        return enter(vm)

    monkeypatch.setattr(PretendVM, "__enter__", edit)
    assert lab.main(["try", "web-gone", "--record"]) == 0
    assert tested.problems() == ["web-gone: the recipe changed after its test"]


@pytest.fixture
def stoppable(data, monkeypatch):
    """Machines that run until stop_all ends them. The fourth starts so late that the first stop_all misses it."""
    stopped_once = threading.Event()
    others = threading.Barrier(4)

    def enter(vm):
        PretendVM.started.append(vm)
        vm.ended = threading.Event()
        if vm in PretendVM.started[:4]:
            others.wait(10)
        if vm in PretendVM.started[3:4]:
            stopped_once.wait(5)
        vm.on = True
        return vm

    def run(vm, line, seconds):
        if vm is PretendVM.started[0]:
            vm.fail()
        assert vm.ended.wait(5), "nobody stopped this machine"
        raise MachineError("it ended")

    def stop_all():
        for vm in tuple(PretendVM.started):
            if vm.on:
                vm.ended.set()
        stopped_once.set()
        os.kill(os.getpid(), signal.SIGINT)  # an impatient person presses Ctrl+C again

    monkeypatch.setattr(PretendVM, "__enter__", enter)
    monkeypatch.setattr(PretendVM, "run", run)
    monkeypatch.setattr(runner, "stop_all", stop_all)
    return data


def test_ctrl_c_stops_every_machine(stoppable, capsys, monkeypatch):
    monkeypatch.setattr(PretendVM, "fail", lambda vm: os.kill(os.getpid(), signal.SIGINT), raising=False)
    before = signal.getsignal(signal.SIGINT)
    assert lab.main(["try", "web-gone", "--record"]) == 130
    assert len(PretendVM.started) == 4  # the two that waited for their turn never started
    assert all(vm.ended.is_set() and not vm.on for vm in PretendVM.started)
    assert capsys.readouterr().err.endswith("lab: stopped, and every machine is deleted\n") and recorded(stoppable) == []
    assert signal.getsignal(signal.SIGINT) is before


@pytest.fixture
def signals():
    """Whatever a test does with them, the next one finds them as before."""
    before = {number: signal.getsignal(number) for number in lab.SIGNALS}
    yield before
    for number, handler in before.items():
        signal.signal(number, handler)


@pytest.mark.parametrize("first", lab.SIGNALS)
def test_only_the_first_ctrl_c_counts(signals, first):
    """A second one could stop the cleaning up halfway, and the folder of a machine would stay."""
    for number in lab.SIGNALS:
        signal.signal(number, lab._stop_once)
    cleaned = False
    with pytest.raises(KeyboardInterrupt):
        try:
            os.kill(os.getpid(), first)
            pytest.fail("it went on")
        finally:
            for number in lab.SIGNALS:
                os.kill(os.getpid(), number)
            cleaned = True
    assert cleaned


def test_the_command_listens_to_every_signal(signals, monkeypatch, capsys):
    monkeypatch.setattr(lab.sys, "argv", ["lab", "--help"])
    with pytest.raises(SystemExit):
        runpy.run_path(lab.__file__, run_name="__main__")
    assert {signal.getsignal(number).__name__ for number in lab.SIGNALS} == {"_stop_once"}


def test_an_error_of_the_lab_itself_stops_every_machine(stoppable, monkeypatch):
    def fail(vm):
        raise OSError("no space left on device")

    monkeypatch.setattr(PretendVM, "fail", fail, raising=False)
    with pytest.raises(OSError, match="no space left"):
        lab.main(["try", "web-gone"])
    first, *others = PretendVM.started
    assert not first.on and all(vm.ended.is_set() and not vm.on for vm in others)  # the first one ended by itself
    assert len(PretendVM.started) <= 5  # a fifth may take the place of the first before everything stops


def test_ctrl_c_while_the_machines_are_being_started(data, monkeypatch):
    """Then Python's pool may lose sight of a thread that already started a machine."""
    running = threading.Event()

    class Interrupted(runner.ThreadPoolExecutor):
        def submit(self, *args):
            super().submit(*args)
            assert running.wait(10)
            self._threads.clear()
            raise KeyboardInterrupt

    def run(vm, line, seconds):
        vm.ended = threading.Event()
        running.set()
        assert vm.ended.wait(5), "nobody stopped this machine"
        raise MachineError("it ended")

    monkeypatch.setattr(runner, "ThreadPoolExecutor", Interrupted)
    monkeypatch.setattr(PretendVM, "run", run)
    monkeypatch.setattr(runner, "stop_all", lambda: [vm.ended.set() for vm in PretendVM.started])
    assert lab.main(["try", "web-gone"]) == 130
    assert len(PretendVM.started) == 1 and PretendVM.started[0].ended.is_set() and not PretendVM.started[0].on


def test_selftest(data, capsys, monkeypatch):
    def checks(*found):
        return [selftest.Check(f"check {number}", lambda vm, one=one: one) for number, one in enumerate(found)]

    monkeypatch.setattr(selftest, "CHECKS", checks(None, None))
    assert lab.main(["selftest"]) == 0
    printed = capsys.readouterr().out
    assert sorted(printed.splitlines()[:2]) == ["ok    check 0", "ok    check 1"]
    assert printed.endswith("\n2 of 2 checks are ok\n")
    assert [vm.disk for vm in PretendVM.started] == [Path("base.qcow2")] * 2

    monkeypatch.setattr(selftest, "CHECKS", checks(None, "it \x1b[2Jpassed"))
    assert lab.main(["selftest"]) == 1
    printed = capsys.readouterr().out
    assert "FAIL  check 1: it \\x1b[2Jpassed\n" in printed and "1 of 2 checks are ok" in printed


def test_selftest_counts_a_machine_that_fails(data, capsys, monkeypatch):
    def fail(vm):
        raise MachineError("it ended")

    monkeypatch.setattr(selftest, "CHECKS", [selftest.Check("check 1", fail)])
    assert lab.main(["selftest"]) == 1
    assert "FAIL  check 1: the machine failed: it ended\n" in capsys.readouterr().out


@pytest.fixture
def looks(data, monkeypatch):
    """A person at a terminal. `looks` holds what each shell was: its machine's options, facts and terminal."""
    looks = []

    class OpenVM(PretendVM):
        def __init__(self, disk, **options):
            super().__init__(disk)
            self.options = options

        def shell(self, *terminal):
            looks.append((self.options, set(self.facts), terminal))

    monkeypatch.setattr(lab, "VM", OpenVM)
    monkeypatch.setattr(lab, "_raw", lambda keyboard: contextlib.nullcontext())
    monkeypatch.setattr(lab.os, "isatty", lambda file: True)
    monkeypatch.setattr(lab.shutil, "get_terminal_size", lambda: os.terminal_size((111, 33)))
    monkeypatch.setenv("TERM", "xterm-256color")
    return looks


@pytest.mark.parametrize("words, facts", [
    ([], {"a"}), (["--at", "healthy"], {"a", "site"}), (["--at", "repaired", "--variant", "2"], {"b", "site"}),
])
def test_open(looks, capsys, words, facts):
    assert lab.main(["open", "web-gone", *words]) == 0
    assert looks == [({"terminal": True, "most_seconds": 28_800}, facts, (0, 1, "xterm-256color", 33, 111))]
    printed = capsys.readouterr().out
    moment = words[1] if words else "broken"
    assert f"You are root in the {moment} machine. `exit` or Ctrl+] deletes it." in printed
    assert printed.endswith("The machine is deleted.\n") and not PretendVM.started[0].on


def test_open_shows_a_failure_and_still_lets_you_look(data, looks, capsys):
    (data / "faults" / "web-gone.json").write_text(recipe("web-gone", inject=["unset site", "end 4"]))
    assert lab.main(["open", "web-gone"]) == 0
    assert "Step 4, inject, went wrong:\n  line 2 of inject ended with 4:\n    end 4\n" in capsys.readouterr().out
    assert len(looks) == 1


@pytest.mark.parametrize("words, message", [
    (["web-gome"], "unknown type: web-gome"), (["web-gone", "--variant", "4"], "web-gone has the variants 1 to 3"),
    (["web-trap", "--at", "repaired"], "web-trap is a trap: there is nothing to repair"),
])
def test_a_wrong_open_starts_nothing(data, looks, capsys, words, message):
    trap = json.loads(recipe("web-trap", fix=[], check=[]))
    (data / "faults" / "web-trap.json").write_text(json.dumps(trap))
    catalog = (data / "catalog.json").read_text().replace("\n]}", ",\n" + json.dumps({**entry("web-trap"), "kind": "trap"}) + "\n]}")
    (data / "catalog.json").write_text(catalog)
    assert lab.main(["open", *words]) == 2
    assert capsys.readouterr().err == f"lab: {message}\n" and PretendVM.started == []


def test_open_needs_a_terminal(looks, capsys, monkeypatch):
    monkeypatch.setattr(lab.os, "isatty", lambda file: file == 0)
    assert lab.main(["open", "web-gone"]) == 2
    assert "open needs a terminal" in capsys.readouterr().err and PretendVM.started == []


def test_the_terminal_is_as_before_afterwards():
    ours, theirs = os.openpty()
    before = termios.tcgetattr(theirs)
    with pytest.raises(MachineError), lab._raw(theirs):
        assert not termios.tcgetattr(theirs)[3] & (termios.ECHO | termios.ISIG)  # Ctrl+C goes into the machine
        raise MachineError("it ended")
    assert termios.tcgetattr(theirs) == before
    os.close(ours)
    os.close(theirs)


def test_build(data, capsys, monkeypatch):
    built = []

    def image(name):
        if name not in built:
            raise NotBuilt("build it")
        return Path(f"/cache/{name}.qcow2")

    monkeypatch.setattr(lab, "image", image)
    monkeypatch.setattr(lab, "build", lambda name: built.append(name) or Path(f"/cache/{name}.qcow2"))
    assert lab.main(["build"]) == 0 and built == ["base", "desktop"]
    ready = "base: ready, /cache/base.qcow2\ndesktop: ready, /cache/desktop.qcow2\n"
    assert capsys.readouterr().out == ready
    assert lab.main(["build"]) == 0 and built == ["base", "desktop"]  # nothing is downloaded twice
    assert capsys.readouterr().out == ready
    assert lab.main(["build", "desktop"]) == 0 and built == ["base", "desktop", "desktop"]  # unless a person names it


@pytest.mark.parametrize("error, code", [(NotBuilt("download it"), 2), (MachineError("building failed at: x"), 1)])
def test_a_build_that_fails(data, capsys, monkeypatch, error, code):
    def build(name):
        raise error

    monkeypatch.setattr(lab, "build", build)
    assert lab.main(["build"]) == code
    assert capsys.readouterr().err == f"lab: {error}\n"


def test_a_person_who_waits_sees_a_counter(data, capsys, monkeypatch):
    monkeypatch.setattr(lab.sys.stderr, "isatty", lambda: True)
    assert lab.main(["try", "web-gone", "--once"]) == 0
    printed = capsys.readouterr()
    clear = "\r\x1b[K"
    assert printed.err == f"{clear}{clear}1 of 3 runs done{clear}{clear}2 of 3 runs done{clear}{clear}"
    assert "\x1b" not in printed.out


def test_the_time_is_of_one_recipe(data, capsys, monkeypatch):
    """The second recipe waits for the first, and that is not its fault. The pretend clock: 100 s for each machine."""
    clock = types.SimpleNamespace(monotonic=lambda: 100 * len(PretendVM.started), sleep=time.sleep)
    monkeypatch.setattr(runner, "time", clock)
    (data / "meminfo").write_text("MemAvailable: 2500000 kB\n")  # one machine at a time
    assert lab.main(["try", "web-gone", "ssh-gone", "--once"]) == 0
    printed = capsys.readouterr().out
    assert re.findall(r"^(\S+) .*passed   (.*)$", printed, re.MULTILINE) == [("web-gone", "5 min 0 s"), ("ssh-gone", "5 min 0 s")]


@pytest.mark.parametrize("seconds, text", [(0.4, "0 s"), (59.4, "59 s"), (100, "1 min 40 s"), (3_600, "60 min 0 s")])
def test_a_time(seconds, text):
    assert lab._time(seconds) == text
