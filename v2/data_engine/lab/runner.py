"""Does work in fresh VMs, several at once, and leaves none behind (Phase 4 design §8)."""

from __future__ import annotations

import signal
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from data_engine.lab.case import MachineError
from data_engine.lab.machine import VM, stop_all

SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)  # Ctrl+C, `kill`, and a closed terminal


@dataclass
class Job:
    """One fresh VM, and what is done in it."""

    disk: Path
    work: Callable[[VM], object]
    over: bool = False
    result: object = None  # what `work` returned, or the MachineError that ended it
    start: float = 0.0
    end: float = 0.0


def run_all(jobs: Sequence[Job], machines: int, done: Callable[[Job], None]) -> None:
    """Do every job, at most `machines` at once. `done` is called for each one, always in this thread."""
    runner = _Runner()
    with ThreadPoolExecutor(machines) as pool, runner.stopped_after_an_error():
        futures = {pool.submit(runner.run, job): job for job in jobs}
        for future in as_completed(futures):
            future.result()  # raises what went wrong in the lab itself
            futures[future].over = True
            done(futures[future])


class _Runner:
    """Does jobs in several threads, and can end them all. It keeps its own list of who is running: after
    a Ctrl+C at the wrong moment, the thread pool may not know about a thread that it started."""

    def __init__(self) -> None:
        self._running: set[int] = set()
        self._stopping = threading.Event()

    def run(self, job: Job) -> None:
        self._running.add(threading.get_ident())
        try:
            if self._stopping.is_set():  # looked at after signing in, so that no machine can slip through
                return
            job.start = time.monotonic()
            with VM(job.disk) as vm:
                job.result = job.work(vm)
        except MachineError as error:
            job.result = error
        finally:
            job.end = time.monotonic()
            self._running.discard(threading.get_ident())

    @contextmanager
    def stopped_after_an_error(self) -> Iterator[None]:
        """After Ctrl+C or an error, end and delete every machine before going on."""
        try:
            yield
        except BaseException:
            before = {number: signal.signal(number, signal.SIG_IGN) for number in SIGNALS}  # a second one has to wait
            try:
                self._stopping.set()  # what still waits for its turn ends at once
                while self._running:
                    stop_all()  # again and again: one may have been about to start
                    time.sleep(0.05)
            finally:
                for number, handler in before.items():
                    signal.signal(number, handler)
            raise
