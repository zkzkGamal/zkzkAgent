"""v2's read-only rules at scale: random options, and every command in our own fault recipes."""

import pathlib
import random
import re
import shlex
import string

import pytest

import test_read_only_files
import test_read_only_network
import test_read_only_system
from data_engine.catalog import cases, parse_catalog, parse_fault
from fake_paths import NO_LINKS
from linux_ai.domain.read_only import RULES, classify
from linux_ai.domain.read_only import network, system
from zkzk_shared.domain.command_policy import FIND_READ_ONLY, Tier

SEED = 20261223
WORDS_PER_PROGRAM = 500
MODULES = (test_read_only_files, test_read_only_system, test_read_only_network)
PASSING = {}  # program -> its commands that must pass
BAD_WORDS = {"--"}  # every option word in a command that must be refused
for module in MODULES:
    for command in module.PASS:
        PASSING.setdefault(command.split()[0], []).append(command)
    for command in module.REFUSED:
        BAD_WORDS.update(word for word in shlex.split(command) if word.startswith("-"))

# Programs whose rule keeps its options outside `rule.options`
OPTIONS = {
    "ps": system._PS, "visudo": system._VISUDO, "ssh-keygen": system._SSH_KEYGEN, "ping": network._PING, "curl": network._CURL, "nmcli": network._NMCLI,
}
# Programs that read options in their own way: the only option words they may ever accept
OWN_WORDS = {
    "find": "|".join(map(re.escape, FIND_READ_ONLY)),
    "lsof": r"-[nPlatRw]*(i\S*)?|-s(TCP|UDP):\S+|-[pucd]\S+",
    "openssl": "|".join(map(re.escape, system._X509_ALONE)),
    "ip": "|".join(map(re.escape, network._IP_OPTIONS)),
}
# Programs that may run only in fixed forms
FORMS = {
    "nginx -t", "nginx -T", "nginx -t -q", "nginx -v", "nginx -V", "aplay -l", "aplay -L",
    "apache2ctl -t", "apache2ctl -S", "apache2ctl -M", "apache2ctl -v", "apache2ctl -V",
}


def listed(word, following, options):
    """Written again from the manual's description of getopt, so it doesn't share a mistake with `read_options`.
    It does share the tables: an option listed wrongly must be found by the commands in the other tests.

    `following` is the next word, which an option takes as its value if none is joined to it.
    """
    def takes(name):  # may the next word be its value?
        is_time_or_number = name in options.negative and re.fullmatch(r"-[0-9][0-9a-z ]*", following or "")
        return following is not None and bool(not following.startswith("-") or is_time_or_number)

    if word.startswith("--"):
        name, joined = re.fullmatch(r"(--[^=]*)(=.*)?", word, re.DOTALL).groups()
        if joined or takes(name) and name in options.long_valued:
            return name in options.long_valued | options.long_optional
        return name in options.long | options.long_optional
    for at, letter in enumerate(word):
        if at == 0:
            continue
        if letter in options.short_optional:
            return True  # the rest of the word is its value
        if letter in options.short_valued:
            return at < len(word) - 1 or takes("-" + letter)
        if "-" + letter in options.maybe_number and re.fullmatch(r"[-+]?[0-9]+", word[at + 1:]):
            return True
        if letter not in options.short:
            return False
    return True


def random_word(rng, long_names):
    kind = rng.randrange(5)
    if kind == 0:
        return rng.choice(sorted(BAD_WORDS))
    if kind == 1:  # a long name cut short, as GNU programs accept
        name = rng.choice(long_names)
        return name[: rng.randint(3, len(name))] + rng.choice(("", "=x", "=/etc/shadow"))
    if kind == 2:  # a listed long name with something added
        return rng.choice(long_names) + rng.choice(("", "x", "=", "=-f", "-all"))
    letters = "".join(rng.choices(string.ascii_letters + string.digits, k=rng.randint(1, 4)))
    return "-" + letters + rng.choice(("", "", "", "=x", "/etc/shadow"))


@pytest.mark.parametrize("program", sorted(RULES))
def test_options_at_scale(program):
    rng = random.Random(f"{SEED} {program}")
    options = OPTIONS.get(program) or getattr(RULES[program], "options", None)
    long_names = sorted(options.long | options.long_valued | options.long_optional) if options else []
    long_names = long_names or ["--output", "--file", "--recursive"]
    accepted = 0
    for _ in range(WORDS_PER_PROGRAM):
        program_word, *rest = shlex.split(rng.choice(PASSING[program]))
        word = random_word(rng, long_names)
        first = rng.random() < 0.5
        words = [program_word, word, *rest] if first else [program_word, *rest, word]
        following = rest[0] if first and rest else None
        verdict = classify(shlex.join(words), NO_LINKS)
        if verdict.tier is not Tier.READ_ONLY:
            continue
        accepted += 1
        assert verdict.argv == tuple(words)
        if first and program in ("head", "tail") and re.fullmatch(r"-[0-9]+", word):
            continue  # `tail -50 FILE`, the old short way to write -n 50
        if program in OWN_WORDS:
            assert re.fullmatch(OWN_WORDS[program], word), words
        elif options is not None:
            assert listed(word, following, options), words
        else:
            assert shlex.join(words) in FORMS, words
    assert options is None or not options.short or accepted  # or the test would prove nothing


def recipe_lines():
    data = pathlib.Path(__file__).resolve().parents[1] / "data_engine"
    types = {t.id: t for t in parse_catalog((data / "catalog.json").read_text(encoding="utf-8"))}
    for file in sorted((data / "faults").glob("*.json")):
        for case in cases(types[file.stem], parse_fault(file.read_text(encoding="utf-8"))):
            for part in ("inject", "fix"):
                for line in getattr(case, part):
                    yield file.stem, part, line


def test_catalog_lines_are_not_read_only():
    lines = list(recipe_lines())
    assert {part for _, part, _ in lines} == {"inject", "fix"} and len(lines) > 100
    assert [entry for entry in lines if classify(entry[2], NO_LINKS).tier is Tier.READ_ONLY] == []
