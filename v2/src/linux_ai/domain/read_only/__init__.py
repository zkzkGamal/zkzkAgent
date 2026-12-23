"""v2's read-only rules: which programs run without asking, and with which options.

Phase 3 design §8. The tier still comes from zkzk_shared's CommandPolicy; this
module gives it v2's list, with one check per program. Every allowed option is
listed. Anything else is refused, including GNU's short forms of long options,
which have bypassed lists like this one before (CVE-2026-28363). v2 never
expands ~ or wildcards, so what the user is shown is exactly what runs.
Pure: no I/O. Links are followed through the Paths port.
"""

from __future__ import annotations

from linux_ai.domain.read_only.files import FILE_RULES
from linux_ai.domain.read_only.network import NETWORK_RULES
from linux_ai.domain.read_only.options import Options, Refused, read_options
from linux_ai.domain.read_only.places import SECRET_NAMES, SECRET_PLACES, holds_secret, is_secret
from linux_ai.domain.read_only.rules import Rule
from linux_ai.domain.read_only.system import SYSTEM_RULES
from zkzk_shared.domain.command_policy import Check, CommandPolicy, Paths, Verdict

__all__ = [
    "RULES", "SECRET_NAMES", "SECRET_PLACES", "V2_POLICY", "Options", "Refused", "classify", "holds_secret",
    "is_secret", "read_options",
]

RULES: dict[str, Rule] = {**FILE_RULES, **SYSTEM_RULES, **NETWORK_RULES}


def _check(program: str, rule: Rule) -> Check:
    def check(words: tuple[str, ...], paths: Paths) -> str | None:
        try:
            rule(words, paths, program)
        except Refused as refused:
            return str(refused)
        return None

    return check


# `writes` stays empty until Phase 5 decides what a plain write is: until then,
# everything that is not read-only is DANGEROUS and needs the user's explicit yes.
V2_POLICY = CommandPolicy(
    read_only=frozenset(RULES),
    checks={program: _check(program, rule) for program, rule in RULES.items()},
    expand=False,
)


def classify(command: str, paths: Paths) -> Verdict:
    """The tier of `command` under v2's rules, and for READ_ONLY the exact words to run."""
    return V2_POLICY.classify(command, paths)
