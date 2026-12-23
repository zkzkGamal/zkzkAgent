"""The command policy on this machine's real disk.

`LocalPaths` expands ~ and globs the way v1's gate does. `command_argv` and
`needs_confirmation` have v1's names and results (tools_module/runCommand.py),
so v1 can import them in Phase 9.
"""

from __future__ import annotations

import glob
import os

from zkzk_shared.domain.command_policy import V1_POLICY, CommandPolicy, Verdict


class LocalPaths:
    """Expands ~ and globs and follows links on this machine; relative paths from `cwd` (None: the process's)."""

    def __init__(self, cwd: str | os.PathLike[str] | None = None) -> None:
        self._cwd = cwd

    def home(self, word: str) -> str:
        return os.path.expanduser(word)

    def glob(self, pattern: str) -> list[str]:
        return glob.glob(pattern, root_dir=None if os.path.isabs(pattern) else self._cwd)

    def real(self, path: str) -> str:
        if not os.path.isabs(path):
            path = os.path.join(os.fspath(self._cwd) if self._cwd is not None else os.getcwd(), path)
        return os.path.realpath(path)


def classify(
    command: str, cwd: str | os.PathLike[str] | None = None, policy: CommandPolicy = V1_POLICY
) -> Verdict:
    """The tier of `command`, with ~ and globs expanded on this machine."""
    return policy.classify(command, LocalPaths(cwd))


def command_argv(
    command: str, cwd: str | os.PathLike[str] | None = None, policy: CommandPolicy = V1_POLICY
) -> list[str] | None:
    """The exact argv a read-only command runs with, or None if it needs the user's OK."""
    verdict = classify(command, cwd, policy)
    return list(verdict.argv) if verdict.argv is not None else None  # set only for READ_ONLY


def needs_confirmation(command: str, policy: CommandPolicy = V1_POLICY) -> bool:
    """True unless the command is one read-only command (see command_argv)."""
    return command_argv(command, policy=policy) is None
