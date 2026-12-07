"""The command policy's rules, with a fake disk (domain: no I/O)."""

import pytest

from test_command_gate import V1_RISKY, V1_SAFE
from zkzk_shared.domain.command_policy import V1_POLICY, CommandPolicy, Tier


class FakePaths:
    """Expands ~ to /home/user, and globs from a fixed table."""

    def __init__(self, files=None):
        self.files = files or {}

    def home(self, word):
        return "/home/user" + word[1:]

    def glob(self, pattern):
        return list(self.files.get(pattern, []))


NO_FILES = FakePaths()


def test_tiers():
    df = V1_POLICY.classify("df -h", NO_FILES)
    assert (df.tier, df.argv) == (Tier.READ_ONLY, ("df", "-h"))
    rm = V1_POLICY.classify("rm -rf /tmp/x", NO_FILES)
    assert (rm.tier, rm.argv) == (Tier.DANGEROUS, None)
    writes = CommandPolicy(read_only=frozenset({"ls"}), writes=frozenset({"chmod"}))
    assert writes.classify("chmod 644 f", NO_FILES).tier is Tier.WRITES
    assert writes.classify("chmod 644 f", NO_FILES).argv is None
    assert writes.classify("chmod 644 f && rm x", NO_FILES).tier is Tier.DANGEROUS


@pytest.mark.parametrize("command", V1_SAFE + V1_RISKY)
def test_every_verdict_has_a_reason(command):
    assert V1_POLICY.classify(command, NO_FILES).reason.strip()


def test_odd_input():
    assert V1_POLICY.classify("  df -h  ", NO_FILES).argv == ("df", "-h")
    for command in ("ls 'unterminated", "/bin/ls", "./ls", "ls\nrm x"):
        assert V1_POLICY.classify(command, NO_FILES).tier is Tier.DANGEROUS, command


def test_glob_expanding_to_an_option_is_dangerous():
    verdict = V1_POLICY.classify("ls *", FakePaths({"*": ["a.txt", "-delete"]}))
    assert (verdict.tier, verdict.argv) == (Tier.DANGEROUS, None)
    assert "-delete" in verdict.reason


def test_home_and_globs_go_through_paths():
    paths = FakePaths({"*.txt": ["b.txt", "a.txt"]})
    assert V1_POLICY.classify("ls ~/x *.txt *.md", paths).argv == (
        "ls", "/home/user/x", "a.txt", "b.txt", "*.md",  # sorted; no match: passed as is
    )
    assert V1_POLICY.classify("find ~ -name *.txt", paths).argv == (
        "find", "/home/user", "-name", "*.txt",  # find matches patterns itself
    )


def test_policy_cannot_be_loosened_after_it_is_made():
    # A frozen safety policy must stay frozen: no caller can widen it later.
    with pytest.raises(TypeError):
        V1_POLICY.option_rules["find"] = frozenset({"-delete"})
    rules = {"ls": frozenset({"-l"})}
    names = {"ls"}
    policy = CommandPolicy(read_only=names, option_rules=rules)
    rules["ls"] = frozenset({"-l", "--evil"})  # changing the caller's own objects later...
    names.add("rm")
    assert policy.classify("ls --evil", NO_FILES).tier is Tier.DANGEROUS  # ...changes nothing
    assert policy.classify("rm x", NO_FILES).tier is Tier.DANGEROUS
