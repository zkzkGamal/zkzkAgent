"""docs/lab.md must show the lab as it is: its commands, its options and its limits."""

import argparse
import pathlib
import re
import shlex

import pytest

from data_engine.lab import __main__ as lab
from data_engine.lab import case, machine, selftest
from data_engine.lab.images import PINS

V2 = pathlib.Path(__file__).resolve().parents[1]
GUIDE = V2 / "docs" / "lab.md"
PAGES = (GUIDE, V2 / "docs" / "fault-catalog.md", V2 / "README.md")
CALL = "python3 -m data_engine.lab"


def options():
    """Every command of the lab with the options it knows, except --help."""
    parser = lab._parser()
    (commands,) = (action for action in parser._actions if isinstance(action, argparse._SubParsersAction))
    return {
        name: [word for action in command._actions for word in action.option_strings if word not in ("-h", "--help")]
        for name, command in commands.choices.items()
    }


def shown(page):
    """The lab commands in the code blocks of a page, without the comments behind them."""
    blocks = re.findall(r"```\w*\n(.*?)```", page.read_text(encoding="utf-8"), re.DOTALL)
    lines = [line.strip().removeprefix("$ ") for block in blocks for line in block.splitlines()]
    return [shlex.split(line, comments=True)[3:] for line in lines if line.startswith(CALL)]


def test_guide_shows_every_command():
    text = GUIDE.read_text(encoding="utf-8")
    shown_first = {words[0] for words in shown(GUIDE)}
    for name, words in options().items():
        assert name in shown_first, name
        assert [word for word in words if f"`{word}" not in text] == [], name


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.name)
def test_every_command_on_a_page_works(page):
    commands = shown(page)
    assert commands
    for words in commands:
        words = [word if word != "<id>" else "nginx-missing-semicolon" for word in words]
        args = lab._parser().parse_args(words)  # exits if it doesn't know a word
        if args.command in ("try", "open"):
            assert lab._chosen(args), words  # raises for a recipe that isn't there


def test_guide_has_the_real_limits():
    text = " ".join(GUIDE.read_text(encoding="utf-8").split())
    for limit in (
        f"{case.LINE_SECONDS // 60} minutes", f"{case.CASE_SECONDS // 60} minutes",
        f"{lab.MACHINES} VMs at once", f"{lab.BUILD_SPACE // lab.GB} GB", f"{lab.OPEN_SECONDS // 3600} hours",
        f"{machine.START_SECONDS // 60} minutes to start", f"{lab.EACH / lab.GB:g} GB of free memory",
        f"{PINS['sizes']['base'][:-1]} GB for a `base` VM and {PINS['sizes']['desktop'][:-1]} GB for a `desktop` VM",
        f"runs {len(selftest.CHECKS)} checks",
    ):
        assert limit in text, limit


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.name)
def test_links_between_our_own_files_work(page):
    targets = re.findall(r"\]\(([^)#:]+)(?:#[^)]*)?\)", page.read_text(encoding="utf-8"))
    assert targets
    assert [target for target in targets if not (page.parent / target).exists()] == []
