"""Follows paths on this machine, but never waits long for a disk that doesn't answer.

A network disk whose server is gone keeps every program that touches it waiting,
and not even Ctrl+C ends that wait. So each lookup runs in a child process, which
can be killed, or left behind if even a kill has to wait.
"""

from __future__ import annotations

import json
import os
import selectors
import signal
import time
from collections.abc import Callable
from typing import Any

from zkzk_shared.domain.command_policy import Paths
from zkzk_shared.infrastructure.command_gate import LocalPaths

_AFTER_KILL = 1.0  # seconds to wait for a killed lookup


class TimedPaths:
    """What `paths` answers, or TimeoutError after `timeout` seconds. Commands run in /, so paths start there."""

    def __init__(self, paths: Paths | None = None, timeout: float = 10.0) -> None:
        self._paths = LocalPaths(cwd="/") if paths is None else paths
        self._timeout = timeout

    def home(self, word: str) -> str:
        return self._paths.home(word)

    def glob(self, pattern: str) -> list[str]:
        return self._in_time(lambda: self._paths.glob(pattern))

    def real(self, path: str) -> str:
        return self._in_time(lambda: self._paths.real(path))

    def below(self, folder: str, most: int) -> tuple[str, ...] | None:
        found = self._in_time(lambda: self._paths.below(folder, most))
        return None if found is None else tuple(found)

    def _in_time(self, ask: Callable[[], Any]) -> Any:
        answer, to_parent = os.pipe()
        child = os.fork()
        if child == 0:
            try:
                os.close(answer)
                with os.fdopen(to_parent, "wb") as pipe:
                    pipe.write(json.dumps(ask()).encode("ascii"))
            finally:  # whatever happens, the child never goes on with the parent's work
                os._exit(0)
        os.close(to_parent)
        try:
            text = self._read(answer)
        finally:  # also after Ctrl+C
            os.close(answer)
            _stop(child)
        if not text:
            raise OSError("the path could not be looked up")
        return json.loads(text)

    def _read(self, pipe: int) -> bytes:
        deadline = time.monotonic() + self._timeout
        text = bytearray()
        with selectors.DefaultSelector() as selector:
            selector.register(pipe, selectors.EVENT_READ)
            while True:
                left = deadline - time.monotonic()
                if left <= 0 or not selector.select(left):
                    raise TimeoutError(f"no answer after {self._timeout:g} seconds")
                chunk = os.read(pipe, 65_536)
                if not chunk:
                    return bytes(text)
                text += chunk


def _stop(child: int) -> None:
    """End the child, but never wait long: on some dying disks even a kill has to wait."""
    os.kill(child, signal.SIGKILL)  # not waited for yet, so the number still belongs to it
    deadline = time.monotonic() + _AFTER_KILL
    while os.waitpid(child, os.WNOHANG) == (0, 0) and time.monotonic() < deadline:
        time.sleep(0.001)
