"""The small program inside the VM (Phase 4 design §7). Here it only gets harmless lines, and it never starts by itself."""

import json
import os
import select
import signal
import subprocess
import sys
import threading
import time
import tty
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


@pytest.fixture
def terminal(monkeypatch, tmp_path):
    """Type into the shell of `lab open`, and get its answer and all it printed. The channel is a pretend one.

    talk(keys, "text", more keys): as a person does it, the later keys are typed when the text shows on the screen."""
    monkeypatch.setitem(inside.ENVIRONMENT, "HOME", str(tmp_path))
    (tmp_path / ".bash_profile").write_text("PS1='your turn> '\n")
    ours, theirs = os.openpty()
    tty.setraw(theirs)
    answers = []

    def talk(keys, *later):
        look = lambda: answers.append(inside.shell("xterm", 33, 111, port=os.ttyname(theirs)))
        shell = threading.Thread(target=look, daemon=True)
        shell.start()
        os.write(ours, keys)
        printed, seen, deadline = b"", 0, time.monotonic() + 20
        while shell.is_alive() or select.select([ours], [], [], 0.1)[0]:
            assert time.monotonic() < deadline, f"it hangs after {printed!r}"
            if select.select([ours], [], [], 0.1)[0]:
                printed += os.read(ours, 65_536)
            if later and later[0].encode() in printed[seen:]:
                seen = len(printed)
                os.write(ours, later[1])
                later = later[2:]
        return answers[-1], printed.decode()

    yield talk
    os.close(ours)
    os.close(theirs)


def test_the_shell_is_a_real_terminal(terminal):
    answer, printed = terminal(b"stty size; tty; echo $TERM $((40 + 2)); pwd\nexit 3\n")
    assert answer == {"code": 3, "output": ""}
    assert "33 111" in printed and "/dev/pts/" in printed and "xterm 42" in printed


def test_ctrl_c_in_the_shell_ends_only_the_command(terminal):
    start = time.monotonic()
    # One program that says when it runs. Between two commands, a shell keeps Ctrl+C until the second one has ended
    running = f"{sys.executable} -c \"import time; print('go' + '2', flush=True); time.sleep(30)\"\n".encode()
    answer, printed = terminal(running, "go2\r", b"\x03", "your turn> ", b"echo still $((40 + 2))\nexit\n")
    assert "still 42" in printed and time.monotonic() - start < 10


def test_the_last_lines_before_exit_are_shown(terminal):
    _, printed = terminal(b"exec seq 3000\n")
    assert printed.endswith("2999\r\n3000\r\n")


def test_what_waits_when_the_shell_has_ended_is_shown():
    """One read doesn't get all that a terminal holds."""
    (screen, program), (person, port) = os.openpty(), os.openpty()
    tty.setraw(program)
    tty.setraw(port)
    ended = os.pipe()
    os.close(ended[1])  # now the other end is ready to read, like the pidfd of a shell that has ended
    shown = bytearray()

    def read():
        while len(shown) < 12_000 and select.select([person], [], [], 2)[0]:
            shown.extend(os.read(person, 65_536))

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    threading.Thread(target=os.write, args=(program, b"x" * 12_000), daemon=True).start()
    with open(os.ttyname(port), "r+b", buffering=0) as channel:
        select.select([screen], [], [], 5)
        inside._connect(screen, channel, ended[0])
    reader.join(10)
    assert len(shown) == 12_000
    for fd in (screen, program, person, port, ended[0]):
        os.close(fd)


def test_the_shell_ends_although_a_program_goes_on_printing(terminal):
    start = time.monotonic()
    answer, _ = terminal(b"(while sleep 0.01; do echo noise || exit; done) & exit 0\n")  # it ends with its terminal
    assert answer["code"] == 0 and time.monotonic() - start < 4


def test_a_shell_can_be_asked_for(monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(inside, "shell", lambda **words: asked.append(words) or {"code": 0, "output": ""})
    monkeypatch.setattr(inside, "run", lambda line, seconds: (_ for _ in ()).throw(EOFError))  # how this test ends it
    monkeypatch.setattr(inside, "BOOT_FILE", str(tmp_path / "boot"))
    (tmp_path / "boot").write_text("boot-1\n")
    ours, theirs = os.openpty()
    tty.setraw(theirs)
    serve = lambda: pytest.raises(EOFError, inside.serve, "linux-ai-1", os.ttyname(theirs))
    serving = threading.Thread(target=serve, daemon=True)
    serving.start()
    lines = os.fdopen(ours, "r+b", buffering=0)
    assert json.loads(lines.readline()) == {"ready": "linux-ai-1", "boot": "boot-1"}
    lines.write(b'{"id": 7, "terminal": {"term": "xterm", "rows": 24, "columns": 80}}\n')
    assert json.loads(lines.readline()) == {"id": 7, "code": 0, "output": ""}
    assert asked == [{"term": "xterm", "rows": 24, "columns": 80}]
    lines.write(b'{"id": 8, "line": "true", "seconds": 1}\n')  # and it goes on with normal lines
    serving.join(5)
    assert not serving.is_alive()
    lines.close()
    os.close(theirs)
