"""Clean up text that comes back from a model."""

from __future__ import annotations

import re

_THINK_BLOCK = re.compile(r"<think>.*?</think>", flags=re.DOTALL)
_OPEN = "<think>"
_CLOSE = "</think>"


def strip_think_tags(text: str) -> str:
    """Return only the answer part of a reasoning model's output.

    Reasoning models (Qwen3, DeepSeek-R1, QwQ) wrap their thinking in
    <think>...</think>. In order:

    1. Remove every complete <think>...</think> block, across lines.
    2. A </think> still left closes thinking whose <think> was never sent
       (Qwen3 can start that way): keep only the text after the last one.
    3. A <think> still left was never closed (the output was cut off):
       keep only the text before the first one.
    4. Strip surrounding whitespace.
    """
    text = _THINK_BLOCK.sub("", text)
    if _CLOSE in text:
        text = text.rsplit(_CLOSE, 1)[1]
    if _OPEN in text:
        text = text.split(_OPEN, 1)[0]
    return text.strip()
