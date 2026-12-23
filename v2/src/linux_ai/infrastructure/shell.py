"""The only code that starts a program (Phase 3 design §9).

It runs whatever words it is given, so its callers pass only words that the
read-only policy accepted. There is no shell in between: the words that were
checked are the words that run.
"""

from __future__ import annotations

import os
import selectors
import shutil
import signal
import subprocess  # nosec B404
import time
from collections.abc import Mapping

from linux_ai.domain.ran import Ran

# Programs are only looked for here, so a fake `cat` in the user's folder is never used,
# and `sshd` and `nginx` are found for a normal user too.
FIXED_PATH = "/usr/sbin:/usr/bin:/sbin:/bin"

_PASSED_ON = (
    "USER", "LOGNAME",
    "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS",  # for the user's own services, such as sound
    # the proxy settings, so a network test sees what the user's programs see
    "http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY",
)
_THIS_MACHINE = "localhost,127.0.0.1,::1"
_AFTER_KILL = 1.0  # seconds to wait for a killed command


def clean_env(environ: Mapping[str, str]) -> dict[str, str]:
    """English output, no pager, no colors, and only the few variables of the user's that are needed."""
    # A test of a site on this machine must not go through the proxy, which can't reach it.
    direct = environ.get("no_proxy") or environ.get("NO_PROXY")
    if direct != "*":  # "*" is "never a proxy", but only if it stands alone
        direct = f"{direct},{_THIS_MACHINE}" if direct else _THIS_MACHINE
    return {
        **{name: environ[name] for name in _PASSED_ON if name in environ},
        "no_proxy": direct,
        "NO_PROXY": direct,
        "PATH": FIXED_PATH,
        "LC_ALL": "C.UTF-8",
        "LANG": "C.UTF-8",
        "HOME": "/nonexistent",  # so ~/.toprc can't change the columns of top
        "TERM": "dumb",
        "NO_COLOR": "1",
        "SYSTEMD_COLORS": "0",
        "SYSTEMD_PAGER": "cat",
        "PAGER": "cat",
    }


class _Ends:
    """The output of a command: all of it, or its start and its end if it is longer than `most` bytes.
    A log starts with its oldest line, so keeping only the start would hide today's error."""

    def __init__(self, most: int) -> None:
        self._most = most
        self._start = bytearray()
        self._end = bytearray()  # the last part of what didn't fit into the start
        self._size = 0

    def add(self, chunk: bytes) -> None:
        self._size += len(chunk)
        room = self._most - len(self._start)
        self._start += chunk[:room]
        self._end += chunk[room:]
        del self._end[: -self._most]

    def text(self) -> str:
        if self._size <= self._most:
            return self._start.decode("utf-8", errors="replace")
        half = self._most // 2
        first, last = self._start[:half], (self._start + self._end)[-half:]
        first = first[: first.rfind(b"\n") + 1] or first  # whole lines only, if there are any
        last = last[last.find(b"\n", 0, -1) + 1:]
        marker = f"\u2026 (cut {self._size - len(first) - len(last):,} bytes here)\n"
        start = first.decode("utf-8", errors="replace")
        return start + ("" if start.endswith("\n") else "\n") + marker + last.decode("utf-8", errors="replace")


class LocalShell:
    """Runs one command on this machine, with a time limit and a limit for the output it keeps."""

    def __init__(self, timeout: float = 10.0, max_bytes: int = 200_000) -> None:
        self._timeout = timeout
        self._max_bytes = max_bytes

    def run(self, argv: tuple[str, ...]) -> Ran:
        program = None if "/" in argv[0] else shutil.which(argv[0], path=FIXED_PATH)
        if program is None:
            return Ran(None, "", "not installed")
        try:
            # bandit warns about every started program: here there is no shell, and the policy accepted the words
            process = subprocess.Popen(  # nosec B603
                argv, executable=program, cwd="/", env=clean_env(os.environ), stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                start_new_session=True,  # its own group, so its children can be stopped with it
            )
        except (OSError, ValueError):
            return Ran(None, "", "could not be started")
        finished = False
        try:
            output, note = self._read(process)
            finished = note is None
        finally:  # also after Ctrl+C
            if not finished:
                _stop(process)
            process.stdout.close()
        if note is not None:
            return Ran(None, output, note)
        code = process.returncode
        return Ran(code if code >= 0 else 128 - code, output)  # ended by a signal: 128 + its number, like a shell

    def _read(self, process: subprocess.Popen[bytes]) -> tuple[str, str | None]:
        """What the command writes, and why it must be stopped (None: it ended by itself)."""
        deadline = time.monotonic() + self._timeout
        pipe = process.stdout.fileno()
        output = _Ends(self._max_bytes)
        with selectors.DefaultSelector() as selector:
            selector.register(pipe, selectors.EVENT_READ)
            while True:
                left = deadline - time.monotonic()
                if left <= 0 or not selector.select(left):
                    return self._too_slow(output.text())
                chunk = os.read(pipe, 65_536)
                if not chunk:
                    break
                output.add(chunk)
        try:
            process.wait(max(0.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:  # it closed its output and goes on
            return self._too_slow(output.text())
        return output.text(), None

    def _too_slow(self, output: str) -> tuple[str, str]:
        if not output:
            return output, f"no answer after {self._timeout:g} seconds"
        return output, f"stopped after {self._timeout:g} seconds: the end may be missing"


def _stop(process: subprocess.Popen[bytes]) -> None:
    """Kill the command and its children, but never wait long: on a dying disk even a kill can hang."""
    try:
        os.killpg(process.pid, signal.SIGKILL)  # not waited for yet, so the number still belongs to it
    except (ProcessLookupError, PermissionError):
        pass
    try:
        process.wait(_AFTER_KILL)
    except subprocess.TimeoutExpired:
        pass
