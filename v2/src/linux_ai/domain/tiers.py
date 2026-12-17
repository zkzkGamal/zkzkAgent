"""check_tiers: the policy layer of reply checking (Phase 1 design §10, D8, D9).

A command's tier comes from the command policy, never from the model. The
policy arrives as a classify port: in the runtime, zkzk_shared's command gate
with v2's own policy (Phase 3); in tests, a fake. Pure: no I/O.
"""

from collections.abc import Callable

from linux_ai.domain.reply import Decision, Fix, Probe, ReplyError, Verify
from zkzk_shared.domain.command_policy import Tier, Verdict


def check_tiers(decision: Decision, classify: Callable[[str], Verdict]) -> None:
    """Raise ReplyError if a command's tier doesn't fit its step.

    A probe or verify only reads: a write in the batch rejects all of it (D9).
    A fix must change something: one that only reads belongs in a probe.
    """
    if isinstance(decision, (Probe, Verify)):
        for i, cmd in enumerate(decision.cmds):
            if classify(cmd).tier is not Tier.READ_ONLY:
                raise ReplyError(f"cmds[{i}] is not read-only: writes must be alone")
    elif isinstance(decision, Fix):
        if classify(decision.cmd).tier is Tier.READ_ONLY:
            raise ReplyError("the fix command only reads: use probe for that")
