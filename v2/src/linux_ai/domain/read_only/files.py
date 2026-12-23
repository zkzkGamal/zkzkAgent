"""Read-only rules for the file programs (Phase 3 design §8.2)."""

from __future__ import annotations

import re

from linux_ai.domain.read_only.options import Options, Refused
from linux_ai.domain.read_only.places import full_path
from linux_ai.domain.read_only.rules import FileRule, Rule, names
from zkzk_shared.domain.command_policy import FIND_READ_ONLY, Paths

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
            full_path(word)  # later words are the values of tests: find matches those patterns itself


# From the Debian 13 manual pages. Left out: options that write, follow a file for ever,
# read a list of file names, or run another program.
_HEAD = Options(
    short="qvz", short_valued="cn", long=names("--quiet --silent --verbose --zero-terminated"),
    long_valued=names("--bytes --lines"), negative=names("-c -n --bytes --lines"),
)
FILE_RULES: dict[str, Rule] = {
    # Files: programs that show contents
    "cat": FileRule(reads=True, options=Options(
        short="AbeEnstTuv",
        long=names("--show-all --number-nonblank --show-ends --number --squeeze-blank --show-tabs --show-nonprinting"),
    )),
    "head": FileRule(reads=True, count_first=True, options=_HEAD),
    "tail": FileRule(reads=True, count_first=True, options=_HEAD),  # no -f, -F, --follow, --retry, --pid
    "wc": FileRule(reads=True, options=Options(  # no --files0-from
        short="cmlLw", long=names("--bytes --chars --lines --max-line-length --words"), long_valued=names("--total"),
    )),
    "grep": FileRule(  # no -f; no -R, which follows links in folders; no -d, -D, which recurse and read devices
        reads=True, pattern_first=True, recursive=names("-r --recursive"),
        options=Options(
            short="EFGPivwxcLloqsbHhnTZaIrUz", short_valued="emABC",
            long=names(
                "--extended-regexp --fixed-strings --basic-regexp --perl-regexp --ignore-case --no-ignore-case "
                "--invert-match --word-regexp --line-regexp --count --files-without-match --files-with-matches "
                "--only-matching --quiet --silent --no-messages --byte-offset --with-filename --no-filename "
                "--line-number --initial-tab --null --no-group-separator --text --recursive --line-buffered "
                "--binary --null-data"
            ),
            long_valued=names(
                "--regexp --max-count --after-context --before-context --context --label --group-separator "
                "--binary-files --exclude --exclude-dir --include"
            ),
        ),
    ),
    "file": FileRule(reads=True, options=Options(  # no -C, -m, -f, -s, -S, -p, -z, -Z
        short="bihkLNr0E",
        long=names(
            "--brief --mime --mime-type --mime-encoding --keep-going --dereference --no-dereference "
            "--no-pad --raw --print0"
        ),
    )),
    "cmp": FileRule(reads=True, options=Options(
        short="bls", short_valued="in", long=names("--print-bytes --verbose --quiet --silent"),
        long_valued=names("--ignore-initial --bytes"),
    )),
    "diff": FileRule(  # no -l, which runs pr; no -r, which follows links in folders; no -X, --from-file, --to-file
        reads=True, folders=True,
        options=Options(
            short="qscuyptTNiEZbwBad", short_valued="CUWFxI",
            long=names(
                "--normal --brief --report-identical-files --side-by-side --left-column --suppress-common-lines "
                "--show-c-function --expand-tabs --initial-tab --suppress-blank-empty --no-dereference "
                "--new-file --unidirectional-new-file --ignore-case --ignore-tab-expansion --ignore-trailing-space "
                "--ignore-space-change --ignore-all-space --ignore-blank-lines --text --strip-trailing-cr "
                "--minimal --speed-large-files"
            ),
            long_valued=names("--width --show-function-line --tabsize --exclude --ignore-matching-lines --label"),
            long_optional=names("--context --unified"),
        ),
    ),
    # Files: programs that show only names, owners, permissions and sizes
    "ls": FileRule(options=Options(  # no -D, --color, --hyperlink: made for programs and terminals
        short="aAbBcCdfFgGhHiklLmnNopqQrRsStuUvxXZ1", short_valued="ITw",
        long=names(
            "--all --almost-all --author --escape --ignore-backups --directory --file-type --full-time "
            "--group-directories-first --no-group --human-readable --si --dereference-command-line "
            "--dereference-command-line-symlink-to-dir --inode --kibibytes --dereference --numeric-uid-gid "
            "--literal --hide-control-chars --show-control-chars --quote-name --reverse --recursive --size "
            "--context --zero"
        ),
        long_valued=names(
            "--block-size --format --hide --ignore --indicator-style --quoting-style --sort --time "
            "--time-style --tabsize --width"
        ),
        long_optional=names("--classify"),
    )),
    "stat": FileRule(options=Options(
        short="Lft", short_valued="c", long=names("--dereference --file-system --terse"),
        long_valued=names("--cached --format --printf"),
    )),
    "find": _find,
    "du": FileRule(options=Options(  # no -X, --files0-from
        short="0abcDhHklLmPsSx", short_valued="Bdt",
        long=names(
            "--null --all --apparent-size --bytes --total --dereference-args --human-readable --inodes "
            "--dereference --count-links --no-dereference --separate-dirs --si --summarize --one-file-system"
        ),
        long_valued=names("--block-size --max-depth --threshold --time-style --exclude"),
        long_optional=names("--time"),
    )),
    "namei": FileRule(options=Options(
        short="lvmnoxZ", long=names("--long --vertical --modes --owners --mountpoints --context"),
    )),
    "readlink": FileRule(options=Options(
        short="femnqsvz",
        long=names(
            "--canonicalize --canonicalize-existing --canonicalize-missing --no-newline --quiet --silent "
            "--verbose --zero"
        ),
    )),
    "realpath": FileRule(options=Options(
        short="emLPqsz",
        long=names(
            "--canonicalize-existing --canonicalize-missing --logical --physical --quiet --strip "
            "--no-symlinks --zero"
        ),
        long_valued=names("--relative-to --relative-base"),
    )),
    "lsattr": FileRule(opens=True, recursive=names("-R"), options=Options(short="RVadlpv")),
    "getfacl": FileRule(options=Options(
        short="acdeEsRLPtpn",
        long=names(
            "--access --omit-header --default --all-effective --no-effective --skip-base --recursive "
            "--logical --physical --tabular --absolute-names --numeric"
        ),
    )),
}
