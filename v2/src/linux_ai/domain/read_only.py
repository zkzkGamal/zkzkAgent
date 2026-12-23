"""v2's read-only rules: which programs run without asking, and with which options.

Phase 3 design §8. The tier still comes from zkzk_shared's CommandPolicy; this
module gives it v2's list, with one check per program. Every allowed option is
listed. Anything else is refused, including GNU's short forms of long options,
which have bypassed lists like this one before (CVE-2026-28363). v2 never
expands ~ or wildcards, so what the user is shown is exactly what runs.
Pure: no I/O. Links are followed through the Paths port.
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Callable
from dataclasses import dataclass
from fnmatch import fnmatchcase

from zkzk_shared.domain.command_policy import FIND_READ_ONLY, Check, CommandPolicy, Paths, Verdict


class Refused(Exception):
    """The command is not read-only. The message is the reason shown to the user and the model."""


# --- Reading a program's options ---


@dataclass(frozen=True)
class Options:
    """The options one program may use."""

    short: str = ""  # letters without a value: -l, or joined: -la
    short_valued: str = ""  # letters with a value: -n 20 or -n20
    long: frozenset[str] = frozenset()  # --name
    long_valued: frozenset[str] = frozenset()  # --name=value or --name value
    long_optional: frozenset[str] = frozenset()  # --name or --name=value, never the next word
    negative: frozenset[str] = frozenset()  # options whose value may be a negative number


_NEGATIVE_NUMBER = re.compile(r"-[0-9]+")


def read_options(
    words: tuple[str, ...], options: Options, program: str = "this program"
) -> tuple[tuple[tuple[str, str | None], ...], tuple[str, ...]]:
    """Split `words` into the options with their values, and the other words, as GNU getopt does.

    Raises Refused for an option that isn't listed exactly, a value that looks
    like an option, and `--`.
    """
    found: list[tuple[str, str | None]] = []
    others: list[str] = []

    def value(name: str, text: str) -> str:
        if text.startswith("-") and not (name in options.negative and _NEGATIVE_NUMBER.fullmatch(text)):
            raise Refused(f"The value of {name} starts with '-', so it could be read as an option.")
        return text

    def not_listed(name: str) -> Refused:
        return Refused(f"{name!r} is not one of {program}'s read-only options.")

    waiting = list(reversed(words))  # a stack: the next word is at the end
    while waiting:
        word = waiting.pop()
        if word == "--":
            raise Refused("'--' is not allowed: leave it out.")
        if word.startswith("--"):
            name, equals, text = word.partition("=")
            if equals and name in options.long_valued | options.long_optional:
                found.append((name, value(name, text)))
            elif not equals and name in options.long | options.long_optional:
                found.append((name, None))
            elif not equals and name in options.long_valued:
                if not waiting:
                    raise Refused(f"{name} needs a value.")
                found.append((name, value(name, waiting.pop())))
            else:
                raise not_listed(name)
        elif word.startswith("-") and word != "-":
            for at, letter in enumerate(word[1:], start=2):
                name = "-" + letter
                if letter in options.short:
                    found.append((name, None))
                elif letter in options.short_valued:
                    if at == len(word) and not waiting:
                        raise Refused(f"{name} needs a value.")
                    found.append((name, value(name, word[at:] or waiting.pop())))
                    break  # the rest of the word was the value
                else:
                    raise not_listed(name)
        else:
            others.append(word)
    return tuple(found), tuple(others)


# --- Files that are never read without the user's yes (design §8.3) ---

# `*` matches inside one folder name; `/**` at the end means that folder and everything below it.
SECRET_PLACES: tuple[str, ...] = (
    # passwords: shadow, gshadow and every copy of them
    "/etc/*shadow*", "/var/backups/*shadow*", "/etc/security/opasswd",
    # private keys
    "/etc/ssh/ssh_host_*_key", "/etc/ssl/private/**", "/etc/letsencrypt/archive/**",
    "/etc/letsencrypt/keys/**", "/etc/letsencrypt/live/*/privkey*.pem", "/etc/wireguard/**",
    "/etc/krb5.keytab",
    # saved Wi-Fi and network passwords
    "/etc/NetworkManager/system-connections/**", "/var/lib/NetworkManager/secret_key",
    "/etc/wpa_supplicant.conf", "/etc/wpa_supplicant/*.conf", "/var/lib/iwd/**", "/etc/ppp/*-secrets",
    # the environment and memory of running programs, also through their threads
    "/proc/*/environ", "/proc/*/mem", "/proc/*/task/*/environ", "/proc/*/task/*/mem",
) + tuple(
    f"{home}/{place}"
    for home in ("/root", "/home/*")
    for place in (
        ".ssh/**", ".gnupg/**", ".mozilla/**", ".config/google-chrome/**", ".config/chromium/**",
        ".config/BraveSoftware/**", ".config/microsoft-edge/**", ".local/share/keyrings/**",
        ".password-store/**", ".aws/**", ".kube/**", ".docker/config.json",
    )
)
# File names that are secret in any folder
SECRET_NAMES: tuple[str, ...] = (
    "*.key", "*_history", ".netrc", ".git-credentials", ".pgpass", ".my.cnf", ".env",
)
# Files in a .ssh folder that hold no secret, and that SSH repairs need
_PUBLIC_IN_SSH = ("*.pub", "config", "known_hosts", "known_hosts.old", "authorized_keys", "authorized_keys2")


def _parts(path: str) -> list[str]:
    return [part for part in posixpath.normpath(path).split("/") if part]


def _fits(parts: list[str], pattern: list[str]) -> bool:
    return all(fnmatchcase(part, wanted) for part, wanted in zip(parts, pattern))


# Each place as (its folder names, whether everything below it counts too)
_PLACES = tuple((_parts(place.removesuffix("/**")), place.endswith("/**")) for place in SECRET_PLACES)


def is_secret(path: str) -> bool:
    """True if `path`, with its links already followed, may hold a password or a private key."""
    parts = _parts(path)
    if not parts:
        return False
    if parts[-2:-1] == [".ssh"] and any(fnmatchcase(parts[-1], name) for name in _PUBLIC_IN_SSH):
        return False
    return any(fnmatchcase(parts[-1], name) for name in SECRET_NAMES) or any(
        _fits(parts, place) and (len(parts) == len(place) or (below and len(parts) > len(place)))
        for place, below in _PLACES
    )


def holds_secret(folder: str) -> bool:
    """True if `folder` is, contains or is inside a secret place. It can't know about SECRET_NAMES."""
    parts = _parts(folder)
    return any(_fits(parts, place) and (below or len(parts) <= len(place)) for place, below in _PLACES)


def _is_device(path: str) -> bool:
    """Reading these can hang, or act on the hardware: opening /dev/watchdog can restart the machine."""
    parts = _parts(path)
    return (parts[:1] == ["dev"] and parts != ["dev", "null"]) or parts in (["proc", "kcore"], ["proc", "kmsg"])


def _holds_device(folder: str) -> bool:
    parts = _parts(folder)
    return parts in ([], ["proc"]) or parts[:1] == ["dev"]


def _full_path(word: str) -> None:
    if word.startswith("~") or any(c in word for c in "*?["):
        raise Refused(f"Write the full path instead of {word!r}: ~ and wildcards are not expanded.")


# --- The rules, one per program ---

# Raises Refused if the program's words are not read-only.
Rule = Callable[[tuple[str, ...], Paths, str], None]


@dataclass(frozen=True)
class FileRule:
    """A program whose other words are file names."""

    options: Options
    reads: bool = False  # shows contents: no secret places, no devices
    opens: bool = False  # opens the file but shows no contents: no devices
    pattern_first: bool = False  # the first other word is a pattern, unless -e gave one
    recursive: frozenset[str] = frozenset()  # the options that go into subfolders
    folders: bool = False  # reads the files in a folder even without such an option

    def __call__(self, words: tuple[str, ...], paths: Paths, program: str) -> None:
        found, others = read_options(words, self.options, program)
        names = {name for name, _ in found}
        if self.pattern_first and not names & {"-e", "--regexp"}:
            others = others[1:]
        recursive = bool(names & self.recursive)
        for word in others or ((".",) if recursive else ()):  # `grep -r x` alone searches this folder
            _full_path(word)
            if not (self.reads or self.opens):
                continue
            real = paths.real(word)
            if _is_device(real):
                raise Refused(f"{word} is a device: reading it can hang or change the machine.")
            if self.reads and is_secret(real):
                raise Refused(f"{word} may hold a password or a private key.")
            if (recursive or self.folders) and (_holds_device(real) or (self.reads and holds_secret(real))):
                raise Refused(f"{word} has secret or device files in it: name a smaller folder.")


# find's tests whose value may start with '-': -mtime -7, -size -10M, -perm -4000
_FIND_NUMBER = re.compile(r"[-+]?[0-9]+[bcwkMG]?")
_FIND_VALUES = {
    **dict.fromkeys(("-size", "-mtime", "-mmin", "-atime", "-amin", "-ctime", "-cmin", "-links"), _FIND_NUMBER),
    "-perm": re.compile(r"[-/]?([0-7]+|[ugoa]*[-+=][rwxXst]*)"),
}


def _find(words: tuple[str, ...], paths: Paths, program: str) -> None:
    """find's words: the folders to start in, then tests from v1's read-only list."""
    in_folders = True
    previous = ""
    for word in words:
        value = _FIND_VALUES.get(previous)
        previous = word
        if value is not None and value.fullmatch(word):
            continue
        if word.startswith("-") and word != "-":
            if word not in FIND_READ_ONLY:
                raise Refused(f"{word!r} is not one of find's read-only options.")
            in_folders = in_folders and word in ("-H", "-L", "-P")
        elif word in ("(", ")", "!", ","):
            in_folders = False
        elif in_folders:
            _full_path(word)  # later words are the values of tests: find matches those patterns itself


def _names(text: str) -> frozenset[str]:
    return frozenset(text.split())


# From the Debian 13 manual pages. Left out: options that write, follow a file for ever,
# read a list of file names, or run another program.
_HEAD = Options(
    short="qvz", short_valued="cn", long=_names("--quiet --silent --verbose --zero-terminated"),
    long_valued=_names("--bytes --lines"), negative=_names("-c -n --bytes --lines"),
)
RULES: dict[str, Rule] = {
    # Files: programs that show contents
    "cat": FileRule(reads=True, options=Options(
        short="AbeEnstTuv",
        long=_names("--show-all --number-nonblank --show-ends --number --squeeze-blank --show-tabs --show-nonprinting"),
    )),
    "head": FileRule(reads=True, options=_HEAD),
    "tail": FileRule(reads=True, options=_HEAD),  # no -f, -F, --follow, --retry, --pid
    "wc": FileRule(reads=True, options=Options(  # no --files0-from
        short="cmlLw", long=_names("--bytes --chars --lines --max-line-length --words"), long_valued=_names("--total"),
    )),
    "grep": FileRule(  # no -f; no -R, which follows links in folders; no -d, -D, which recurse and read devices
        reads=True, pattern_first=True, recursive=_names("-r --recursive"),
        options=Options(
            short="EFGPivwxcLloqsbHhnTZaIrUz", short_valued="emABC",
            long=_names(
                "--extended-regexp --fixed-strings --basic-regexp --perl-regexp --ignore-case --no-ignore-case "
                "--invert-match --word-regexp --line-regexp --count --files-without-match --files-with-matches "
                "--only-matching --quiet --silent --no-messages --byte-offset --with-filename --no-filename "
                "--line-number --initial-tab --null --no-group-separator --text --recursive --line-buffered "
                "--binary --null-data"
            ),
            long_valued=_names(
                "--regexp --max-count --after-context --before-context --context --label --group-separator "
                "--binary-files --exclude --exclude-dir --include"
            ),
        ),
    ),
    "file": FileRule(reads=True, options=Options(  # no -C, -m, -f, -s, -S, -p, -z, -Z
        short="bihkLNr0E",
        long=_names(
            "--brief --mime --mime-type --mime-encoding --keep-going --dereference --no-dereference "
            "--no-pad --raw --print0"
        ),
    )),
    "cmp": FileRule(reads=True, options=Options(
        short="bls", short_valued="in", long=_names("--print-bytes --verbose --quiet --silent"),
        long_valued=_names("--ignore-initial --bytes"),
    )),
    "diff": FileRule(  # no -l, which runs pr; no -r, which follows links in folders; no -X, --from-file, --to-file
        reads=True, folders=True,
        options=Options(
            short="qscuyptTNiEZbwBad", short_valued="CUWFxI",
            long=_names(
                "--normal --brief --report-identical-files --side-by-side --left-column --suppress-common-lines "
                "--show-c-function --expand-tabs --initial-tab --suppress-blank-empty --no-dereference "
                "--new-file --unidirectional-new-file --ignore-case --ignore-tab-expansion --ignore-trailing-space "
                "--ignore-space-change --ignore-all-space --ignore-blank-lines --text --strip-trailing-cr "
                "--minimal --speed-large-files"
            ),
            long_valued=_names("--width --show-function-line --tabsize --exclude --ignore-matching-lines --label"),
            long_optional=_names("--context --unified"),
        ),
    ),
    # Files: programs that show only names, owners, permissions and sizes
    "ls": FileRule(options=Options(  # no -D, --color, --hyperlink: made for programs and terminals
        short="aAbBcCdfFgGhHiklLmnNopqQrRsStuUvxXZ1", short_valued="ITw",
        long=_names(
            "--all --almost-all --author --escape --ignore-backups --directory --file-type --full-time "
            "--group-directories-first --no-group --human-readable --si --dereference-command-line "
            "--dereference-command-line-symlink-to-dir --inode --kibibytes --dereference --numeric-uid-gid "
            "--literal --hide-control-chars --show-control-chars --quote-name --reverse --recursive --size "
            "--context --zero"
        ),
        long_valued=_names(
            "--block-size --format --hide --ignore --indicator-style --quoting-style --sort --time "
            "--time-style --tabsize --width"
        ),
        long_optional=_names("--classify"),
    )),
    "stat": FileRule(options=Options(
        short="Lft", short_valued="c", long=_names("--dereference --file-system --terse"),
        long_valued=_names("--cached --format --printf"),
    )),
    "find": _find,
    "du": FileRule(options=Options(  # no -X, --files0-from
        short="0abcDhHklLmPsSx", short_valued="Bdt",
        long=_names(
            "--null --all --apparent-size --bytes --total --dereference-args --human-readable --inodes "
            "--dereference --count-links --no-dereference --separate-dirs --si --summarize --one-file-system"
        ),
        long_valued=_names("--block-size --max-depth --threshold --time-style --exclude"),
        long_optional=_names("--time"),
    )),
    "namei": FileRule(options=Options(
        short="lvmnoxZ", long=_names("--long --vertical --modes --nosymlinks --owners --mountpoints --context"),
    )),
    "readlink": FileRule(options=Options(
        short="femnqsvz",
        long=_names(
            "--canonicalize --canonicalize-existing --canonicalize-missing --no-newline --quiet --silent "
            "--verbose --zero"
        ),
    )),
    "realpath": FileRule(options=Options(
        short="emLPqsz",
        long=_names(
            "--canonicalize-existing --canonicalize-missing --logical --physical --quiet --strip "
            "--no-symlinks --zero"
        ),
        long_valued=_names("--relative-to --relative-base"),
    )),
    "lsattr": FileRule(opens=True, recursive=_names("-R"), options=Options(short="RVadlpv")),
    "getfacl": FileRule(options=Options(
        short="acdeEsRLPtpn",
        long=_names(
            "--access --omit-header --default --all-effective --no-effective --skip-base --recursive "
            "--logical --physical --tabular --absolute-names --numeric"
        ),
    )),
}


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
