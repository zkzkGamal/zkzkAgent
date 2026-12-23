"""The eight collectors: the commands behind each one, and the lines that matter (Phase 3 design §6).

They show real lines of real commands, so the model and the user see Linux as it
is. A healthy part takes one short line. Something that could not be seen is
always named: it must never look healthy. Pure: application/observe.py runs the
commands, and shorten.py cuts the text to size.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from linux_ai.domain.ran import Ran
from linux_ai.domain.reply import COLLECTORS
from linux_ai.domain.shorten import Kind

NOTHING = "none"
DISK_FULL_PERCENT = 80
TOP_BY_CPU = 4
TOP_BY_MEMORY = 3


@dataclass(frozen=True)
class Collector:
    name: str
    commands: tuple[tuple[str, ...], ...]
    kind: Kind
    show: Callable[[tuple[Ran, ...]], str]  # what the commands gave -> the lines that matter, or `none`


def _lines(ran: Ran) -> list[str]:
    return [line.rstrip() for line in ran.output.split("\n") if line.strip()]


def _problem(program: str, ran: Ran) -> list[str]:
    """Why a command gave no good answer, as lines; empty if it did."""
    if ran.note is not None:
        return [f"{program}: {ran.note}"]
    return [f"{program}: exit {ran.exit_code}"] if ran.exit_code else []


def _whole(program: str, ran: Ran) -> list[str]:
    """All lines, and the problem first if there is one."""
    return _problem(program, ran) + _lines(ran)


def _text(lines: Iterable[str]) -> str:
    return "\n".join(lines) or NOTHING


# --- system ---


def _system(rans: tuple[Ran, ...]) -> str:
    release, kernel, uptime, clock, packages = rans
    names = [line for line in _lines(release) if line.startswith("PRETTY_NAME=")]
    lines = names or _whole("cat", release)
    lines += _whole("uname", kernel) + _whole("uptime", uptime) + _whole("timedatectl", clock)
    return _text(lines + _broken_packages(packages))


def _broken_packages(audit: Ran) -> list[str]:
    """dpkg --audit explains every problem at length: keep its first line and the packages."""
    if audit.note == "not installed":  # not a Debian system
        return []
    if audit.note is not None or not audit.output.strip():
        return _problem("dpkg", audit)
    kept: list[str] = []
    new_part = True
    for line in _lines(audit):
        package = line.startswith(" ")
        if package or new_part:
            kept.append(line)
        new_part = package  # the text after a list of packages starts the next problem
    return kept


# --- errors and kernel ---

_HIDDEN = "(some messages are hidden: run as root to see all)"
# journalctl's own two messages about it. A program's message starts with a date, so it can't look like them.
_NOT_ALLOWED = ("Hint: ", "No journal files were opened due to insufficient permissions.")


def _journal(rans: tuple[Ran, ...]) -> str:
    ran = rans[0]
    lines = _lines(ran)
    hidden = [at for at, line in enumerate(lines) if line.startswith(_NOT_ALLOWED)]
    explained = set(hidden)
    for at in hidden:  # the hint goes on in the indented lines after it
        while at + 1 < len(lines) and lines[at + 1].startswith("      "):
            at += 1
            explained.add(at)
    kept = [line for at, line in enumerate(lines) if at not in explained and not line.startswith("-- ")]
    problem = [] if hidden else _problem("journalctl", ran)
    return _text(([_HIDDEN] if hidden else []) + kept + problem)


# --- disk ---

# CDs, snaps and other images: always read-only and always 100% full, and neither is a problem
_IMAGES = ("squashfs", "erofs", "iso9660", "udf")


def _disk(rans: tuple[Ran, ...]) -> str:
    space, inodes, mounts, counters = rans
    return _text(
        _filling_up(space, always_root=True) + _filling_up(inodes, always_root=False) + _read_only(mounts)
        + _ext4_errors(counters)
    )


def _filling_up(ran: Ran, always_root: bool) -> list[str]:
    """The filesystems that are nearly full, and `/` if asked. df ends with an error if it can't read one mount."""
    header, shown, errors, others = [], [], [], 0
    for line in _lines(ran):
        cells = line.split(None, 5)
        if line.startswith("df: "):
            errors.append(line)
        elif cells[0] == "Filesystem":
            header = [line]
        elif len(cells) == 6 and re.fullmatch(r"[0-9]+%|-", cells[4]):
            used = int(cells[4][:-1] or 0)
            if used >= DISK_FULL_PERCENT or (always_root and cells[5] == "/"):
                shown.append(line)
            else:
                others += 1
    if not header or ran.note is not None:
        return _whole("df", ran)
    if always_root and others:
        filesystems = "filesystem, " if others == 1 else "filesystems, all "
        shown.append(f"({others} more {filesystems}below {DISK_FULL_PERCENT}%)")
    return errors + (header + shown if shown else [])


def _read_only(ran: Ran) -> list[str]:
    found = _problem("findmnt", ran)
    for line in _lines(ran):
        cells = line.split(" ")
        if len(cells) != 4:
            continue
        target, source, kind, options = cells
        if source.startswith("/dev/") and "ro" in options.split(",") and kind not in _IMAGES:
            found.append(f"read-only: {target} {source} {kind}")
    return found


def _ext4_errors(ran: Ran) -> list[str]:
    """ext4 counts its errors until fsck repairs the disk. After one it may stop all writing, and since
    Linux 6.12 the mount options still say `rw` then. grep finds nothing on a healthy machine (exit 1),
    and no folder on one without ext4 (exit 2)."""
    found = _problem("grep", ran) if ran.note is not None else []
    return found + [re.sub(r"^/sys/fs/ext4/([^/]+)/errors_count:", r"ext4 errors: \1 ", line) for line in _lines(ran)]


# --- processes ---


@dataclass(frozen=True)
class _Process:
    row: str
    cpu: float
    memory: float


def _processes(rans: tuple[Ran, ...]) -> str:
    """From top's second measurement: its first one is an average since each program started."""
    lines = _lines(rans[0])
    starts = [at for at, line in enumerate(lines) if line.startswith("top - ")]
    if len(starts) < 2 or _problem("top", rans[0]):
        return _text(_whole("top", rans[0]))
    block = lines[starts[-1]:]
    found = [process for process in map(_process, block) if process is not None]
    busiest = sorted((p for p in found if p.cpu > 0), key=lambda p: -p.cpu)[:TOP_BY_CPU]
    largest = sorted(found, key=lambda p: -p.memory)[:TOP_BY_MEMORY]
    shown = busiest + [process for process in largest if process not in busiest]
    return _text([block[0], "PID USER %CPU %MEM COMMAND"] + [process.row for process in shown])


def _process(line: str) -> _Process | None:
    # PID USER PR NI VIRT RES SHR S %CPU %MEM TIME+ COMMAND
    cells = line.split(None, 11)
    if len(cells) != 12 or not cells[0].isdecimal() or cells[11] == "top":  # top is only here because we look
        return None
    pid, user, cpu, memory, command = cells[0], cells[1], cells[8], cells[9], cells[11]
    if not all(re.fullmatch(r"[0-9]+(\.[0-9]+)?", number) for number in (cpu, memory)):
        return None
    return _Process(f"{pid} {user} {cpu} {memory} {command}", float(cpu), float(memory))


# --- network ---

_VIRTUAL = ("docker", "br-", "veth", "virbr", "vnet")


def _network(rans: tuple[Ran, ...]) -> str:
    links, route, dns = rans
    lines = _problem("ip", links)
    names = [line for line in _lines(links) if line.split()[0] != "lo"]
    real = [line for line in names if not line.startswith(_VIRTUAL)]
    lines += real or ([] if lines else ["no network interface"])
    if len(names) > len(real):
        count = len(names) - len(real)
        lines.append(f"({count} virtual interface{'' if count == 1 else 's'} not shown)")
    lines += _whole("ip", route) or ["no default route"]
    if dns.note is not None:
        lines += _problem("cat", dns)
    elif dns.exit_code:  # a missing file or a broken link: the error says it all
        lines += _lines(dns) or _problem("cat", dns)
    else:
        servers = [line for line in _lines(dns) if line.startswith(("nameserver", "search"))]
        lines += servers if any(line.startswith("nameserver") for line in servers) else [
            *servers, "no DNS server in /etc/resolv.conf",
        ]
    return _text(lines)


# --- The collectors ---


def _command(text: str) -> tuple[str, ...]:
    return tuple(text.split())


_REAL_DISKS = " ".join(f"-x {kind}" for kind in (*_IMAGES, "efivarfs"))
_SPECS = (
    Collector("system", kind=Kind.EXACT, show=_system, commands=(
        _command("cat /etc/os-release"), _command("uname -sr"), _command("uptime -p"),
        _command("timedatectl show -p Timezone -p NTPSynchronized -p TimeUSec"), _command("dpkg --audit"),
    )),
    # errors: every source but the kernel, which has its own collector. The journal leaves it out
    # before it takes the newest 500, so a flood of disk errors can't push the others away.
    Collector("errors", kind=Kind.LOG, show=_journal, commands=(
        _command(
            "journalctl -b -p err -n 500 -o short --no-hostname --no-pager _TRANSPORT=audit _TRANSPORT=driver "
            "_TRANSPORT=syslog _TRANSPORT=journal _TRANSPORT=stdout"
        ),
    )),
    # auto-restart: a service that crashes again and again, which `systemctl --failed` misses
    Collector("failed_units", kind=Kind.TABLE, show=lambda rans: _text(_whole("systemctl", rans[0])), commands=(
        _command("systemctl list-units --state=failed,auto-restart --plain --no-legend --no-pager"),
    )),
    Collector("kernel", kind=Kind.LOG, show=_journal, commands=(
        _command("journalctl -k -b -p warning -n 500 -o short --no-hostname --no-pager"),
    )),
    Collector("disk", kind=Kind.TABLE, show=_disk, commands=(
        _command(f"df -hl {_REAL_DISKS}"), _command(f"df -il {_REAL_DISKS}"),
        _command("findmnt -rn -o TARGET,SOURCE,FSTYPE,OPTIONS"),
        _command("grep -rs [1-9] /sys/fs/ext4 --include=errors_count"),
    )),
    Collector("memory", kind=Kind.TABLE, show=lambda rans: _text(_whole("free", rans[0])), commands=(
        _command("free -m"),
    )),
    Collector("processes", kind=Kind.TABLE, show=_processes, commands=(_command("top -b -n 2 -d 1 -w 200"),)),
    Collector("network", kind=Kind.TABLE, show=_network, commands=(
        _command("ip -brief address"), _command("ip route show default"), _command("cat /etc/resolv.conf"),
    )),
)
COLLECTOR_SPECS: Mapping[str, Collector] = MappingProxyType(
    {name: next(spec for spec in _SPECS if spec.name == name) for name in COLLECTORS}
)
