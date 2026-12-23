"""Read-only rules for system, service, user, package, hardware and web programs (Phase 3 design §8.2).

The options come from the Debian 13 manual pages; wpctl has none, so it gets no options.
"""

from __future__ import annotations

import re

from linux_ai.domain.read_only.options import Options, Refused, read_options
from linux_ai.domain.read_only.places import full_path
from linux_ai.domain.read_only.rules import FileRule, Rule, WordRule, check_contents, names, only
from zkzk_shared.domain.command_policy import Paths

# --- Programs that need a rule of their own ---

# ps without a dash: 'aux' and its relatives, but never with an 'e'. `ps e` shows every
# program's environment, which can hold passwords.
_PS_BSD = re.compile(r"-?aux[fw]*|a?x[fw]*|u")
# ps -auxe shows it too: ps first looks for a user "xe", fails, and silently reads the
# letters the other way. So options whose value can fail like that (-u, -U, -g, -t) are left out.
_PS = Options(
    short="eAadNfFljLHyMw", short_valued="opqCO",
    long=names("--forest --headers --no-headers --cumulative --context"),
    long_valued=names("--format --pid --ppid --quick-pid --sort --cols --columns --width --lines --rows"),
)


def _ps(words: tuple[str, ...], paths: Paths, program: str) -> None:
    bsd = bool(words and _PS_BSD.fullmatch(words[0]))
    found, others = read_options(words[1:] if bsd else words, _PS, program)
    if others:
        raise Refused(f"ps with {others[0]!r} could show the environment of every program, which may hold passwords.")
    for name, value in found:
        if bsd and name[1] in _PS.short:
            raise Refused(f"ps can't mix {words[0]!r} with {name}.")
        if value is not None and "env" in value.lower():
            raise Refused("ps could show the environment of every program, which may hold passwords.")


# lsof reads its options in its own way: -i may stand alone or carry an address, and some start with +.
_LSOF_WORD = re.compile(r"-[nPlatRw]+|-[nPlatRw]*i\S*|-s(TCP|UDP):\S+|\+L[0-9]*|-[pucd][^-]\S*")
_LSOF_VALUED = frozenset({"-p", "-u", "-c", "-d"})


def _lsof(words: tuple[str, ...], paths: Paths, program: str) -> None:
    waiting = list(reversed(words))
    while waiting:
        word = waiting.pop()
        if word in _LSOF_VALUED:
            if not waiting or waiting.pop().startswith(("-", "+")):
                raise Refused(f"{word} needs a value.")
        elif word.startswith(("-", "+")):
            if not _LSOF_WORD.fullmatch(word):
                raise Refused(f"{word!r} is not one of lsof's read-only options.")
        else:
            full_path(word)  # a file, or the address of -i


_VISUDO = Options(short="cqs", short_valued="f", long=names("--check --quiet --strict"), long_valued=names("--file"))


def _visudo(words: tuple[str, ...], paths: Paths, program: str) -> None:
    """Only with -c, which checks the rules. Its errors show lines of the file, so the file is checked too."""
    found, others = read_options(words, _VISUDO, program)
    if not {"-c", "--check"} & {name for name, _ in found}:
        raise Refused("visudo is only read-only with -c, which checks the rules without opening an editor.")
    for file in [value for name, value in found if value is not None] + list(others):
        check_contents(file, paths)


_SSH_KEYGEN = Options(short="lv", short_valued="fE")


def _ssh_keygen(words: tuple[str, ...], paths: Paths, program: str) -> None:
    """Only with -l, which shows the fingerprints of the keys in a file. Without -f it would ask for a file."""
    found, others = read_options(words, _SSH_KEYGEN, program)
    files = [value for name, value in found if name == "-f" and value is not None]
    if others or not files or "-l" not in {name for name, _ in found}:
        raise Refused("ssh-keygen is only read-only as 'ssh-keygen -l -f FILE'.")
    for file in files:
        check_contents(file, paths)


_X509_ALONE = names(
    "-noout -text -dates -startdate -enddate -subject -issuer -fingerprint -serial -email -hash -modulus "
    "-pubkey -purpose -ocsp_uri"
)
_X509_VALUED = names("-in -inform -checkend -checkhost -ext -nameopt")


def _openssl(words: tuple[str, ...], paths: Paths, program: str) -> None:
    """Only `openssl x509`, which shows a certificate. Its options have one dash."""
    if words[:1] != ("x509",):
        raise Refused("openssl is only read-only as 'openssl x509'.")
    waiting = list(reversed(words[1:]))
    while waiting:
        word = waiting.pop()
        if word in _X509_ALONE:
            continue
        if word not in _X509_VALUED:
            raise Refused(f"{word!r} is not one of openssl x509's read-only options.")
        value = waiting.pop() if waiting else "-"
        if value.startswith("-"):
            raise Refused(f"{word} needs a value.")
        if word == "-in":
            if not value.startswith("/"):  # -in also takes addresses such as file:/etc/…
                raise Refused(f"Write the full path instead of {value!r}.")
            check_contents(value, paths)


# --- The rules, one per program ---

_USER = r"[\w.@$-]+"
_UNITS = r"[\w@:.\\*?\[\]/-]+"  # systemd matches wildcards in unit names itself
_PACKAGES = r"[\w.+:*?\[\]~=-]+"  # dpkg and apt match wildcards in package names themselves
# apt reads a yes, a no or a number after an option as its value: `-s no` would turn the rehearsal off
_APT_PACKAGE = (
    r"(?!(?i:no|false|without|off|disable|yes|true|with|on|enable|[0-9]+|0[bx][0-9a-f]+)\Z)[a-z0-9][\w.+:~=-]*"
)
_LVM = WordRule(
    options=Options(
        short="av", short_valued="oOS",
        long=names("--all --noheadings --readonly --nosuffix --aligned --verbose"),
        long_valued=names("--options --units --separator --sort --select"),
    ),
    words=r"[\w./+@-]+",
)
_SYSTEMD = names("--no-pager --user --system")

SYSTEM_RULES: dict[str, Rule] = {
    # Disks
    "df": FileRule(options=Options(  # no --sync, which writes and can hang on a dying disk
        short="ahHiklPT", short_valued="Btx",
        long=names("--all --human-readable --si --inodes --local --no-sync --portability --print-type --total"),
        long_valued=names("--block-size --type --exclude-type"), long_optional=names("--output"),
    )),
    "lsblk": FileRule(options=Options(
        short="AabDdfilJmNnOpPrSstvz", short_valued="eIowx",
        long=names(
            "--all --bytes --discard --nodeps --fs --ascii --list --json --perms --noheadings --output-all "
            "--paths --pairs --raw --scsi --inverse --topology --zoned"
        ),
        long_valued=names("--exclude --include --output --width --sort"), long_optional=names("--tree"),
    )),
    "findmnt": FileRule(options=Options(  # no --poll, which waits for ever; no -F, which reads another file
        short="AabCcDefiJklmnPrRsuUvx", short_valued="dMoOStT",
        long=names(
            "--all --ascii --bytes --nocanonicalize --df --evaluate --fstab --mtab --first-only --invert --json "
            "--list --noheadings --output-all --pairs --pseudo --shadowed --raw --real --submounts --uniq "
            "--notruncate --nofsroot --verify --verbose"
        ),
        long_valued=names("--direction --mountpoint --output --options --source --types --target"),
    )),
    "swapon": WordRule(needs=names("--show -s --summary"), options=Options(
        short="s", long=names("--summary --noheadings --raw --bytes --output-all"), long_optional=names("--show"),
    )),
    "lsof": _lsof,
    "lvs": _LVM, "vgs": _LVM, "pvs": _LVM,
    # Processes and memory
    "ps": _ps,
    "top": WordRule(needs=names("-b --batch"), options=Options(  # without -b it waits for keys
        short="bcHi1S", short_valued="ndwopE",
        long=names("--batch --cmdline-toggle --threads-show --idle-toggle"),
        long_valued=names("--iterations --delay --sort-override --pid"), long_optional=names("--width"),
    )),
    "pgrep": WordRule(most=1, words=r".+", options=Options(
        short="acfilnovxw", short_valued="dgGOPstuUr",
        long=names("--count --list-full --full --ignore-case --list-name --newest --oldest --inverse --exact"),
        long_valued=names(
            "--delimiter --pgroup --group --older --parent --session --terminal --euid --uid --runstates"
        ),
    )),
    "free": WordRule(options=Options(  # no -s, -c, which repeat
        short="bkmghwltv",
        long=names("--bytes --kibi --mebi --gibi --human --wide --lohi --line --si --total --committed"),
    )),
    "uptime": WordRule(options=Options(short="ps", long=names("--pretty --since"))),
    # Services, logs and startup
    "systemctl": WordRule(  # no -H, -M, --root, --image: other machines and other systems
        bare=True, words=_UNITS, never_alone=names("show"),  # alone it shows the environment of all services
        commands=names(
            "status show cat is-active is-enabled is-failed is-system-running list-units list-unit-files "
            "list-timers list-sockets list-paths list-automounts list-dependencies list-jobs get-default"
        ),
        options=Options(
            short="alqr", short_valued="tpPno",
            long=_SYSTEMD | names(
                "--all --full --failed --quiet --recursive --reverse --after --before --with-dependencies "
                "--value --show-types --no-legend --plain --no-ask-password"
            ),
            long_valued=names("--state --type --property --lines --output --timestamp --legend"),
        ),
    ),
    "journalctl": WordRule(  # no -f; nothing that deletes, rotates, writes or reads other journals
        words=r"[A-Z_][A-Z0-9_]*=.*|\+|/[\w./+@-]+",  # FIELD=value, or a program's path
        options=Options(
            short="abelmqrxkN", short_valued="unptTgoSUF", maybe_number=names("-b --boot"),
            negative=names("-S -U --since --until"),
            long=_SYSTEMD | names(
                "--all --full --no-full --pager-end --merge --quiet --reverse --catalog --dmesg --no-hostname "
                "--utc --truncate-newline --list-boots --list-invocations --disk-usage --fields --header"
            ),
            long_valued=names(
                "--unit --user-unit --identifier --exclude-identifier --priority --facility --grep --output "
                "--output-fields --lines --since --until --field"
            ),
            long_optional=names("--boot --case-sensitive"),
        ),
    ),
    "systemd-analyze": WordRule(  # no cat-config and verify, which show other files
        bare=True, commands=names("time blame critical-chain"), words=_UNITS,
        options=Options(long=_SYSTEMD, long_valued=names("--fuzz")),
    ),
    "loginctl": WordRule(
        bare=True, words=_USER,
        commands=names(
            "list-sessions list-users list-seats session-status user-status seat-status show-session show-user"
        ),
        options=Options(
            short="al", short_valued="pno", long=names("--all --full --value --no-pager"),
            long_valued=names("--property --lines --output"),
        ),
    ),
    # This system
    "uname": WordRule(options=Options(
        short="asnrvmpio",
        long=names(
            "--all --kernel-name --nodename --kernel-release --kernel-version --machine --processor "
            "--hardware-platform --operating-system"
        ),
    )),
    "hostname": WordRule(options=Options(  # a word would be the new name
        short="aAdfiIs",
        long=names("--alias --all-fqdns --domain --fqdn --long --ip-address --all-ip-addresses --short"),
    )),
    "date": WordRule(words=r"\+.*", most=1, options=Options(  # a word without + would set the clock
        short="uR", short_optional="I", short_valued="d", long=names("--utc --universal --rfc-email"),
        long_valued=names("--date --rfc-3339"), long_optional=names("--iso-8601"),
    )),
    "timedatectl": WordRule(
        # no timesync-status and show-timesync: they start a stopped systemd-timesyncd
        bare=True, commands=names("status show list-timezones"),
        options=Options(
            short="a", short_valued="pP", long=names("--all --value --no-pager"), long_valued=names("--property"),
        ),
    ),
    "id": WordRule(words=_USER, options=Options(
        short="aGgnruzZ", long=names("--context --group --groups --name --real --user --zero"),
    )),
    "groups": WordRule(words=_USER),
    "whoami": only(""),
    # sysctl: name=value would write, and a name with .. could leave /proc/sys
    "sysctl": WordRule(words=r"[\w-]+([./][\w-]+)*", options=Options(
        short="aeNn", short_valued="r", long=names("--all --ignore --names --values"), long_valued=names("--pattern"),
    )),
    "lsmod": only(""),
    "modinfo": WordRule(words=r"[\w.-]+", options=Options(  # a module's name, not a file
        short="adlpn0", short_valued="Fk",
        long=names("--author --description --license --parameters --filename --null"), long_valued=names("--field"),
    )),
    # lspci: -xxx can crash devices, and -q asks the network
    "lspci": WordRule(options=Options(short="mtvkbDn", short_valued="sd")),
    "lsusb": WordRule(options=Options(short="vt", short_valued="sd", long=names("--verbose --tree"))),
    "which": WordRule(words=r"[\w.+-]+", options=Options(short="as")),
    # Users and login
    "chage": WordRule(needs=names("-l --list"), words=_USER, most=1, options=Options(
        short="li", long=names("--list --iso8601"),
    )),
    "passwd": WordRule(needs=names("-S --status"), words=_USER, most=1, options=Options(
        short="Sa", long=names("--status --all"),
    )),
    "visudo": _visudo,
    "ssh-keygen": _ssh_keygen,
    "crontab": WordRule(needs=names("-l"), options=Options(short="l", short_valued="u")),
    "sshd": WordRule(needs=names("-t -T -G"), options=Options(short="tTGq", short_valued="C")),
    # Packages
    "dpkg": WordRule(
        words=rf"{_PACKAGES}|/[\w./+@*-]*",  # -S finds the package of a file
        needs=names(
            "-l --list -s --status -L --listfiles -S --search -V --verify -C --audit --print-architecture "
            "--print-foreign-architectures --get-selections"
        ),
        options=Options(short="lsLSVC", long=names(
            "--list --status --listfiles --search --verify --audit --print-architecture "
            "--print-foreign-architectures --get-selections --no-pager"
        )),
    ),
    "dpkg-query": WordRule(
        words=rf"{_PACKAGES}|/[\w./+@*-]*", needs=names("-l --list -s --status -L --listfiles -S --search -W --show"),
        options=Options(short="lsLSW", long=names("--list --status --listfiles --search --show --no-pager")),
    ),
    "apt-cache": WordRule(
        commands=names("policy show showpkg depends rdepends madison search pkgnames"), words=_PACKAGES,
        options=Options(short="anqi", long=names(
            "--all-versions --names-only --installed --quiet --important --no-recommends --no-suggests --recurse"
        )),
    ),
    "apt-mark": WordRule(commands=names("showhold showauto showmanual"), words=_PACKAGES),
    "apt-get": WordRule(  # only a rehearsal; update and download would use the network even then
        needs=names("-s --simulate --just-print --dry-run --recon --no-act"),
        commands=names("install remove purge upgrade dist-upgrade autoremove check"), words=_APT_PACKAGE,
        options=Options(short="sfyqV", long=names(
            "--simulate --just-print --dry-run --recon --no-act --fix-broken --yes --assume-yes --assume-no --quiet "
            "--verbose-versions --no-install-recommends --only-upgrade --no-upgrade --with-new-pkgs --purge --reinstall"
        )),
    ),
    # Desktop hardware
    "rfkill": WordRule(bare=True, commands=names("list"), words=r"\w+", options=Options(
        short="Jnr", short_valued="o", long=names("--json --noheadings --raw --output-all"),
        long_valued=names("--output"),
    )),
    "wpctl": WordRule(
        commands=names("status inspect get-volume"), words=r"[0-9]+|@DEFAULT(_AUDIO)?_(SINK|SOURCE)@", most=1,
    ),
    "pactl": WordRule(  # no -s, which connects to another machine
        commands=names(
            "info list stat get-default-sink get-default-source get-sink-volume get-sink-mute get-source-volume "
            "get-source-mute"
        ),
        words=r"[\w@.-]+", options=Options(short_valued="f", long_valued=names("--format")),
    ),
    "aplay": only("-l", "-L", "--list-devices", "--list-pcms"),  # with a file it plays it
    # Web servers. Like every start of nginx, `nginx -t` creates its log files, its temporary folders and
    # an empty pid file if they are missing (ngx_init_cycle in nginx's source). It changes nothing that exists.
    "nginx": only("-t", "-T", "-t -q", "-v", "-V"),
    "apache2ctl": only("configtest", "-t", "-S", "-M", "-v", "-V"),
    "openssl": _openssl,
}
