"""The lab's command line and its report (Phase 4 design §9). Run it in v2/, as a normal user:

    export PYTHONPATH=src:../shared/src
    python3 -m data_engine.lab build                        # once, needs the internet
    python3 -m data_engine.lab try nginx-missing-semicolon  # every variant twice, each time in a fresh VM
    python3 -m data_engine.lab try --live --once cron-file-ignored  # watch every line while it runs
    python3 -m data_engine.lab open nginx-missing-semicolon # a root shell in the broken VM, to look around
    python3 -m data_engine.lab selftest                     # does the lab itself work?

It ends with 0 if everything passed, 1 if something failed, 2 if it could not start, and 130 after Ctrl+C.
"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import sys
import tempfile
import termios
import tty
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path

from data_engine.catalog import CATEGORIES, Case, CatalogError, cases, parse_catalog, parse_fault
from data_engine.lab import selftest, tested
from data_engine.lab.case import Failure, MachineError, bring_to, try_case
from data_engine.lab.images import NAMES, PINS, NotBuilt, build, image
from data_engine.lab.live import BAD, GOOD, TITLE, Live, say
from data_engine.lab.machine import MEMORY, TOOLS, VM
from data_engine.lab.runner import SIGNALS, Job, run_all
from linux_ai.domain.shorten import safe

GB = 1 << 30
MACHINES = 4  # at once, and fewer if there is too little memory or disk space
EACH = (MEMORY + 256) << 20  # bytes of memory that one machine can take: its own, and what QEMU needs
SPARE = GB  # of disk space, which the machines never get
BUILD_SPACE = 10 * GB
MEMINFO = Path("/proc/meminfo")
OPEN_SECONDS = 28_800  # 8 hours: how long a machine of `open` lives at most
KEYBOARD, SCREEN = 0, 1
PROGRAMS = ("qemu-system-x86_64", *TOOLS)


class CantStart(Exception):
    """A wrong call, or something is missing on this computer. The message says what to do."""


@dataclass
class _Recipe:
    """One recipe that is tried: what will run, and how it went so far."""

    id: str
    text: str  # as it is tested: the file may change meanwhile
    cases: tuple[Case, ...]
    times: int  # how often each case runs
    jobs: list[tuple[int, Job]] = field(default_factory=list)  # each with the number of its variant

    @property
    def failures(self) -> list[tuple[int, Failure]]:
        found = [(number, _failure(job)) for number, job in sorted(self.jobs, key=lambda one: one[0])]
        return [(number, failure) for number, failure in found if failure is not None]


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return {"build": _build, "try": _try, "open": _open, "selftest": _selftest}[args.command](args)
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
    command = commands.add_parser("build", help="make the prepared images that are missing or old: needs the internet")
    command.add_argument("name", nargs="?", choices=NAMES, help="only this image, also if it is there already")
    command = commands.add_parser("try", help="run recipes, every variant twice, each time in a fresh VM")
    command.add_argument("ids", nargs="*", metavar="ID", help="a recipe, such as nginx-missing-semicolon")
    command.add_argument("--category", choices=CATEGORIES, help="every recipe of one category")
    command.add_argument("--all", action="store_true", help="every recipe")
    command.add_argument("--variant", type=int, metavar="N", help="only this variant")
    command.add_argument("--once", action="store_true", help="run each variant once, for a first look")
    command.add_argument("--live", action="store_true", help="show every line while it runs, one VM after the other")
    command.add_argument("--record", action="store_true", help="mark each recipe that passed as tested")
    command = commands.add_parser("open", help="a root shell in a VM of one recipe, to look around")
    command.add_argument("ids", nargs=1, metavar="ID", help="a recipe, such as nginx-missing-semicolon")
    command.add_argument("--variant", type=int, default=1, metavar="N", help="this variant instead of the first")
    command.add_argument("--at", choices=("healthy", "broken", "repaired"), default="broken", help="broken if not given")
    command.set_defaults(category=None, all=False, once=True)
    commands.add_parser("selftest", help="check the lab itself: does it notice bad recipes, is a VM closed off?")
    return parser


def _build(args: argparse.Namespace) -> int:
    _check_computer()
    if _free_disk() < BUILD_SPACE:
        raise _disk_is_full(BUILD_SPACE)
    for name in [args.name] if args.name else NAMES:
        print(f"{name}: ready, {build(name) if args.name else _built(name)}")
    return 0


def _built(name: str) -> Path:
    """The image, built only if it's missing or old: that is a large download."""
    try:
        return image(name)
    except NotBuilt:
        return build(name)


def _try(args: argparse.Namespace) -> int:
    if args.record and (args.once or args.variant is not None):
        raise CantStart("--record needs every variant twice: leave out --once and --variant")
    recipes = _chosen(args)
    images = _images(recipes)
    _check_computer()
    for recipe in recipes:
        recipe.jobs = [
            (case.number, Job(images[case.vm], partial(_try_live if args.live else try_case, case)))
            for _ in range(recipe.times) for case in recipe.cases
        ]

    def done(job: Job) -> None:
        recipe = next(recipe for recipe in recipes if any(job is one for _, one in recipe.jobs))
        if all(one.over for _, one in recipe.jobs):
            _finished(recipe, args.record)

    if args.live:
        _run_live(recipes, images, done)
    else:
        _run_all([job for recipe in recipes for _, job in recipe.jobs], images, done)
    failed = [recipe.id for recipe in recipes if recipe.failures]
    if len(recipes) > 1:
        names = f" Failed: {', '.join(failed)}" if failed else ""
        print(f"\n{len(recipes) - len(failed)} of {len(recipes)} recipes passed.{names}")
    return 1 if failed else 0


def _open(args: argparse.Namespace) -> int:
    (recipe,) = _chosen(args)
    (case,) = recipe.cases
    if args.at == "repaired" and not case.fix:
        raise CantStart(f"{case.id} is a trap: there is nothing to repair")
    if not (os.isatty(KEYBOARD) and os.isatty(SCREEN)):
        raise CantStart("open needs a terminal")
    disk = _images([recipe])[case.vm]
    _check_computer()
    _machines([case.vm])  # is there room for one?
    print(f"{case.id}, variant {case.number}: starting a fresh machine ...", flush=True)
    with VM(disk, terminal=True, most_seconds=OPEN_SECONDS) as vm:
        failure = bring_to(case, vm, args.at)
        if failure is not None:
            print("\n".join([f"Step {failure.step}, {failure.moment}, went wrong:", *_details(failure)]))
        print(f"You are root in the {args.at} machine. `exit` or Ctrl+] deletes it.", flush=True)
        size = shutil.get_terminal_size()
        with _raw(KEYBOARD):
            vm.shell(KEYBOARD, SCREEN, os.environ.get("TERM", "xterm"), size.lines, size.columns)
    print("\nThe machine is deleted.")
    return 0


@contextmanager
def _raw(terminal: int) -> Iterator[None]:
    """Give every key to the machine, also Ctrl+C. Afterwards the terminal is as it was."""
    before = termios.tcgetattr(terminal)
    tty.setraw(terminal)
    try:
        yield
    finally:
        termios.tcsetattr(terminal, termios.TCSADRAIN, before)


def _selftest(_: argparse.Namespace) -> int:
    _check_computer()
    disk = image("base")
    jobs = [Job(disk, check.work) for check in selftest.CHECKS]
    names = [check.name for check in selftest.CHECKS]
    good = 0

    def done(job: Job) -> None:
        nonlocal good
        problem = f"the machine failed: {job.result}" if isinstance(job.result, MachineError) else job.result
        name = names[next(number for number, one in enumerate(jobs) if one is job)]
        good += problem is None
        print(f"ok    {name}" if problem is None else f"FAIL  {name}: {safe(str(problem))}", flush=True)

    _run_all(jobs, ["base"], done)
    print(f"\n{good} of {len(jobs)} checks are ok")
    return 0 if good == len(jobs) else 1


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
    return {name: image(name) for name in sorted({case.vm for recipe in recipes for case in recipe.cases})}


def _check_computer() -> None:
    missing = [program for program in PROGRAMS if shutil.which(program) is None]
    if missing:
        raise CantStart(
            f"{', '.join(missing)} is missing. On Debian and Ubuntu: "
            "sudo apt install qemu-system-x86 qemu-utils genisoimage"
        )


def _free_disk() -> int:
    """Each machine writes its changes into a temporary file."""
    return shutil.disk_usage(tempfile.gettempdir()).free


def _disk_is_full(needed: int) -> CantStart:
    return CantStart(
        f"less than {needed // GB} GB are free in {tempfile.gettempdir()}. "
        "Free some space, or set TMPDIR to a folder on a larger disk"
    )


def _machines(images: Iterable[str]) -> int:
    """How many machines with these images may run at once, even if each one fills its disk and its memory."""
    available = next(line for line in MEMINFO.read_text().splitlines() if line.startswith("MemAvailable:"))
    in_memory = int(available.split()[1]) * 1024 // EACH
    if in_memory < 1:
        raise CantStart(f"less than {EACH / GB:g} GB of memory is free. Close some programs first")
    disk = max(int(PINS["sizes"][name].removesuffix("G")) for name in images) * GB
    on_disk = (_free_disk() - SPARE) // disk
    if on_disk < 1:
        raise _disk_is_full(disk + SPARE)
    return min(MACHINES, in_memory, on_disk)


def _run_all(jobs: list[Job], images: Iterable[str], done: Callable[[Job], None]) -> None:
    """Do every job, and count them for the person who waits."""
    over = 0

    def count(job: Job) -> None:
        nonlocal over
        over += 1
        _progress("")
        done(job)
        _progress(f"{over} of {len(jobs)} runs done" if over < len(jobs) else "")

    run_all(jobs, _machines(images), count)


def _run_live(recipes: list[_Recipe], images: Iterable[str], done: Callable[[Job], None]) -> None:
    """Do one job after the other. Each ends completely before the next begins, so nothing is mixed on the screen."""
    _machines(images)  # is there room for one?

    def show(job: Job) -> None:
        failure = _failure(job)
        if failure is None:
            say("  PASSED", GOOD)
        else:
            say(f"  FAILED at step {failure.step}, {failure.moment}: {safe(failure.problem)}", BAD)
        done(job)

    runs = [(recipe.id, variant, job) for recipe in recipes for variant, job in recipe.jobs]
    for number, (id, variant, job) in enumerate(runs, start=1):
        say(f"\n=== run {number} of {len(runs)}: {id}, variant {variant} ===", TITLE)
        say("  starting a fresh machine ...")
        run_all([job], 1, show)


def _try_live(case: Case, vm: VM) -> Failure | None:
    live = Live(vm)
    return try_case(case, live, on_step=live.step)


def _failure(job: Job) -> Failure | None:
    """What went wrong in a run of `try`, also if the machine itself failed."""
    return Failure(1, "start", f"the machine failed: {job.result}") if isinstance(job.result, MachineError) else job.result


def _finished(recipe: _Recipe, record: bool) -> None:
    print("\n".join(_report(recipe)), flush=True)
    if record and not recipe.failures:
        tested.record(recipe.id, recipe.text)
        print(f"{recipe.id}: recorded as tested", flush=True)


def _report(recipe: _Recipe) -> list[str]:
    same: dict[tuple[int, Failure], list[Failure]] = {}  # two runs that fail in the same way are shown once
    for number, failure in recipe.failures:
        same.setdefault((number, replace(failure, result=None)), []).append(failure)
    lines = []
    for (number, failure), all_of_them in same.items():
        lines.append(
            f"{recipe.id}   variant {number}   FAILED at step {failure.step}, {failure.moment} "
            f"({len(all_of_them)} of {recipe.times} runs)"
        )
        lines += _details(all_of_them[0])
    variants = "1 variant" if len(recipe.cases) == 1 else f"{len(recipe.cases)} variants"
    runs = len(recipe.jobs)
    seconds = _time(max(job.end for _, job in recipe.jobs) - min(job.start for _, job in recipe.jobs))
    lines.append(f"{recipe.id}   {variants}   {runs - len(recipe.failures)} of {runs} runs passed   {seconds}")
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


def _stop_once(*_: object) -> None:
    """The first Ctrl+C ends everything. Another one has no effect: it could stop the cleaning up halfway."""
    for number in SIGNALS:
        signal.signal(number, signal.SIG_IGN)
    raise KeyboardInterrupt


if __name__ == "__main__":
    for number in SIGNALS:  # `kill` and a closed terminal clean up just like Ctrl+C
        signal.signal(number, _stop_once)
    raise SystemExit(main())
