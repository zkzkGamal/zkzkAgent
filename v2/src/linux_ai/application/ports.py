"""What the application layer needs from the outside world. Tests pass fakes."""

from __future__ import annotations

from typing import Protocol

from linux_ai.domain.ran import Ran


class Shell(Protocol):
    def run(self, argv: tuple[str, ...]) -> Ran:
        """Run one command whose words the read-only policy accepted. Never raises for a command that fails."""
