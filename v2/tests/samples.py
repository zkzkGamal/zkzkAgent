"""Made-up command output for the collector tests. No text from a real machine (Phase 3 design §12)."""

from linux_ai.domain.collectors import COLLECTOR_SPECS
from linux_ai.domain.ran import Ran


def ok(text):
    return Ran(0, text)


HEALTHY = {
    "system": (
        ok('PRETTY_NAME="Debian GNU/Linux 13 (trixie)"\nNAME="Debian GNU/Linux"\nVERSION_ID="13"\nID=debian\n'),
        ok("Linux 6.12.48+deb13-amd64\n"),
        ok("up 3 hours, 12 minutes\n"),
        ok("Timezone=Africa/Cairo\nNTPSynchronized=yes\nTimeUSec=Thu 2026-12-17 10:00:00 EET\n"),
        ok(""),
    ),
    "errors": (ok("-- No entries --\n"),),
    "failed_units": (ok(""),),
    "kernel": (ok("-- No entries --\n"),),
    "disk": (
        ok(
            "Filesystem      Size  Used Avail Use% Mounted on\n"
            "tmpfs           794M  1.1M  793M   1% /run\n"
            "/dev/vda1        20G  4.2G   15G  23% /\n"
            "/dev/vda15      124M   12M  113M  10% /boot/efi\n"
        ),
        ok(
            "Filesystem      Inodes  IUsed   IFree IUse% Mounted on\n"
            "tmpfs           1015K    600   1014K    1% /run\n"
            "/dev/vda1       1.3M     60K    1.2M    5% /\n"
            "/dev/vda15           0      0       0     - /boot/efi\n"
        ),
        ok("/ /dev/vda1 ext4 rw,relatime\n/run tmpfs tmpfs rw,nosuid\n/proc proc proc rw\n"),
        Ran(1, ""),  # grep found no error counter above 0
    ),
    "memory": (
        ok(
            "               total        used        free      shared  buff/cache   available\n"
            "Mem:            7941        1200        5100          12        1641        6500\n"
            "Swap:           2047           0        2047\n"
        ),
    ),
    "processes": (
        ok(
            "top - 10:00:00 up  3:12,  1 user,  load average: 0.10, 0.08, 0.05\n"
            "Tasks: 120 total,   1 running, 119 sleeping,   0 stopped,   0 zombie\n\n"
            "    PID USER      PR  NI    VIRT    RES    SHR S  %CPU  %MEM     TIME+ COMMAND\n"
            "    900 sara      20   0  900000 200000  90000 S  80.0   2.5   1:00.00 firefox-esr\n"
            "      1 root      20   0  168000  12000   9000 S   0.0   0.1   0:02.00 systemd\n\n"
            "top - 10:00:01 up  3:12,  1 user,  load average: 0.10, 0.08, 0.05\n"
            "Tasks: 120 total,   1 running, 119 sleeping,   0 stopped,   0 zombie\n\n"
            "    PID USER      PR  NI    VIRT    RES    SHR S  %CPU  %MEM     TIME+ COMMAND\n"
            "   1500 sara      20   0   10000   4000   3000 R   2.0   0.1   0:00.02 top\n"
            "    900 sara      20   0  900000 200000  90000 S   1.0   2.5   1:00.01 firefox-esr\n"
            "      1 root      20   0  168000  12000   9000 S   0.0   0.2   0:02.00 systemd\n"
            "    700 root      20   0  300000  90000  20000 S   0.0   1.1   0:05.00 Xorg\n"
            "    701 root      20   0       0      0      0 I   0.0   0.0   0:00.00 kworker/0:1\n"
        ),
    ),
    "network": (
        ok(
            "lo               UNKNOWN        127.0.0.1/8 ::1/128 \n"
            "enp1s0           UP             192.168.1.20/24 fe80::1/64 \n"
        ),
        ok("default via 192.168.1.1 dev enp1s0 proto dhcp metric 100 \n"),
        ok("# made by NetworkManager\nsearch home.example\nnameserver 192.168.1.1\noptions edns0\n"),
    ),
}


class FakeShell:
    """Answers with HEALTHY, or with what it is given for a collector or a command, and remembers what ran."""

    def __init__(self, commands=None, **collectors):
        self.answers = {}
        for name, rans in {**HEALTHY, **collectors}.items():
            self.answers.update(zip(COLLECTOR_SPECS[name].commands, rans, strict=True))
        self.answers.update(commands or {})
        self.ran = []

    def run(self, argv):
        self.ran.append(argv)
        return self.answers[argv]


HINT = (
    "Hint: You are currently not seeing messages from other users and the system.\n"
    "      Users in groups 'adm', 'systemd-journal' can see all messages.\n"
    "      Pass -q to turn off this notice.\n"
)
