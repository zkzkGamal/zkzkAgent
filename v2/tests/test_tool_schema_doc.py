"""v2/docs/tool-schema.md: every example in the guide goes through the real parser and tier check."""

import re
from pathlib import Path

import pytest

from fake_paths import NO_LINKS
from linux_ai.application.observe import first_look
from linux_ai.domain.collectors import COLLECTOR_SPECS
from linux_ai.domain.read_only import classify
from linux_ai.domain.reply import COLLECTORS, STEP_TYPES, ReplyError, parse_reply
from linux_ai.domain.shorten import FIRST_LOOK_CHARS, STEP_CHARS
from linux_ai.domain.tiers import check_tiers
from samples import FakeShell

DOC = (Path(__file__).parents[1] / "docs" / "tool-schema.md").read_text(encoding="utf-8")


def tier(command):
    return classify(command, NO_LINKS)  # v2's real rules


def examples(info, count):
    """The replies in the ```<info> blocks, one per line. The count is checked,
    because pytest silently skips a test parametrized over an empty list."""
    blocks = re.findall(rf"^```{re.escape(info)}\n(.*?)^```$", DOC, re.MULTILINE | re.DOTALL)
    lines = [line for block in blocks for line in block.splitlines() if line.strip()]
    assert len(lines) == count, f"expected {count} replies in ```{info} blocks, found {len(lines)}"
    return lines


VALID = examples("json", 8)
INVALID = examples("json bad", 4)


@pytest.mark.parametrize("text", VALID)
def test_valid_examples_parse(text):
    check_tiers(parse_reply(text), tier)


@pytest.mark.parametrize("text", INVALID)
def test_invalid_examples_fail(text):
    with pytest.raises(ReplyError):
        check_tiers(parse_reply(text), tier)


def test_every_step_has_a_valid_example():
    assert {type(parse_reply(text)) for text in VALID} == set(STEP_TYPES.values())


def test_doc_names_every_collector():
    assert [name for name in COLLECTORS if f"`{name}`" not in DOC] == []


def test_doc_shows_every_collector_command():
    commands = [" ".join(command) for spec in COLLECTOR_SPECS.values() for command in spec.commands]
    assert [command for command in commands if f"`{command}`" not in DOC] == []


def test_doc_shows_a_real_first_look():
    shown = re.search(r"^```first look\n(.*?)^```$", DOC, re.MULTILINE | re.DOTALL)
    assert shown[1].rstrip("\n") == first_look(FakeShell())


def test_doc_names_the_limits():
    assert f"{FIRST_LOOK_CHARS:,} characters" in DOC and f"{STEP_CHARS:,} characters" in DOC
