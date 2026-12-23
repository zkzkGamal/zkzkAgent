"""docs/read-only-commands.md must name exactly the programs the rules allow."""

import pathlib
import re

from fake_paths import NO_LINKS
from linux_ai.domain.read_only import RULES, SECRET_NAMES, classify
from zkzk_shared.domain.command_policy import Tier

DOC = pathlib.Path(__file__).resolve().parents[1] / "docs" / "read-only-commands.md"


def section(title):
    text = DOC.read_text(encoding="utf-8")
    return text.split(f"\n## {title}\n", 1)[1].split("\n## ", 1)[0]


def rows(title):
    lines = [line for line in section(title).splitlines() if line.startswith("|")]
    return [[cell.strip() for cell in re.split(r"(?<!\\)\|", line)[1:-1]] for line in lines[2:]]


def test_doc_lists_every_program():
    named = [name for row in rows("What may run without asking") for name in re.findall(r"`([^`]+)`", row[1])]
    assert sorted(named) == sorted(RULES)  # none missing, none extra, none twice


def test_doc_examples_are_refused():
    refused = [command for row in rows("What is never read-only") for command in re.findall(r"`([^`]+)`", row[0])]
    assert len(refused) >= 10
    assert [c for c in refused if classify(c, NO_LINKS).tier is Tier.READ_ONLY] == []


def test_doc_lists_every_secret_name():
    text = section("Files that are never read without your yes")
    assert [name for name in SECRET_NAMES if f"`{name}`" not in text] == []
