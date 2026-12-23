"""The `ai` command line. For now it can look at the machine and explain the read-only rules."""

from __future__ import annotations

import argparse
import os
import shlex
import sys

from linux_ai import __version__
from linux_ai.application.observe import look
from linux_ai.application.ports import Shell
from linux_ai.domain.read_only import classify
from linux_ai.domain.reply import COLLECTORS
from linux_ai.domain.shorten import FIRST_LOOK_CHARS, STEP_CHARS
from linux_ai.infrastructure.shell import LocalShell
from zkzk_shared.infrastructure.command_gate import LocalPaths

DESCRIPTION = "A small local AI that finds and fixes problems on your Linux machine and explains each step."
COMMAND_NAMES = ("ai", "linux-ai")  # both installed by pyproject.toml, same program


def _command_name() -> str:
    """The name the user typed, if it is one of ours; otherwise `ai`."""
    typed = os.path.basename(sys.argv[0]) if sys.argv else ""
    return typed if typed in COMMAND_NAMES else "ai"


def main(argv: list[str] | None = None, shell: Shell | None = None) -> int:
    name = _command_name()
    parser = argparse.ArgumentParser(prog=name, description=DESCRIPTION)
    parser.add_argument("--version", action="version", version=f"{name} {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")
    observe = commands.add_parser(
        "observe", help="show what the AI sees of this machine; changes nothing",
        description="Show exactly what the AI sees of this machine. It only reads, and changes nothing.",
    )
    observe.add_argument("names", nargs="*", metavar="NAME", help=f"only these parts: {', '.join(COLLECTORS)}")
    check = commands.add_parser(
        "check", help="say whether a command may run without asking; runs nothing",
        description="Say whether the AI may run a command without asking you. The command is not run.",
    )
    check.add_argument("words", nargs=argparse.REMAINDER, metavar="COMMAND", help='for example "systemctl status ssh"')
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    if args.command == "observe":
        unknown = next((word for word in args.names if word not in COLLECTORS), None)
        if unknown is not None:
            observe.error(f"unknown collector: {unknown} (choose from {', '.join(COLLECTORS)})")
        return _observe(shell or LocalShell(), args.names)
    if args.command == "check":
        if not args.words:
            check.error("write the command to check")
        return _check(args.words[0] if len(args.words) == 1 else shlex.join(args.words))
    parser.print_help()
    return 0


def _print(text: str) -> None:
    """Print text from the system. A terminal with an old encoding gets escapes for what it can't show, not a crash."""
    encoding = sys.stdout.encoding or "utf-8"
    print(text.encode(encoding, "backslashreplace").decode(encoding))


def _observe(shell: Shell, names: list[str]) -> int:
    limit = STEP_CHARS if names else FIRST_LOOK_CHARS
    text = look(shell, names or COLLECTORS, limit)
    _print(text)
    print(f"({len(text):,} of {limit:,} characters)", file=sys.stderr)  # for you, not part of what the AI sees
    return 0


def _check(command: str) -> int:
    verdict = classify(command, LocalPaths(cwd="/"))  # commands run in /
    _print(f"{verdict.tier.value}: {verdict.reason}")
    if verdict.argv is not None:
        _print(f"It would run exactly this: {shlex.join(verdict.argv)}")
    else:
        print("It would need your explicit yes.")
    return 0
