"""v2/docs/tool-schema.md: every example in the guide goes through the real parser and tier check."""

import re
from pathlib import Path

import pytest

from linux_ai.domain.reply import COLLECTORS, STEP_TYPES, ReplyError, parse_reply
from linux_ai.domain.tiers import check_tiers
from test_reply_tiers import fake_classify

DOC = (Path(__file__).parents[1] / "docs" / "tool-schema.md").read_text(encoding="utf-8")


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
    check_tiers(parse_reply(text), fake_classify)


@pytest.mark.parametrize("text", INVALID)
def test_invalid_examples_fail(text):
    with pytest.raises(ReplyError):
        check_tiers(parse_reply(text), fake_classify)


def test_every_step_has_a_valid_example():
    assert {type(parse_reply(text)) for text in VALID} == set(STEP_TYPES.values())


def test_doc_names_every_collector():
    assert [name for name in COLLECTORS if f"`{name}`" not in DOC] == []
