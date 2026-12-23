"""Which safety tier a command is in, and the exact argv to run when it is read-only.

CLAUDE.md §4: the tier of a command comes from here, never from the model.

    READ_ONLY  runs without asking, with no shell: what was checked is what runs
    WRITES     changes the system: snapshot first, ask if risky
    DANGEROUS  never runs without the user's explicit yes

An allow-list, because a block-list always misses something
(python3 -c "os.system(...)"). Anything the policy can't prove read-only,
and doesn't know as a plain write, is DANGEROUS.

Ported from v1's gate (tools_module/runCommand.py). The constants are
copied verbatim, and V1_POLICY gives v1's exact results. Expanding ~ and
globs reads the disk, so it goes through `Paths`, which the caller passes
in (infrastructure/command_gate.py has the real one): this module does no I/O.
"""

from __future__ import annotations

import enum
import shlex
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Protocol

# Read-only commands (plus mkdir) run without asking. Everything else goes
# through the confirmation gate in agent_nodes/execute_node.py. An allow-list,
# because a block-list always misses something (python3 -c "os.system(...)").
SAFE_COMMANDS = frozenset({
    "ls", "pwd", "cat", "head", "tail", "wc", "grep", "find", "which", "uname", "df",
    "free", "whoami", "date", "echo", "mkdir", "stat", "du", "file", "hostname",
})
# Chaining, pipes, redirects and substitutions can turn a safe command into anything
SHELL_OPERATORS = (";", "&", "|", ">", "<", "`", "$(", "\n")
# Variable, brace and arithmetic expansion can turn a safe-looking word into an option
EXPANSIONS = ("$", "{", "}")
GLOB_CHARS = "*?["
# find's read-only options and tests; anything else (-delete, -exec, -fprint…) asks first
FIND_READ_ONLY = frozenset({
    "-name", "-iname", "-path", "-ipath", "-wholename", "-iwholename", "-regex", "-iregex",
    "-lname", "-ilname", "-type", "-xtype", "-size", "-empty", "-perm", "-user", "-group",
    "-uid", "-gid", "-nouser", "-nogroup", "-links", "-inum", "-samefile", "-newer",
    "-mtime", "-mmin", "-atime", "-amin", "-ctime", "-cmin", "-daystart", "-maxdepth",
    "-mindepth", "-depth", "-prune", "-quit", "-xdev", "-mount", "-follow", "-readable",
    "-writable", "-executable", "-true", "-false", "-print", "-print0", "-printf", "-ls",
    "-not", "-o", "-or", "-a", "-and", "-H", "-L", "-P", "-regextype",
})


class Tier(enum.Enum):
    READ_ONLY = "read_only"
    WRITES = "writes"
    DANGEROUS = "dangerous"


@dataclass(frozen=True)
class Verdict:
    tier: Tier
    argv: tuple[str, ...] | None  # set only for READ_ONLY: run exactly this, without a shell
    reason: str  # one plain sentence, for the "why" shown to the user


class Paths(Protocol):
    """How ~, globs, links and folders are looked up: the one part of classifying that reads the disk."""

    def home(self, word: str) -> str:
        """`word` starts with ~: return it expanded, like os.path.expanduser."""

    def glob(self, pattern: str) -> list[str]:
        """The paths `pattern` matches, in any order; empty if none."""

    def real(self, path: str) -> str:
        """`path` with every link followed, made absolute, like os.path.realpath."""

    def below(self, folder: str, most: int) -> tuple[str, ...] | None:
        """Every path below `folder`, and where each link leads; None if there are more than `most`."""


# Gets a read-only program's words (without the program) and returns why they are
# refused, or None. v2 uses it to read each program's options itself (Phase 3 design §8.1).
Check = Callable[[tuple[str, ...], Paths], "str | None"]


@dataclass(frozen=True)
class CommandPolicy:
    read_only: frozenset[str]
    # per program, the only options allowed (find: FIND_READ_ONLY)
    option_rules: Mapping[str, frozenset[str]] = field(default_factory=dict)
    # programs whose arguments are not glob-expanded (find matches patterns itself)
    literal_args: frozenset[str] = frozenset()
    # programs that are plain writes
    writes: frozenset[str] = frozenset()
    # per program, a check of its words, run after option_rules
    checks: Mapping[str, Check] = field(default_factory=dict)
    # False: ~ and wildcards stay as typed, so what is shown is exactly what runs
    expand: bool = True

    def __post_init__(self) -> None:
        # Frozen means frozen: keep read-only copies, so no caller can widen the policy
        # later, through the policy or through the dict and sets it was built from.
        set_ = object.__setattr__  # the dataclass is frozen, so plain assignment is refused
        set_(self, "read_only", frozenset(self.read_only))
        set_(self, "literal_args", frozenset(self.literal_args))
        set_(self, "writes", frozenset(self.writes))
        set_(self, "option_rules", MappingProxyType(
            {program: frozenset(options) for program, options in self.option_rules.items()}
        ))
        set_(self, "checks", MappingProxyType(dict(self.checks)))

    def classify(self, command: str, paths: Paths) -> Verdict:
        """The tier of `command`, and for READ_ONLY the argv to run without a shell."""
        command = command.strip()
        if not command:
            return _dangerous("The command is empty.")
        token = next((t for t in SHELL_OPERATORS + EXPANSIONS if t in command), None)
        if token is not None:
            return _dangerous(
                f"It contains {token!r}, a shell operator or expansion that can make a command do anything."
            )
        try:
            words = shlex.split(command)
        except ValueError:
            return _dangerous("Its quotes are not balanced.")
        if not words:
            return _dangerous("The command is empty.")
        program = words[0]
        if program in self.read_only:
            return self._read_only(program, words[1:], paths)
        if program in self.writes:
            return Verdict(Tier.WRITES, None, f"{program} changes the system.")
        return _dangerous(f"{program!r} is not on the read-only list.")

    def _read_only(self, program: str, args: list[str], paths: Paths) -> Verdict:
        argv = [program]
        if not self.expand:
            argv += args
            args = []  # nothing to expand: the words run exactly as typed
        for word in args:
            if word.startswith("~"):
                word = paths.home(word)
            if program not in self.literal_args and any(c in word for c in GLOB_CHARS):
                matches = sorted(paths.glob(word))
                option = next((m for m in matches if m.startswith("-")), None)
                if option is not None:
                    return _dangerous(
                        f"{word!r} would expand to {option!r}, which {program} would read as an option."
                    )
                argv += matches or [word]  # no match: passed as is, like bash
            else:
                argv.append(word)
        allowed = self.option_rules.get(program)
        if allowed is not None:
            option = next((w for w in argv[1:] if w.startswith("-") and w not in allowed), None)
            if option is not None:
                return _dangerous(f"{option!r} is not one of {program}'s read-only options.")
        check = self.checks.get(program)
        if check is not None:
            try:
                refused = check(tuple(argv[1:]), paths)
            except Exception:  # a bug in a check must never make a command read-only
                return _dangerous(f"The check for {program} failed.")
            if refused is not None:
                return _dangerous(refused)
        return Verdict(Tier.READ_ONLY, tuple(argv), f"{program} is on the read-only list.")


def _dangerous(reason: str) -> Verdict:
    return Verdict(Tier.DANGEROUS, None, reason)


# v1's gate, exactly: for v1 only, never for v2. Like v1, its READ_ONLY tier runs some
# writes without asking: mkdir, `date -s`/`--set`, `hostname NAME`, `file -C`. v1 runs as
# a normal user, so date and hostname fail there without root; v2 may run as root.
# v2's own policy (Phase 3) leaves mkdir out and rejects those forms.
V1_POLICY = CommandPolicy(
    read_only=SAFE_COMMANDS,
    option_rules={"find": FIND_READ_ONLY},
    literal_args=frozenset({"find"}),
)
