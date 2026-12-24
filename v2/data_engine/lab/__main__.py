"""The lab's command line and its report (Phase 4 design §9). Run it in v2/, as a normal user:

    export PYTHONPATH=src:../shared/src
    python3 -m data_engine.lab build                        # once, needs the internet
    python3 -m data_engine.lab try nginx-missing-semicolon  # every variant twice, each time in a fresh VM

It ends with 0 if everything passed, 1 if something failed, 2 if it could not start, and 130 after Ctrl+C.
"""

from __future__ import annotations

import argparse
import shutil
import signal
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path

from data_engine.catalog import CATEGORIES, Case, CatalogError, cases, parse_catalog, parse_fault
from data_engine.lab import tested
from data_engine.lab.case import Failure, MachineError, try_case
from data_engine.lab.images import NAMES, NotBuilt, build, image
from data_engine.lab.machine import TOOLS, VM, stop_all
from linux_ai.domain.shorten import safe

GB = 1 << 30
MACHINES = 4  # at once, and fewer if there is less than 1 GB of free memory for each
DISK_SPACE = 10 * GB  # each machine writes its changes into a temporary file
MEMINFO = Path("/proc/meminfo")
PROGRAMS = ("qemu-system-x86_64", *TOOLS)
SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)  # Ctrl+C, `kill`, and a closed terminal


class CantStart(Exception):
    """A wrong call, or something is missing on this computer. The message says what to do."""


@dataclass
class _Recipe:
    """One recipe that is tried: what will run, and how it went so far."""

    id: str
    text: str  # as it is tested: the file may change meanwhile
    cases: tuple[Case, ...]
    times: int  # how often each case runs
    results: list[tuple[int, Failure | None]] = field(default_factory=list)
    start: float | None = None  # of its first machine
    end: float = 0.0  # of its last machine

    @property
    def runs(self) -> int:
        return len(self.cases) * self.times

    @property
    def passed(self) -> int:
        return sum(failure is None for _, failure in self.results)


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return _build(args) if args.command == "build" else _try(args)
    except (CantStart, NotBuilt, CatalogError) as error:
        code, text = 2, str(error)
    except MachineError as error:
        code, text = 1, str(error)
    except KeyboardInterrupt:
        code, text = 130, "stopped, and every machine is deleted"
    _progress("")
    print(f"lab: {text}", file=sys.stderr)
    return code


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python3 -m data_engine.lab", description="Try fault recipes in throwaway VMs.")
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("build", help="make the prepared images: needs the internet")
    command.add_argument("name", nargs="?", choices=NAMES, help="only this image")
    command = commands.add_parser("try", help="run recipes, every variant twice, each time in a fresh VM")
    command.add_argument("ids", nargs="*", metavar="ID", help="a recipe, such as nginx-missing-semicolon")
    command.add_argument("--category", choices=CATEGORIES, help="every recipe of one category")
    command.add_argument("--all", action="store_true", help="every recipe")
    command.add_argument("--variant", type=int, metavar="N", help="only this variant")
    command.add_argument("--once", action="store_true", help="run each variant once, for a first look")
    command.add_argument("--record", action="store_true", help="mark each recipe that passed as tested")
    return parser


def _build(args: argparse.Namespace) -> int:
    _check_computer()
    for name in [args.name] if args.name else NAMES:
        print(f"{name}: ready, {build(name)}")
    return 0


def _try(args: argparse.Namespace) -> int:
    if args.record and (args.once or args.variant is not None):
        raise CantStart("--record needs every variant twice: leave out --once and --variant")
    recipes = _chosen(args)
    images = _images(recipes)
    _check_computer()
    _run_all(recipes, images, _machines(), lambda recipe: _finished(recipe, args.record))
    failed = [recipe.id for recipe in recipes if recipe.passed < recipe.runs]
    if len(recipes) > 1:
        names = f" Failed: {', '.join(failed)}" if failed else ""
        print(f"\n{len(recipes) - len(failed)} of {len(recipes)} recipes passed.{names}")
    return 1 if failed else 0


def _chosen(args: argparse.Namespace) -> list[_Recipe]:
    """The recipes that the command names, read and checked."""
    if bool(args.ids) + bool(args.category) + args.all != 1:
        raise CantStart("say what to try: the ids of recipes, --category or --all")
    types = {t.id: t for t in parse_catalog((tested.FOLDER / "catalog.json").read_text(encoding="utf-8"))}
    ids = list(dict.fromkeys(args.ids))
    for id in ids:
        if id not in types:
            raise CantStart(f"unknown type: {id}")
        if types[id].status == "planned":
            raise CantStart(f"{id} has no recipe yet")
    if not ids:
        ids = [t.id for t in types.values() if t.status != "planned" and (args.all or t.category == args.category)]
    if not ids:
        raise CantStart(f"no recipe yet in: {args.category}")
    recipes = []
    for id in ids:
        text = (tested.FOLDER / "faults" / f"{id}.json").read_text(encoding="utf-8")
        every = cases(types[id], parse_fault(text))
        chosen = tuple(case for case in every if args.variant in (None, case.number))
        if not chosen:
            raise CantStart(f"{id} has the variants 1 to {len(every)}")
        recipes.append(_Recipe(id, text, chosen, times=1 if args.once else 2))
    return recipes


def _images(recipes: list[_Recipe]) -> dict[str, Path]:
    try:
        return {name: image(name) for name in sorted({case.vm for recipe in recipes for case in recipe.cases})}
    except ValueError as error:
        raise CantStart(str(error)) from None


def _check_computer() -> None:
    missing = [program for program in PROGRAMS if shutil.which(program) is None]
    if missing:
        raise CantStart(
            f"{', '.join(missing)} is missing. On Debian and Ubuntu: "
            "sudo apt install qemu-system-x86 qemu-utils genisoimage"
        )
    folder = tempfile.gettempdir()
    if shutil.disk_usage(folder).free < DISK_SPACE:
        raise CantStart(
            f"less than 10 GB are free in {folder}. Free some space, or set TMPDIR to a folder on a larger disk"
        )


def _machines() -> int:
    """How many machines may run at once."""
    available = next(line for line in MEMINFO.read_text().splitlines() if line.startswith("MemAvailable:"))
    fitting = int(available.split()[1]) * 1024 // GB
    if fitting < 1:
        raise CantStart("less than 1 GB of memory is free. Close some programs first")
    return min(MACHINES, fitting)


def _run_all(
    recipes: list[_Recipe], images: dict[str, Path], machines: int, finished: Callable[[_Recipe], None],
) -> None:
    """Run every case, each in its own fresh VM. `finished` is called when the last run of a recipe is over."""
    total = sum(recipe.runs for recipe in recipes)
    runner = _Runner()
    futures: dict[Future[Failure | None], tuple[_Recipe, Case]] = {}
    with ThreadPoolExecutor(machines) as pool, runner.stopped_after_an_error():
        for recipe in recipes:
            for _ in range(recipe.times):
                for case in recipe.cases:
                    futures[pool.submit(runner.run, recipe, case, images[case.vm])] = recipe, case
        for done, future in enumerate(as_completed(futures), start=1):
            recipe, case = futures[future]
            recipe.results.append((case.number, future.result()))
            _progress("")
            if len(recipe.results) == recipe.runs:
                finished(recipe)
            _progress(f"{done} of {total} runs done" if done < total else "")


class _Runner:
    """Runs cases in several threads, and can end them all. It keeps its own list of who is running: after
    a Ctrl+C at the wrong moment, the thread pool may not know about a thread that it started."""

    def __init__(self) -> None:
        self._running: set[int] = set()
        self._stopping = threading.Event()

    def run(self, recipe: _Recipe, case: Case, disk: Path) -> Failure | None:
        self._running.add(threading.get_ident())
        try:
            if self._stopping.is_set():  # looked at after signing in, so that no machine can slip through
                raise MachineError("it was stopped")
            if recipe.start is None:
                recipe.start = time.monotonic()
            with VM(disk) as vm:
                return try_case(case, vm)
        except MachineError as error:
            return Failure(1, "start", f"the machine failed: {error}")
        finally:
            recipe.end = time.monotonic()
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


def _finished(recipe: _Recipe, record: bool) -> None:
    print("\n".join(_report(recipe)), flush=True)
    if record and recipe.passed == recipe.runs:
        tested.record(recipe.id, recipe.text)
        print(f"{recipe.id}: recorded as tested", flush=True)


def _report(recipe: _Recipe) -> list[str]:
    same: dict[tuple[int, Failure], list[Failure]] = {}  # two runs that fail in the same way are shown once
    for number, failure in sorted(recipe.results, key=lambda result: result[0]):
        if failure is not None:
            same.setdefault((number, replace(failure, result=None)), []).append(failure)
    lines = []
    for (number, failure), all_of_them in same.items():
        lines.append(
            f"{recipe.id}   variant {number}   FAILED at step {failure.step}, {failure.moment} "
            f"({len(all_of_them)} of {recipe.times} runs)"
        )
        lines += _details(all_of_them[0])
    variants = "1 variant" if len(recipe.cases) == 1 else f"{len(recipe.cases)} variants"
    seconds = _time(recipe.end - recipe.start)
    lines.append(f"{recipe.id}   {variants}   {recipe.passed} of {recipe.runs} runs passed   {seconds}")
    return lines


def _details(failure: Failure) -> list[str]:
    lines = [f"  {safe(failure.problem)}{':' if failure.line else ''}"]
    if failure.line:
        lines.append(f"    {safe(failure.line)}")
    if failure.result is not None:
        printed = safe(failure.result.output).strip("\n")
        lines.append("  output:")
        lines += [f"    {line}" for line in printed.split("\n")] if printed else ["    (nothing)"]
    return lines


def _time(seconds: float) -> str:
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes} min {rest} s" if minutes else f"{rest} s"


def _progress(text: str) -> None:
    """One line that is written over again, for the person who waits. A file or a pipe doesn't get it."""
    if sys.stderr.isatty():
        print(f"\r\x1b[K{text}", end="", file=sys.stderr, flush=True)


if __name__ == "__main__":
    for number in SIGNALS:  # `kill` and a closed terminal clean up just like Ctrl+C
        signal.signal(number, signal.default_int_handler)
    raise SystemExit(main())
