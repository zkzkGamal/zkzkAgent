"""The small program inside the VM (Phase 4 design §7). Here it only gets harmless lines, and it never starts by itself."""

import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from data_engine.lab import inside

PROGRAM = Path(inside.__file__)


def test_it_refuses_to_run_on_this_computer():
    ran = subprocess.run([sys.executable, str(PROGRAM)], capture_output=True, text=True, timeout=10)
    assert (ran.returncode, ran.stdout) == (1, "")
    assert ran.stderr == "vm-helper: this is not a machine of the lab\n"


def test_only_the_lab_s_mark_counts(tmp_path):
    serial = tmp_path / "serial"
    for text, wanted in (("linux-ai-0123\n", "linux-ai-0123"), ("PF2ABCDE\n", None), ("", None), ("x linux-ai-1\n", None)):
        serial.write_text(text)
        assert inside.lab_serial(str(serial)) == wanted
    assert inside.lab_serial(str(tmp_path / "missing")) is None


def test_it_shows_under_its_own_name():
    """In `top` it must not look like some unknown Python program."""
    code = "from data_engine.lab import inside; inside.take_name(); print(open('/proc/self/comm').read(), end='')"
    ran = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=PROGRAM.parents[2], timeout=10)
    assert ran.stdout == "vm-helper\n"


def test_it_waits_for_its_channel(tmp_path):
    port = tmp_path / "port"
    assert not inside.wait_for(str(port), 0.2)
    threading.Timer(0.3, port.touch).start()
    assert inside.wait_for(str(port), 5)


def test_a_line_runs_in_bash():
    assert inside.run("[[ a == a ]] && echo one; echo two >&2; exit 3", 10) == {"code": 3, "output": "one\ntwo\n"}
    assert inside.run("kill -TERM $$", 10)["code"] == 128 + signal.SIGTERM  # as a shell shows it


def test_a_line_sees_a_normal_root_environment():
    seen = dict(line.split("=", 1) for line in inside.run("env", 10)["output"].splitlines())
    assert {name: seen.get(name) for name in ("HOME", "USER", "LANG")} == {"HOME": "/root", "USER": "root", "LANG": "C.UTF-8"}
    assert seen["PATH"].split(":")[0] == "/usr/local/sbin"
    assert inside.run("pwd; cat", 10) == {"code": 0, "output": "/\n"}  # and it gets no input


def test_a_background_program_is_not_waited_for():
    start = time.monotonic()
    ran = inside.run("sleep 30 & echo $!", 10)  # the sleep keeps the output open
    assert ran["code"] == 0 and time.monotonic() - start < 2
    sleep = int(ran["output"])
    os.kill(sleep, 0)  # it is still running, as on a real machine
    os.kill(sleep, signal.SIGKILL)


def test_a_background_program_that_never_stops_printing(monkeypatch):
    pipe, ended = os.pipe(), os.pipe()
    os.close(ended[1])  # now the other end is ready to read, like the pidfd of a line that has ended
    reads = []

    def never_dry(fd, size):
        reads.append(fd)
        assert len(reads) < 100, "it reads for ever"
        return b"y" * size

    output = inside._Output(pipe[0])
    with monkeypatch.context() as patch:
        patch.setattr(os, "read", never_dry)
        assert output.read_until(ended[0], time.monotonic() + 5)
    assert len(reads) <= 3 and output.open
    for fd in (*pipe, ended[0]):
        os.close(fd)


def test_a_background_program_may_go_on_printing(tmp_path):
    done = tmp_path / "done"
    inside.run(f"(sleep 0.3; yes | head -c 1M && touch {done}) &", 10)  # more than a pipe holds
    for _ in range(50):
        if done.exists():
            return
        time.sleep(0.1)
    pytest.fail("it was stopped, or it waits for somebody who reads")


def test_long_output_keeps_its_end():
    ran = inside.run("yes | head -c 100M; echo the end", 30)
    assert len(ran["output"]) == 4_000
    assert ran["output"].endswith("y\ny\nthe end\n")


def test_bytes_that_are_not_text():
    assert inside.run(r"printf '\377\376ok'", 10)["output"] == "\ufffd\ufffdok"


def test_a_line_that_takes_too_long():
    mark = f"31.{os.getpid()}"  # only this run's sleeps count
    start = time.monotonic()
    ran = inside.run(f"echo started; sleep {mark} | sleep {mark}", 0.5)
    assert ran == {"note": "no answer after 0.5 seconds", "output": "started\n"}
    assert time.monotonic() - start < 3
    assert subprocess.run(["pgrep", "-f", f"^sleep {mark}$"], capture_output=True).stdout == b""  # its children too


def test_an_endless_line_does_not_fill_the_memory():
    ran = inside.run("yes", 0.5)
    assert ran["note"] == "no answer after 0.5 seconds" and len(ran["output"]) == 4_000
