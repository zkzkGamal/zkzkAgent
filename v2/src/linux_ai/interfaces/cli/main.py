"""The `ai` command line. For now it only shows its version and help."""

from __future__ import annotations

import argparse
import os
import sys

from linux_ai import __version__

DESCRIPTION = "A small local AI that finds and fixes problems on your Linux machine and explains each step."
COMMAND_NAMES = ("ai", "linux-ai")  # both installed by pyproject.toml, same program


def _command_name() -> str:
    """The name the user typed, if it is one of ours; otherwise `ai`."""
    typed = os.path.basename(sys.argv[0]) if sys.argv else ""
    return typed if typed in COMMAND_NAMES else "ai"


def main(argv: list[str] | None = None) -> int:
    name = _command_name()
    parser = argparse.ArgumentParser(prog=name, description=DESCRIPTION)
    parser.add_argument("--version", action="version", version=f"{name} {__version__}")
    args = sys.argv[1:] if argv is None else argv
    parser.parse_args(args)
    if not args:
        parser.print_help()
    return 0
