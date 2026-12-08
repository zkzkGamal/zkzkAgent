"""check_tiers: the policy layer. A command's tier comes from the policy, never from the model (design §10)."""

import functools
import re

import pytest

from linux_ai.domain.reply import Ask, Done, Fix, Hypothesize, Observe, Probe, ReplyError, Rollback, Verify
from linux_ai.domain.tiers import check_tiers
from zkzk_shared.domain.command_policy import CommandPolicy, Tier, Verdict

READ_ONLY_CMDS = {
    "df -h",
    "nginx -t",
    "systemctl status nginx",
    "systemctl status nginx --no-pager",
    "systemctl is-active nginx",
    "journalctl -u nginx -n 20 --no-pager",
}
WRITES_CMDS = {"systemctl restart nginx"}


def fake_classify(command):
    """A stand-in for the command policy: READ_ONLY_CMDS, WRITES_CMDS, and DANGEROUS for the rest."""
    if command in READ_ONLY_CMDS:
        return Verdict(Tier.READ_ONLY, tuple(command.split()), "fake: read-only")
    if command in WRITES_CMDS:
        return Verdict(Tier.WRITES, None, "fake: writes")
    return Verdict(Tier.DANGEROUS, None, "fake: dangerous")


class FakePaths:
    """The policy's Paths port with no files: ~ is /home/user, and no glob matches."""

    def home(self, word):
        return "/home/user" + word[1:]

    def glob(self, pattern):
        return []


# The real shared policy class with a small list of its own (Zkaria's choice: v1's policy is for v1 only).
NO_FILES = FakePaths()
SMALL_POLICY = CommandPolicy(read_only=frozenset({"df", "ls"}))
real_classify = functools.partial(SMALL_POLICY.classify, paths=NO_FILES)


@pytest.mark.parametrize("step", [Probe, Verify])
def test_read_only_batches_pass(step):
    check_tiers(step("x", ("df -h", "nginx -t")), fake_classify)


@pytest.mark.parametrize("step", [Probe, Verify])
def test_mixed_batch_is_rejected(step):
    with pytest.raises(ReplyError, match=re.escape("cmds[1] is not read-only: writes must be alone")):
        check_tiers(step("x", ("systemctl status nginx", "systemctl restart nginx")), fake_classify)


def test_fix_that_only_reads_is_rejected():
    with pytest.raises(ReplyError, match=re.escape("the fix command only reads: use probe for that")):
        check_tiers(Fix("x", "df -h"), fake_classify)


@pytest.mark.parametrize("cmd", ["systemctl restart nginx", "rm -rf /tmp/x"])
def test_fix_that_writes_passes(cmd):
    check_tiers(Fix("x", cmd), fake_classify)


@pytest.mark.parametrize(
    "decision",
    [
        Observe("x", ("errors",)),
        Hypothesize("x", ("bad config",)),
        Rollback("x"),
        Ask("x", "Did you change anything?"),
        Done(True, "Fixed."),
    ],
)
def test_steps_without_commands_pass(decision):
    check_tiers(decision, fake_classify)


def test_real_policy_fits_the_port():
    check_tiers(Probe("x", ("df -h",)), real_classify)


def test_broken_quotes_are_not_read_only():
    with pytest.raises(ReplyError, match=re.escape("cmds[0] is not read-only")):
        check_tiers(Probe("x", ("ls 'unterminated",)), real_classify)
