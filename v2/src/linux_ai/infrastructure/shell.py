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
    "http_proxy", "https_proxy", "no_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "ALL_PROXY",
)
_AFTER_KILL = 1.0  # seconds to wait for a killed command


def clean_env(environ: Mapping[str, str]) -> dict[str, str]:
    """English output, no pager, no colors, and only the few variables of the user's that are needed."""
    return {
        **{name: environ[name] for name in _PASSED_ON if name in environ},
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


class LocalShell:
    """Runs one command on this machine, with a time limit and a size limit."""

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
        text = output.decode("utf-8", errors="replace")
        if note is not None:
            return Ran(None, text, note)
        code = process.returncode
        return Ran(code if code >= 0 else 128 - code, text)  # ended by a signal: 128 + its number, like a shell

    def _read(self, process: subprocess.Popen[bytes]) -> tuple[bytes, str | None]:
        """Everything the command writes, and why it must be stopped (None: it ended by itself)."""
        too_slow = f"no answer after {self._timeout:g} seconds"
        deadline = time.monotonic() + self._timeout
        pipe = process.stdout.fileno()
        output = bytearray()
        with selectors.DefaultSelector() as selector:
            selector.register(pipe, selectors.EVENT_READ)
            while True:
                left = deadline - time.monotonic()
                if left <= 0 or not selector.select(left):
                    return bytes(output), too_slow
                chunk = os.read(pipe, 65_536)
                if not chunk:
                    break
                output += chunk
                if len(output) > self._max_bytes:
                    return bytes(output[: self._max_bytes]), f"stopped after {self._max_bytes:,} bytes"
        try:
            process.wait(max(0.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:  # it closed its output and goes on
            return bytes(output), too_slow
        return bytes(output), None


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
