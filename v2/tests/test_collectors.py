"""The eight collectors: what each one runs, and which lines it keeps (Phase 3 design §6)."""

import random
import shlex

import pytest

from fake_paths import NO_LINKS
from linux_ai.domain.collectors import COLLECTOR_SPECS
from linux_ai.domain.ran import Ran
from linux_ai.domain.read_only import classify
from linux_ai.domain.reply import COLLECTORS
from linux_ai.domain.shorten import Kind
from samples import HEALTHY, HINT, ok
from zkzk_shared.domain.command_policy import Tier

HIDDEN = "(some messages are hidden: run as root to see all)"


def show(name, *rans):
    return COLLECTOR_SPECS[name].show(rans)


def test_names_match_reply_format():
    assert tuple(COLLECTOR_SPECS) == COLLECTORS
    assert [spec.name for spec in COLLECTOR_SPECS.values()] == list(COLLECTORS)


def test_every_collector_command_is_read_only():
    commands = [command for spec in COLLECTOR_SPECS.values() for command in spec.commands]
    for command in commands:
        verdict = classify(shlex.join(command), NO_LINKS)
        assert (verdict.tier, verdict.argv) == (Tier.READ_ONLY, command), verdict.reason


def test_first_look_sends_nothing_to_the_network():
    programs = {command[0] for spec in COLLECTOR_SPECS.values() for command in spec.commands}
    assert not programs & {"ping", "curl", "getent", "resolvectl", "nmcli"}


def test_only_the_journal_is_a_log():
    assert [name for name, spec in COLLECTOR_SPECS.items() if spec.kind is Kind.LOG] == ["errors", "kernel"]


# --- A healthy machine ---


@pytest.mark.parametrize("name", ["errors", "failed_units", "kernel"])
def test_nothing_to_report_is_one_word(name):
    assert show(name, *HEALTHY[name]) == "none"


def test_healthy_system():
    assert show("system", *HEALTHY["system"]).splitlines() == [
        'PRETTY_NAME="Debian GNU/Linux 13 (trixie)"', "Linux 6.12.48+deb13-amd64", "up 3 hours, 12 minutes",
        "Timezone=Africa/Cairo", "NTPSynchronized=yes", "TimeUSec=Thu 2026-12-17 10:00:00 EET",
    ]


def test_healthy_disk():
    lines = show("disk", *HEALTHY["disk"]).splitlines()
    assert [" ".join(line.split()) for line in lines] == [
        "Filesystem Size Used Avail Use% Mounted on", "/dev/vda1 20G 4.2G 15G 23% /",
        "(2 more filesystems, all below 80%)",
    ]


def test_healthy_memory():
    assert show("memory", *HEALTHY["memory"]) == HEALTHY["memory"][0].output.rstrip("\n")


def test_healthy_processes():
    assert show("processes", *HEALTHY["processes"]).splitlines() == [
        "top - 10:00:01 up  3:12,  1 user,  load average: 0.10, 0.08, 0.05", "PID USER %CPU %MEM COMMAND",
        "900 sara 1.0 2.5 firefox-esr",  # by CPU: 1 % now, although 80 % since it started; top itself is left out
        "700 root 0.0 1.1 Xorg", "1 root 0.0 0.2 systemd",  # by memory
    ]


def test_healthy_network():
    assert show("network", *HEALTHY["network"]).splitlines() == [
        "enp1s0           UP             192.168.1.20/24 fe80::1/64",
        "default via 192.168.1.1 dev enp1s0 proto dhcp metric 100", "search home.example", "nameserver 192.168.1.1",
    ]


# --- A machine with problems ---


def test_system_with_half_installed_packages():
    audit = Ran(1, (
        "The following packages are only half configured, probably due to problems\n"
        "configuring them the first time.  The configuration should be retried using\n"
        "dpkg --configure <package> or the configure menu option in dselect:\n"
        " nginx                small, powerful, scalable web/proxy server\n"
    ))
    lines = show("system", *HEALTHY["system"][:4], audit).splitlines()
    assert lines[-2:] == [
        "The following packages are only half configured, probably due to problems",
        " nginx                small, powerful, scalable web/proxy server",
    ]


def test_system_without_dpkg():
    assert "dpkg" not in show("system", *HEALTHY["system"][:4], Ran(None, "", "not installed"))


def test_system_with_a_command_that_fails():
    lines = show("system", *HEALTHY["system"][:3], Ran(1, "Failed to connect to bus\n"), ok("")).splitlines()
    assert lines[-2:] == ["timedatectl: exit 1", "Failed to connect to bus"]


def test_errors_and_kernel_show_their_lines():
    log = (
        "Dec 17 10:00:01 nginx[812]: [emerg] unexpected \"}\" in /etc/nginx/sites-enabled/app:13\n"
        "Dec 17 10:00:02 app[900]: can't reach kernel: retry\n"
    )
    assert show("errors", ok(log)) == show("kernel", ok(log)) == log.rstrip("\n")


def test_a_flood_of_kernel_errors_cannot_hide_the_others():
    # the journal leaves the kernel out before it takes the newest 500, so 500 disk errors can't fill them all
    command = COLLECTOR_SPECS["errors"].commands[0]
    sources = {word.split("=")[1] for word in command if word.startswith("_TRANSPORT=")}
    assert sources == {"audit", "driver", "syslog", "journal", "stdout"}  # all that systemd documents, but kernel


@pytest.mark.parametrize("name", ["errors", "kernel"])
@pytest.mark.parametrize("output", [
    HINT + "-- No entries --\n", HINT, "No journal files were opened due to insufficient permissions.\n",
])
def test_hidden_messages_never_look_healthy(name, output):
    assert show(name, ok(output)) == HIDDEN
    assert show(name, Ran(1, output)) == HIDDEN


def test_hidden_messages_with_some_visible():
    line = "Dec 17 10:00:01 app[900]: disk quota exceeded"
    assert show("errors", ok(HINT + line + "\n")).splitlines() == [HIDDEN, line]


def test_a_programs_own_error_about_permissions_stays():
    line = "Dec 17 10:00:01 app[900]: open /srv/data: insufficient permissions"
    assert show("errors", ok(line + "\n")) == line
    assert show("errors", ok(HINT + line + "\n")).splitlines() == [HIDDEN, line]
    for own in ("Hint: use --force", "No journal files were opened due to insufficient permissions."):
        line = f"Dec 17 10:00:01 app[900]: {own}"
        assert show("errors", ok(line + "\n")) == line


def test_slow_journal_keeps_what_it_got():
    line = "Dec 17 10:00:01 app[900]: disk quota exceeded"
    ran = Ran(None, line + "\n", "stopped after 10 seconds: the end may be missing")
    assert show("errors", ran).splitlines() == [line, "journalctl: stopped after 10 seconds: the end may be missing"]


def test_crash_looping_service_is_shown():
    row = "app.service loaded activating auto-restart My app"
    assert show("failed_units", ok(row + "\n")) == row
    assert "--state=failed,auto-restart" in COLLECTOR_SPECS["failed_units"].commands[0]  # or systemd leaves it out


def test_failed_units_without_systemd():
    ran = Ran(1, "System has not been booted with systemd as init system (PID 1). Can't operate.\n")
    assert show("failed_units", ran).startswith("systemctl: exit 1\nSystem has not been booted")


def test_full_disk_and_no_inodes_left():
    space, inodes, mounts = (ran.output for ran in HEALTHY["disk"][:3])
    space = space.replace("4.2G   15G  23% /", " 19G  0.2G  99% /").replace("12M  113M  10%", "99M   25M  80%")
    inodes = inodes.replace("60K    1.2M    5%", "1.3M       0  100%")
    text = show("disk", ok(space), ok(inodes), ok(mounts), HEALTHY["disk"][3])
    lines = [" ".join(line.split()) for line in text.splitlines()]
    assert lines == [
        "Filesystem Size Used Avail Use% Mounted on", "/dev/vda1 20G 19G 0.2G 99% /",
        "/dev/vda15 124M 99M 25M 80% /boot/efi", "(1 more filesystem, below 80%)",
        "Filesystem Inodes IUsed IFree IUse% Mounted on", "/dev/vda1 1.3M 1.3M 0 100% /",
    ]


def test_disks_mounted_read_only():
    mounts = (
        "/ /dev/vda1 ext4 ro,relatime\n/data /dev/vdb1 ext4 ro\n/home /dev/vdc1 ext4 rw,errors=remount-ro\n"
        "/snap/core/1 /dev/loop1 squashfs ro,nodev\n/media/cd /dev/sr0 iso9660 ro\n/sys/fs/cgroup tmpfs tmpfs ro\n"
    )
    lines = show("disk", *HEALTHY["disk"][:2], ok(mounts), HEALTHY["disk"][3]).splitlines()
    assert lines[-2:] == ["read-only: / /dev/vda1 ext4", "read-only: /data /dev/vdb1 ext4"]


def test_disk_errors_that_the_mount_options_hide():
    # since Linux 6.12, a disk that ext4 stopped writing to after an error is still listed as `rw`
    counters = ok("/sys/fs/ext4/vda1/errors_count:1\n/sys/fs/ext4/dm-0/errors_count:27\n")
    lines = show("disk", *HEALTHY["disk"][:3], counters).splitlines()
    assert lines[-2:] == ["ext4 errors: vda1 1", "ext4 errors: dm-0 27"]


def test_a_machine_without_ext4_has_no_ext4_errors():
    healthy = show("disk", *HEALTHY["disk"])
    assert show("disk", *HEALTHY["disk"][:3], Ran(2, "")) == healthy


def test_ext4_counters_that_cannot_be_read_are_named():
    for ran, line in (
        (Ran(None, "", "no answer after 10 seconds"), "grep: no answer after 10 seconds"), (Ran(2, "odd\n"), "odd"),
    ):
        assert line in show("disk", *HEALTHY["disk"][:3], ran).splitlines()


def test_images_never_look_like_full_disks():
    # a CD, a snap or another image is always 100% full, and that is no problem
    for command in COLLECTOR_SPECS["disk"].commands[:2]:
        left_out = {kind for option, kind in zip(command, command[1:]) if option == "-x"}
        assert left_out == {"squashfs", "erofs", "iso9660", "udf", "efivarfs"}


def test_disk_with_one_mount_that_cannot_be_read():
    space = Ran(1, "df: /mnt/nas: Stale file handle\n" + HEALTHY["disk"][0].output)
    lines = show("disk", space, *HEALTHY["disk"][1:]).splitlines()
    assert lines[0] == "df: /mnt/nas: Stale file handle"
    assert any(line.startswith("/dev/vda1") for line in lines)


def test_disk_that_does_not_answer():
    ran = Ran(None, "", "no answer after 10 seconds")
    assert show("disk", ran, ran, ran, ran).splitlines() == [
        "df: no answer after 10 seconds", "df: no answer after 10 seconds", "findmnt: no answer after 10 seconds",
        "grep: no answer after 10 seconds",
    ]


def test_runaway_process_that_only_the_second_measurement_shows():
    text = HEALTHY["processes"][0].output.replace(
        "    700 root      20   0  300000  90000  20000 S   0.0   1.1   0:05.00 Xorg",
        "    700 root      20   0  300000  90000  20000 R  99.0   1.1 200:05.00 python3 -m app",
    )
    assert show("processes", ok(text)).splitlines()[2] == "700 root 99.0 1.1 python3 -m app"


def test_processes_are_limited():
    start = HEALTHY["processes"][0].output
    rows = "".join(
        f"{pid:7} user{pid}     20   0  900000 200000  90000 R  {pid}.0   {90 - pid}.0   1:00.00 job{pid}\n"
        for pid in range(10, 40)
    )
    lines = show("processes", ok(start + rows)).splitlines()[2:]
    assert [line.split()[-1] for line in lines] == ["job39", "job38", "job37", "job36", "job10", "job11", "job12"]


def test_network_with_problems():
    links = ok("lo UNKNOWN 127.0.0.1/8 \nenp1s0 DOWN \ndocker0 DOWN 172.17.0.1/16 \nveth1a2b@if9 UP fe80::2/64 \n")
    missing = Ran(1, "cat: /etc/resolv.conf: No such file or directory\n")
    assert show("network", links, ok(""), missing).splitlines() == [
        "enp1s0 DOWN", "(2 virtual interfaces not shown)", "no default route",
        "cat: /etc/resolv.conf: No such file or directory",
    ]


def test_network_with_nothing():
    assert show("network", ok("lo UNKNOWN 127.0.0.1/8 \n"), ok(""), ok("# empty\n")).splitlines() == [
        "no network interface", "no default route", "no DNS server in /etc/resolv.conf",
    ]


def test_odd_output_never_crashes_a_collector():
    rng = random.Random(20261223)
    pieces = [
        "PID", "top - ", "\n", " ", "\t", "%", "99%", "-", "/", "ro", "x", "\\x20", "Hint:", "Filesystem", "kernel: ",
        ",", "@", "\ufffd", "nan", "1e9", "", "-- No entries --",
    ]
    for _ in range(3_000):
        for spec in COLLECTOR_SPECS.values():
            rans = tuple(
                Ran(rng.choice((0, 1)), "".join(rng.choices(pieces, k=rng.randint(0, 25)))) for _ in spec.commands
            )
            text = spec.show(rans)
            assert isinstance(text, str) and text.strip()


@pytest.mark.parametrize("name", COLLECTORS)
def test_missing_programs_are_named(name):
    text = COLLECTOR_SPECS[name].show(tuple(Ran(None, "", "not installed") for _ in COLLECTOR_SPECS[name].commands))
    assert "not installed" in text
