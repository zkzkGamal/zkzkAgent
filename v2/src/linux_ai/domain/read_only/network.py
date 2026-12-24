"""Read-only rules for network programs, and the small network tests that need no question (design §8.4).

A test can still carry a few characters out in a host name. Everything that could
carry more is refused: longer addresses, data, headers, payloads and redirects.
"""

from __future__ import annotations

import re

from linux_ai.domain.read_only.options import Options, Refused, read_options
from linux_ai.domain.read_only.rules import Rule, WordRule, names, only
from zkzk_shared.domain.command_policy import Paths

_HOST = r"[A-Za-z0-9.:%_-]+"  # a name or an address

# ip reads shortened words too (`ip link s eth0 down` is `set`), so only these exact ones pass.
_IP_OPTIONS = names("-4 -6 -br -brief -s -stats -statistics -d -details -o -oneline -j -json -p -pretty -h -human")
_IP_OBJECTS = names("a addr address l link r route rule n neigh neighbor neighbour")
_IP_SHOW = names("show list ls")


def _ip(words: tuple[str, ...], paths: Paths, program: str) -> None:
    waiting = list(reversed(words))
    while waiting and waiting[-1].startswith("-"):
        option = waiting.pop()
        if option not in _IP_OPTIONS:
            raise Refused(f"{option!r} is not one of ip's read-only options.")
    what = waiting.pop() if waiting else ""
    if what not in _IP_OBJECTS:
        raise Refused("ip is only read-only for address, link, route, rule and neigh.")
    action = waiting.pop() if waiting else "show"
    if action not in _IP_SHOW and not (action == "get" and what in ("r", "route")):
        raise Refused(f"'ip {what} {action}' is not on the read-only list.")
    for word in waiting:  # what to show: after `show` and `get`, no word can change anything
        if not re.fullmatch(r"[\w.:/@%+][\w.:/@%+-]*", word):
            raise Refused(f"ip can't be read-only with {word!r} here.")


_PING = Options(short="46nqDOv", short_valued="cwWI")  # no -f, -i, -l: floods; no -p: our own data


def _ping(words: tuple[str, ...], paths: Paths, program: str) -> None:
    found, hosts = read_options(words, _PING, program)
    counts = [value or "" for name, value in found if name == "-c"]
    if not counts or not all(re.fullmatch(r"[1-5]", count) for count in counts):
        raise Refused("ping needs -c with 1 to 5 packets.")
    if len(hosts) != 1 or not re.fullmatch(_HOST, hosts[0]):
        raise Refused("ping needs exactly one host.")


_CURL = Options(
    short="sSfIivk46", short_valued="mo",
    long=names("--silent --show-error --fail --head --include --verbose --insecure --ipv4 --ipv6"),
    long_valued=names("--max-time --connect-timeout --output"),
)
_SCHEME = r"https?" + "://"
_THIS_MACHINE = re.compile(_SCHEME + r"(127\.0\.0\.1|localhost|\[::1\])(:[0-9]+)?(/[^\s\\]*)?")
_FRONT_PAGE = re.compile(_SCHEME + r"[A-Za-z0-9.-]+(:[0-9]+)?/?")


def _curl(words: tuple[str, ...], paths: Paths, program: str) -> None:
    found, addresses = read_options(words, _CURL, program)
    if any(name in ("-o", "--output") and value != "/dev/null" for name, value in found):
        raise Refused("curl may only save to /dev/null.")
    if len(addresses) != 1:
        raise Refused("curl needs exactly one address.")
    if not (_THIS_MACHINE.fullmatch(addresses[0]) or _FRONT_PAGE.fullmatch(addresses[0])):
        raise Refused("curl may open any page on this machine, but only the front page of another site.")
    page = _THIS_MACHINE.fullmatch(addresses[0])
    if page and re.search(r"[\[\]{}]", page[3] or ""):
        raise Refused("curl reads [1-9] or {a,b} in an address as many pages: ask for one page.")


# nmcli reads shortened words too (`nmcli r wifi off`), so only these exact forms pass.
_NMCLI = Options(
    short="tp", short_valued="fgm", long=names("--terse --pretty --active"),
    long_valued=names("--fields --get-values --mode"),
)
_NMCLI_FORMS = {  # the words -> how many more may follow: names of devices or connections
    (): 0, ("general",): 0, ("general", "status"): 0, ("general", "permissions"): 0,
    ("device",): 0, ("device", "status"): 0, ("device", "show"): 1,
    ("device", "wifi"): 0, ("device", "wifi", "list"): 0,
    ("connection",): 0, ("connection", "show"): 9,
    ("radio",): 0, ("radio", "all"): 0, ("radio", "wifi"): 0, ("radio", "wwan"): 0,
    ("networking",): 0, ("networking", "connectivity"): 0,
}
_NMCLI_SHORT = {"dev": "device", "con": "connection"}


def _nmcli(words: tuple[str, ...], paths: Paths, program: str) -> None:
    """Never with -s, which shows saved Wi-Fi passwords."""
    _, others = read_options(words, _NMCLI, program)
    if others:
        others = (_NMCLI_SHORT.get(others[0], others[0]), *others[1:])
    if not any(others[: len(form)] == form and len(others) <= len(form) + more for form, more in _NMCLI_FORMS.items()):
        raise Refused(f"'nmcli {' '.join(others)}' is not on the read-only list.")


def _iw(words: tuple[str, ...], paths: Paths, program: str) -> None:
    if words in (("dev",), ("list",), ("phy",), ("reg", "get")):
        return
    if len(words) == 3 and words[0] == "dev" and words[2] in ("link", "info") and re.fullmatch(r"\w[\w.-]*", words[1]):
        return
    raise Refused("iw is only read-only as 'iw dev', 'iw dev NAME link' or 'info', 'iw list' and 'iw reg get'.")


_IPTABLES = WordRule(  # no -F, -Z, -A and the like; no --modprobe, which runs a program
    needs=names("-L --list -S --list-rules"), words=r"[\w-]+", most=2,
    options=Options(
        short="LSnvx", short_valued="t",
        long=names("--list --list-rules --numeric --verbose --exact --line-numbers"), long_valued=names("--table"),
    ),
)

NETWORK_RULES: dict[str, Rule] = {
    "ip": _ip,
    "ss": WordRule(  # no -K, which closes connections; no -D, which writes a file; no -F, -N, -E
        words=r"[\w.:/=!()\[\]*, -]+",  # a filter, such as `state listening` or 'sport = :80'
        options=Options(
            short="HOnalpoemiTsZz460tudwxSM", short_valued="fA",
            long=names(
                "--no-header --oneline --numeric --all --listening --processes --options --extended --memory --info "
                "--threads --summary --context --contexts --ipv4 --ipv6 --packet --tcp --udp --dccp --raw --unix "
                "--sctp --mptcp"
            ),
            long_valued=names("--family --query --socket"),
        ),
    ),
    "ping": _ping,
    "curl": _curl,
    "getent": WordRule(  # never shadow and gshadow; hosts asks the DNS server, so one name at a time
        commands=names("passwd group services protocols hosts ahosts ahostsv4 ahostsv6"), words=r"[\w.@$:-]+", most=1,
    ),
    # no resolvectl: even `resolvectl status` starts a stopped systemd-resolved, which hides the problem.
    # networkctl doesn't start systemd-networkd (tried on Debian 13).
    "networkctl": WordRule(bare=True, commands=names("list status"), words=r"[\w.@:*?\[\]-]+", options=Options(
        short="asl", short_valued="n", long=names("--all --stats --full --no-legend --no-pager"),
        long_valued=names("--lines"),
    )),
    "nmcli": _nmcli,
    "nft": only("list ruleset", "-a list ruleset", "list tables"),
    "iptables": _IPTABLES, "ip6tables": _IPTABLES,
    "ufw": only("status", "status verbose", "status numbered"),
    "iw": _iw,
}
