"""The small program inside a VM of the lab: it runs the lines that the host sends (Phase 4 design §7).

It is copied into the VM as one file and runs there as root, so it imports only
the standard library. It listens on a private channel of QEMU, needs no network
and no login, and writes nothing to the log. It refuses to run on any machine
that doesn't have the lab's serial number, so it can never break a real one.
"""

from __future__ import annotations

import fcntl
import json
import os
import selectors
import signal
import struct
import subprocess  # nosec B404
import sys
import termios
import threading
import time

MARK = "linux-ai-"  # how the serial number of every machine of the lab starts
SERIAL_FILE = "/sys/class/dmi/id/product_serial"
BOOT_FILE = "/proc/sys/kernel/random/boot_id"
PORT = "/dev/virtio-ports/linux-ai.lab"
SHELL_PORT = "/dev/virtio-ports/linux-ai.shell"  # only for `lab open`
MOST_CHARS = 4_000  # of a line's output; the end is kept, because that's where the reason stands

ENVIRONMENT = {
    "HOME": "/root", "USER": "root", "LOGNAME": "root", "SHELL": "/bin/bash", "LANG": "C.UTF-8",
    "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
}


def lab_serial(file: str = SERIAL_FILE) -> str | None:
    """This machine's serial number if it is one of the lab, else None."""
    try:
        with open(file, encoding="utf-8") as text:
            serial = text.read().strip()
    except OSError:
        return None
    return serial if serial.startswith(MARK) else None


def run(line: str, seconds: float) -> dict[str, object]:
    """Run one line in its own `bash -c`: its exit code, or a note if it takes too long, and the end of its output."""
    # Running any line that the host sends is the purpose of this program: see main() for where it may.
    process = subprocess.Popen(  # nosec B603 B607
        ["bash", "-c", line], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        env=ENVIRONMENT, cwd="/", start_new_session=True,
    )
    output = _Output(process.stdout.fileno())
    ended = os.pidfd_open(process.pid)
    try:
        in_time = output.read_until(ended, time.monotonic() + seconds)
    finally:
        os.close(ended)
    if not in_time:
        os.killpg(process.pid, signal.SIGKILL)
    code = process.wait()
    text = output.text()
    if output.open:  # a program in the background still has it: read on, or that program would hang one day
        threading.Thread(target=output.read_to_the_end, args=(process,), daemon=True).start()
    else:
        process.stdout.close()
    if not in_time:
        return {"note": f"no answer after {seconds:g} seconds", "output": text}
    return {"code": code if code >= 0 else 128 - code, "output": text}  # ended by a signal: as a shell shows it


class _Output:
    """The end of what comes out of a pipe."""

    def __init__(self, pipe: int) -> None:
        self._pipe = pipe
        self._kept = bytearray()
        self.open = True
        os.set_blocking(pipe, False)

    def read_until(self, ended: int, deadline: float) -> bool:
        """Read until the process behind `ended` ends, and then what is left. False if the time is up first."""
        with selectors.DefaultSelector() as selector:
            selector.register(self._pipe, selectors.EVENT_READ)
            selector.register(ended, selectors.EVENT_READ)
            while True:
                left = deadline - time.monotonic()
                if left <= 0:
                    return False
                ready = {key.fd for key, _ in selector.select(left)}
                if self._pipe in ready:
                    self._read()
                    if not self.open:
                        selector.unregister(self._pipe)
                if ended in ready:
                    # What it printed is still in the pipe, and one read takes all that a pipe holds. The second
                    # one sees whether it's the end. No more: a background program could go on for ever.
                    self._read()
                    self._read()
                    return True

    def _read(self) -> None:
        """Read once, if there is something to read now."""
        if not self.open:
            return
        try:
            chunk = os.read(self._pipe, 65_536)
        except BlockingIOError:
            return
        self.open = bool(chunk)
        self._kept += chunk
        del self._kept[: -4 * MOST_CHARS]  # a character has at most 4 bytes

    def read_to_the_end(self, process: subprocess.Popen[bytes]) -> None:
        os.set_blocking(self._pipe, True)
        while os.read(self._pipe, 65_536):
            pass
        process.stdout.close()

    def text(self) -> str:
        return self._kept.decode("utf-8", errors="replace")[-MOST_CHARS:]


def shell(term: str, rows: int, columns: int, port: str = SHELL_PORT) -> dict[str, object]:
    """A root shell for a person who looks around, with a terminal of its own. Its keys and its screen are on `port`."""
    ours, theirs = os.openpty()
    fcntl.ioctl(theirs, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))
    with open(port, "r+b", buffering=0) as channel:
        process = subprocess.Popen(  # nosec B603 B607
            ["setsid", "--ctty", "bash", "--login"], stdin=theirs, stdout=theirs, stderr=theirs,
            env={**ENVIRONMENT, "TERM": term}, cwd=ENVIRONMENT["HOME"],
        )
        os.close(theirs)
        ended = os.pidfd_open(process.pid)
        try:
            _connect(ours, channel, ended)
        finally:
            os.close(ended)
            os.close(ours)
    return {"code": process.wait(), "output": ""}


def _connect(terminal: int, channel, ended: int) -> None:
    """Carry keys to the terminal and its screen back, until the program behind `ended` ends."""
    with selectors.DefaultSelector() as selector:
        for file in (terminal, channel, ended):
            selector.register(file, selectors.EVENT_READ)
        ready = []
        while ended not in ready:
            ready = [key.fileobj for key, _ in selector.select()]
            if terminal in ready and not _show(terminal, channel):
                selector.unregister(terminal)
            if channel in ready:
                keys = channel.read(4_096)
                if keys:
                    os.write(terminal, keys)
                else:
                    time.sleep(0.05)  # nobody is there on the other side
    with selectors.DefaultSelector() as selector:  # the last lines may still be on their way
        selector.register(terminal, selectors.EVENT_READ)
        deadline = time.monotonic() + 1  # no longer: a background program could go on for ever
        while time.monotonic() < deadline and selector.select(0.1) and _show(terminal, channel):
            pass


def _show(terminal: int, channel) -> bool:
    """Send on what is on the screen now. False if no program has it open any more."""
    try:
        _write(channel, os.read(terminal, 65_536))
    except OSError:
        return False
    return True


def take_name(name: str = "vm-helper") -> None:
    """Show under this name in `ps` and `top`, instead of as python3."""
    with open("/proc/self/comm", "w", encoding="ascii") as comm:
        comm.write(name)


def wait_for(file: str, seconds: float) -> bool:
    """Wait until `file` is there: this program starts so early that its channel may still be missing."""
    deadline = time.monotonic() + seconds
    while not os.path.exists(file):
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


def serve(serial: str, port: str = PORT) -> None:
    """Say that this machine is ready, then run what the host sends, one line after the other."""
    with open(BOOT_FILE, encoding="utf-8") as boot, open(port, "r+b", buffering=0) as channel:
        _send(channel, {"ready": serial, "boot": boot.read().strip()})
        waiting = b""
        while True:
            chunk = channel.read(65_536)
            if not chunk:
                time.sleep(0.05)  # nobody is there on the other side
                continue
            *requests, waiting = (waiting + chunk).split(b"\n")
            for request in map(json.loads, requests):
                did = shell(**request["terminal"]) if "terminal" in request else run(request["line"], request["seconds"])
                _send(channel, {"id": request["id"], **did})


def _send(channel, answer: dict[str, object]) -> None:
    _write(channel, json.dumps(answer).encode() + b"\n")


def _write(channel, data: bytes) -> None:
    left = memoryview(data)
    while left:
        left = left[channel.write(left):]


def main() -> int:
    serial = lab_serial()
    if serial is None:
        print("vm-helper: this is not a machine of the lab", file=sys.stderr)
        return 1
    take_name()
    if not wait_for(PORT, 60):
        print("vm-helper: the channel is missing", file=sys.stderr)
        return 1
    serve(serial)
    return 0


if __name__ == "__main__":
    sys.exit(main())
