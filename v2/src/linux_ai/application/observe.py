"""Look at the machine, and fit what was seen into the budget (Phase 3 design §5 and §6).

The model gets one block for each collector or command, separated by an empty
line. The blocks share the limit: what a short one leaves goes to the long ones.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from linux_ai.application.ports import Shell
from linux_ai.domain.collectors import COLLECTOR_SPECS
from linux_ai.domain.ran import Ran
from linux_ai.domain.read_only.sound import SOUND_RUNNING, SOUND_STOPPED
from linux_ai.domain.reply import COLLECTORS
from linux_ai.domain.shorten import FIRST_LOOK_CHARS, STEP_CHARS, cut, kind_of, safe, shares, tidy

_BETWEEN = "\n\n"
_COMMAND_CHARS = 100  # the model wrote the command itself, so a long one needs no full copy


@dataclass(frozen=True)
class _Block:
    head: str  # always shown whole
    body: str  # cut to what is left of the block's share

    def text(self, limit: int) -> str:
        return self.head + cut(self.body, limit - len(self.head)) if self.body else self.head

    def size(self) -> int:
        return len(self.head) + len(self.body)


def first_look(shell: Shell) -> str:
    """What the model sees before its first turn: every collector."""
    return look(shell, COLLECTORS, FIRST_LOOK_CHARS)


def look(shell: Shell, names: Sequence[str], limit: int = STEP_CHARS) -> str:
    """The named collectors, each one once, together at most `limit` characters."""
    blocks = []
    for name in dict.fromkeys(names):
        spec = COLLECTOR_SPECS[name]
        body = tidy(spec.show(tuple(shell.run(command) for command in spec.commands)), spec.kind)
        blocks.append(_Block(f"{name}\n" if "\n" in body else f"{name}: ", body))
    return _fit(blocks, limit)


def command_blocks(shell: Shell, commands: Sequence[tuple[str, tuple[str, ...]]], limit: int = STEP_CHARS) -> str:
    """Run 1 to 3 commands that the read-only policy accepted: each as typed, and the exact words to run."""
    blocks = []
    for typed, argv in commands:
        ran = _run(shell, argv)
        body = tidy(ran.output, kind_of(argv))
        head = f"$ {cut(safe(typed), _COMMAND_CHARS)}\n{ran.note or f'exit {ran.exit_code}'}"
        blocks.append(_Block(f"{head}\n" if body else head, body))
    return _fit(blocks, limit)


def _run(shell: Shell, argv: tuple[str, ...]) -> Ran:
    running = SOUND_RUNNING.get(argv[0])
    if running is not None and shell.run(running).exit_code != 0:
        return Ran(None, "", SOUND_STOPPED)
    return shell.run(argv)


def _fit(blocks: Sequence[_Block], limit: int) -> str:
    room = limit - len(_BETWEEN) * (len(blocks) - 1)
    return _BETWEEN.join(
        block.text(share) for block, share in zip(blocks, shares(room, [block.size() for block in blocks]))
    )
