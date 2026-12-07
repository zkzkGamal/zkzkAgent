"""strip_think_tags: what the user sees from a reasoning model's output."""

import pytest

from zkzk_shared.domain.text import strip_think_tags


@pytest.mark.parametrize(
    "raw, clean",
    [
        ("<think>plan\nsteps</think>Hello", "Hello"),  # same as v1
        ("  plain answer \n", "plain answer"),  # same as v1
        ("<think>a</think>A<think>b</think>B", "AB"),  # same as v1
        ("reasoning with no opening tag</think>Answer", "Answer"),  # fix: v1 kept the reasoning
        ("x</think>y<think>z</think>w", "yw"),  # stray close after full blocks
        ("Answer<think>cut off mid-thought", "Answer"),  # unclosed: drop the rest
        ("<think>\n\n</think>\n\nAnswer", "Answer"),  # Qwen3 with thinking off (/no_think)
        ("", ""),
    ],
)
def test_strip_think_tags(raw, clean):
    assert strip_think_tags(raw) == clean
