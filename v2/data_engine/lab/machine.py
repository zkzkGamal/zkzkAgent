"""A throwaway virtual machine (Phase 4 design §7 and §8). The only code of the lab that starts a program here.

It starts two kinds: QEMU, and the tools that make its disks. A line of a recipe
is never one of them: it is only written into a pipe that leads into the VM,
where lab/inside.py runs it.
"""

from __future__ import annotations

import json
import os
import secrets
import selectors
import shutil
import signal
import subprocess  # nosec B404
import tempfile
import threading
import time
from pathlib import Path

from data_engine.lab.case import MachineError, Result

TOOLS = ("qemu-img", "genisoimage")
MEMORY = 2_048  # MB of each machine
START_SECONDS = 120  # until it is ready, at a start and after a restart
SETTLE_SECONDS = 60  # until startup is complete. Some faults make that hang on purpose, so then we go on
GRACE_SECONDS = 30  # on top of a line's own limit, which is watched inside the VM
OFF_SECONDS = 60
GONE_SECONDS = 5  # until a killed machine has disappeared; it takes a tenth of a second
LEAVE = b"\x1d"  # Ctrl+], as in `virsh console`: a way out of the shell that works in any program
MOST_BYTES = 1_000_000  # of one answer: the VM is not trusted

_running: set[VM] = set()


def tool(*argv: str) -> None:
    """Run one of TOOLS. Raises MachineError with its own words if it fails."""
    if argv[0] not in TOOLS:
        raise ValueError(f"{argv[0]} is not a tool of the lab")
    ran = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True)  # nosec B603
    if ran.returncode != 0:
        raise MachineError(f"{argv[0]}: {ran.stderr.strip()}")


def command(vm: VM) -> list[str]:
    """How QEMU is started. Closed off: no way to this computer or the internet, and no shared folder."""
    words = [
        "timeout", "--signal=KILL", str(vm.most_seconds),  # if the lab itself is killed, its machines end too
        "qemu-system-x86_64", "-enable-kvm", "-cpu", "host", "-m", str(MEMORY), "-smp", "2",
        "-nic", f"user,model=virtio-net-pci,restrict={'off' if vm.internet else 'on'}",
        "-sandbox", "on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny",
        "-smbios", f"type=1,serial={vm.serial}",
        "-device", "virtio-serial", "-chardev", f"pipe,id=lab,path={vm.folder}/lab",
        "-device", "virtserialport,chardev=lab,name=linux-ai.lab",
        # A home computer has a screen and a sound card. Nobody sees or hears these
        "-display", "none", "-vga", "none", "-device", "virtio-vga",
        "-audiodev", "none,id=sound", "-device", "intel-hda", "-device", "hda-duplex,audiodev=sound",
        "-monitor", "none", "-serial", f"file:{vm.folder}/console.log",
        # While an image is made, the space of a deleted file is given back, so the image stays small
        "-drive", f"file={vm.folder}/disk.qcow2,if=virtio,format=qcow2{',discard=unmap' if vm.internet else ''}",
    ]
    if vm.terminal:
        words += ["-chardev", f"pipe,id=shell,path={vm.folder}/shell"]
        words += ["-device", "virtserialport,chardev=shell,name=linux-ai.shell"]
    if vm.cd is not None:
        words += ["-drive", f"file={vm.cd},if=virtio,format=raw,readonly=on"]
    return words


def stop_all() -> None:
    """End every VM of this process, also while another thread waits for its answer."""
    for vm in tuple(_running):
        vm.stop()


class VM:
    """A fresh machine with a copy of `disk`, deleted at the end of its `with` block. One thread uses it.

    `internet` is only for building an image. `size` makes its disk larger, such as "4G". `terminal` is for `shell`.
    """

    def __init__(
        self, disk: Path, cd: Path | None = None, internet: bool = False, size: str | None = None,
        most_seconds: int = 1_800, terminal: bool = False,
    ) -> None:
        self.disk, self.cd, self.internet, self.size, self.most_seconds = disk, cd, internet, size, most_seconds
        self.terminal = terminal
        self.serial = f"linux-ai-{secrets.token_hex(8)}"
        self.boot = ""
        self.folder: Path | None = None
        self.process: subprocess.Popen[bytes] | None = None
        self._stopped = False
        self._lock = threading.Lock()  # stop_all may come from another thread
        self._number = 0
        self._waiting = b""

    def __enter__(self) -> VM:
        if os.geteuid() == 0:
            raise MachineError("the lab must not run as root")
        self.folder = Path(tempfile.mkdtemp(prefix="linux-ai-lab-"))
        _running.add(self)
        try:
            self._start()
            self.boot = self._ready(f"it did not start within {START_SECONDS} seconds")
            self._settle()
        except BaseException:  # also Ctrl+C
            self.stop()
            raise
        return self

    def __exit__(self, *_: object) -> None:
        self.stop()
        for file in (*self._pipes.values(), self._ended):  # not in stop: another thread may still be waiting on them
            file.close()

    def run(self, line: str, seconds: float) -> Result:
        """Run one line inside the VM, as root in its own `bash -c`."""
        number = self._send(line=line, seconds=seconds)
        deadline = time.monotonic() + seconds + GRACE_SECONDS
        while True:
            answer = self._next(deadline)
            if answer is None:
                raise MachineError("it did not answer")
            if "ready" in answer and answer.get("boot") == self.boot:
                raise MachineError("the line ended vm-helper, the lab's own program in the VM")
            if "ready" in answer:
                raise MachineError("it restarted on its own")
            if answer.get("id") == number:
                return _result(answer)

    def restart(self) -> None:
        """Really restart it, and wait until it is ready again."""
        self._send(line="systemctl reboot --no-block", seconds=10)
        self.boot = self._ready("it did not come back after a restart")
        self._settle()

    def power_off(self, save_as: Path) -> None:
        """Shut it down properly and keep its disk, for building an image."""
        self._send(line="systemctl poweroff --no-block", seconds=10)
        try:
            self.process.wait(OFF_SECONDS)
        except subprocess.TimeoutExpired:
            raise MachineError("it did not power off") from None
        shutil.move(self.folder / "disk.qcow2", save_as)
        self.stop()

    def shell(self, keyboard: int, screen: int, term: str, rows: int, columns: int) -> None:
        """Connect a terminal to a root shell in the VM, until the shell ends or LEAVE is typed.

        After a restart there is a new shell. The VM needs `terminal=True`.
        """
        terminal = {"term": term, "rows": rows, "columns": columns}
        number = self._send(terminal=terminal)
        keys_to, screen_from = self._pipes["shell.in"], self._pipes["shell.out"]
        with selectors.DefaultSelector() as selector:
            for file in (keyboard, screen_from, self._from, self._ended):
                selector.register(file, selectors.EVENT_READ)
            while True:
                ready = [key.fileobj for key, _ in selector.select()]
                if screen_from in ready:
                    left = memoryview(screen_from.read(65_536))
                    while left:
                        left = left[os.write(screen, left):]
                elif self._from in ready:  # only when everything is on the screen
                    answer = self._next(time.monotonic() + GRACE_SECONDS) or {}
                    if "ready" in answer:
                        self.boot = str(answer.get("boot"))
                        number = self._send(terminal=terminal)
                    elif answer.get("id") == number:
                        return
                elif self._ended in ready:  # it was switched off
                    return
                if keyboard in ready:
                    keys = os.read(keyboard, 4_096)
                    if not keys or LEAVE in keys:
                        return
                    keys_to.write(keys)

    def stop(self) -> None:
        """End it at once and delete all it wrote. A second time does nothing."""
        with self._lock:
            self._stopped = True
            if self.process is not None and self.process.poll() is None:
                os.killpg(self.process.pid, signal.SIGKILL)
                self.process.wait()
                self._wait_until_gone()
            if self.folder is not None:
                shutil.rmtree(self.folder, ignore_errors=True)
        _running.discard(self)

    def _wait_until_gone(self) -> None:
        """Our own child is `timeout`, and QEMU is its child: killed too, but it stays for a moment."""
        deadline = time.monotonic() + GONE_SECONDS
        while time.monotonic() < deadline:
            try:
                os.killpg(self.process.pid, 0)
            except ProcessLookupError:
                return
            time.sleep(0.01)

    def _start(self) -> None:
        size = [self.size] if self.size else []
        disk = str(self.folder / "disk.qcow2")
        tool("qemu-img", "create", "-q", "-f", "qcow2", "-b", str(self.disk), "-F", "qcow2", disk, *size)
        self._pipes = {}
        for name in ("lab.in", "lab.out", *(("shell.in", "shell.out") if self.terminal else ())):
            os.mkfifo(self.folder / name, 0o600)
            # Opened for both ways, so that opening doesn't wait for QEMU, which may never come
            pipe = os.open(self.folder / name, os.O_RDWR)
            self._pipes[name] = open(pipe, "wb" if name.endswith("in") else "rb", buffering=0)
        self._to, self._from = self._pipes["lab.in"], self._pipes["lab.out"]
        with self._lock, open(self.folder / "qemu.log", "wb") as log:
            if self._stopped:
                raise MachineError("it was stopped")
            # The words come from `command` above, never from a recipe
            self.process = subprocess.Popen(  # nosec B603
                command(self), stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
            )
        self._ended = open(os.pidfd_open(self.process.pid), "rb", buffering=0)

    def _ready(self, problem: str) -> str:
        """Wait for a start that is not the present one, and return its boot id."""
        deadline = time.monotonic() + START_SECONDS
        while True:
            answer = self._next(deadline)
            if answer is None:
                raise MachineError(problem + self._end_of("console.log", "; its console ends with: "))
            if "ready" in answer and answer.get("boot") != self.boot:
                if answer["ready"] != self.serial:
                    raise MachineError("another machine answered")
                return str(answer.get("boot"))

    def _settle(self) -> None:
        self.run(f"timeout {SETTLE_SECONDS} systemctl is-system-running --wait", SETTLE_SECONDS + 10)

    def _send(self, **request: object) -> int:
        self._number += 1
        self._to.write(json.dumps({"id": self._number, **request}).encode() + b"\n")
        return self._number

    def _next(self, deadline: float) -> dict | None:
        """The next thing the VM says. None if the time is up."""
        with selectors.DefaultSelector() as selector:
            selector.register(self._from, selectors.EVENT_READ)
            selector.register(self._ended, selectors.EVENT_READ)
            while b"\n" not in self._waiting:
                left = deadline - time.monotonic()
                if left <= 0:
                    return None
                ready = [key.fileobj for key, _ in selector.select(left)]
                if self._from in ready:
                    self._waiting += self._from.read(65_536)
                elif ready:
                    raise MachineError("it ended" + self._end_of("qemu.log", ": "))
                if len(self._waiting) > MOST_BYTES:
                    raise MachineError("it sent something odd: far too much")
        text, _, self._waiting = self._waiting.partition(b"\n")
        try:
            answer = json.loads(text)
        except ValueError:
            answer = None
        if not isinstance(answer, dict):
            raise MachineError(f"it sent something odd: {text[:80]!r}")
        return answer

    def _end_of(self, name: str, before: str) -> str:
        try:
            text = (self.folder / name).read_text(encoding="utf-8", errors="replace").strip()
        except OSError:  # it was stopped, and everything is deleted
            return ""
        return before + text[-500:] if text else ""


def _result(answer: dict) -> Result:
    code, output, note = answer.get("code"), answer.get("output"), answer.get("note")
    if type(code) is int and isinstance(output, str) or code is None and isinstance(note, str):
        return Result(code, str(output or ""), note)
    raise MachineError("it sent something odd: an answer without an exit code")
