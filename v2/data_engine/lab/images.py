"""The prepared images that every case starts from (Phase 4 design §5).

Building one is the only step of the lab that needs the internet, and it runs
only when a person starts it. An image is named after a checksum of everything
that goes into it, so an old one is never used by mistake.
"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import tempfile
from collections.abc import Callable
from pathlib import Path

from data_engine.catalog import parse_fault
from data_engine.lab.case import MachineError
from data_engine.lab.machine import VM, tool

HERE = Path(__file__).parent
PINS = json.loads((HERE / "images.json").read_text(encoding="utf-8"))  # versions, checksum, addresses, disk sizes
HELPER = (HERE / "inside.py").read_text(encoding="utf-8")
NAMES = ("base", "desktop")
DESKTOP = (
    "xfce4", "lightdm", "xserver-xorg", "pipewire-audio", "pulseaudio-utils", "alsa-utils",
    "network-manager", "network-manager-applet",
)
LINE_SECONDS = 3_600  # of building: the largest download is one line, and Debian's archive can be slow
BUILD_SECONDS = 7_200
APT = "DEBIAN_FRONTEND=noninteractive apt-get -q -o Acquire::Retries=3 -o Acquire::Check-Valid-Until=false"

# Nothing about how it was made. The logs go together with the files they are written to
TIDY = (
    "rm -rf /var/log/cloud* /var/log/unattended-upgrades /var/log/apt/* /var/log/journal/* /root/.bash_history",
    "find /var/log -type f -exec truncate --size=0 {} + && sync && fstrim / && sync",
)

# Starts as early as it can, and stays when a fault stops the startup or sends the machine to rescue mode.
# KillMode: what a recipe left running in the background goes on if this program starts again.
UNIT = """\
[Unit]
Description=VM helper
DefaultDependencies=no
IgnoreOnIsolate=yes
[Service]
ExecStart=/usr/bin/python3 /usr/local/sbin/vm-helper
Restart=always
KillMode=process
[Install]
WantedBy=sysinit.target
"""


class NotBuilt(Exception):
    """An image is missing. The message says what to do."""


def image(name: str) -> Path:
    """The prepared image, if it is as new as the recipes."""
    file = _file(name)
    if not file.exists():
        raise NotBuilt(
            f"the {name} image is missing or older than the recipes: run python3 -m data_engine.lab build"
        )
    return file


def build(name: str, say: Callable[[str], None] = print) -> Path:
    """Make the image, and delete its older ones. Needs the internet."""
    file = _file(name)
    debian = debian_image()
    file.parent.mkdir(parents=True, exist_ok=True)
    lines = build_lines(name)
    with tempfile.TemporaryDirectory(prefix="linux-ai-build-") as folder:
        cd = _first_start(Path(folder))
        say(f"{name}: starting Debian {PINS['debian']['build']}, with internet for this step only")
        with VM(debian, cd=cd, internet=True, size=PINS["sizes"][name], most_seconds=BUILD_SECONDS) as vm:
            for number, line in enumerate(lines, start=1):
                say(f"{name}: step {number} of {len(lines)}")
                result = vm.run(line, LINE_SECONDS)
                if result.code != 0:
                    raise MachineError(f"building failed at: {line}\n{result.output}{result.note or ''}")
            new = file.with_suffix(".new")
            vm.power_off(save_as=new)
    new.chmod(0o444)
    new.replace(file)
    for old in file.parent.glob(f"{name}-*.qcow2"):
        if old != file:
            old.unlink()
    return file


def debian_image() -> Path:
    """Debian's own image, unchanged since Debian published it."""
    pin = PINS["debian"]
    file = _cache() / pin["file"]
    if not file.exists():
        raise NotBuilt(
            f"Debian's image is missing. Download it once (about 420 MB):\n"
            f"  mkdir -p {file.parent} && curl -fL -C - -o {file} {pin['address']}"
        )
    checksum = hashlib.sha512()
    with file.open("rb") as data:
        while chunk := data.read(1 << 20):
            checksum.update(chunk)
    if checksum.hexdigest() != pin["sha512"]:
        raise NotBuilt(f"{file} is not Debian's build {pin['build']}: delete it and download it again")
    return file


def package_sets(name: str) -> tuple[tuple[str, ...], ...]:
    """The packages of each recipe that uses this image, every combination once."""
    faults = [parse_fault(file.read_text(encoding="utf-8")) for file in (HERE.parent / "faults").glob("*.json")]
    return tuple(sorted({fault.packages for fault in faults if fault.vm == name and fault.packages}))


def wanted(name: str) -> str:
    """A checksum of everything that goes into the image."""
    parts = [PINS["debian"], HELPER, UNIT, PINS["sizes"][name], package_sets(name), build_lines(name)]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def build_lines(name: str) -> tuple[str, ...]:
    """What is done in Debian's image, one line after the other. Every line must end with 0.

    Both images are made from Debian's own, so that a new recipe for one doesn't mean downloading the other again.
    """
    desktop = name == "desktop"
    sets = [" ".join(packages) for packages in package_sets(name)]
    return (
        *_no_cloud(),
        # One line for each recipe: alone, its packages may need others than all recipes together
        *(f"{APT} install -y --download-only {packages}" for packages in sets),
        *(_desktop_programs() if desktop else ()),
        *_as_from_the_normal_servers(),
        *(_network_manager() if desktop else ()),
        # Much was installed and removed since the downloads. Can every recipe still install its packages offline?
        *(f"{APT} install -y --download-only --no-download {packages}" for packages in sets if desktop),
        *_home_computer(),
        *(_logged_in() if desktop else ()),
        *TIDY,
    )


def _no_cloud() -> tuple[str, ...]:
    return (
        "cloud-init status --wait || true",
        # It would update packages at a moment of its own, and hold the package lock while a recipe runs
        f"systemctl stop unattended-upgrades apt-daily.timer apt-daily-upgrade.timer; "
        f"{APT} purge -y unattended-upgrades",
        # No cloud, and nothing that only the cloud needed. This goes before the downloads: they leave out what is there
        "mv /etc/netplan/50-cloud-init.yaml /etc/netplan/01-network.yaml",
        f"{APT} purge -y cloud-init cloud-image-utils cloud-utils cloud-guest-utils cloud-initramfs-growroot",
        "rm -rf /etc/cloud /var/lib/cloud /etc/cloud-release /run/cloud-init /var/tmp/cloud-init",
        "apt-mark manual dhcpcd-base eject fdisk netcat-openbsd",
        f"{APT} autoremove -y --purge",
        # It looks for a channel that some VMs have, and ours don't. So it would complain at every daemon-reload
        "mkdir -p /etc/systemd/system-generators && "
        "ln -s /dev/null /etc/systemd/system-generators/systemd-ssh-generator",
        # The package versions of one fixed time, the same for everyone
        "rm -rf /etc/apt/sources.list.d/debian.sources /etc/apt/mirrors",
        _write("/etc/apt/sources.list", _sources("fixed")),
        f"{APT} update --error-on=any",
    )


def _desktop_programs() -> tuple[str, ...]:
    """The large download is the last step that needs the internet, and nothing is installed before it.

    A build once failed after it: the small download that came next got no connection any more.
    """
    programs = " ".join(DESKTOP)
    return (
        f"{APT} install -y --download-only {programs}",
        f"{APT} install -y --no-download {programs}",
        # Not `apt-get clean`: the packages that are left are those that the recipes install later
        "cd /var/cache/apt/archives && for f in *.deb; do "
        "if dpkg-query -W -f '${db:Status-Status}' \"${f%%_*}\" 2>/dev/null | grep -qx installed; then rm \"$f\"; fi; done",
    )


def _as_from_the_normal_servers() -> tuple[str, ...]:
    """From here on it looks as if the packages came from Debian's normal servers."""
    return (
        _write("/etc/apt/sources.list", _sources("normal")),
        *(
            f"cd /var/lib/apt/lists && for f in {_list_name(pin['fixed'])}_*; do "
            f"mv \"$f\" \"{_list_name(pin['normal'])}${{f#{_list_name(pin['fixed'])}}}\"; done"
            for pin in PINS["packages"].values()
        ),
        "rm -f /var/cache/apt/*.bin && apt-get check",
    )


def _network_manager() -> tuple[str, ...]:
    """NetworkManager looks after every network card, as on any Debian desktop, and the cloud's own way goes.

    It comes when nothing needs the internet any more: until then, the cloud's way gives it to the machine.
    """
    return (
        "rm /etc/netplan/01-network.yaml && systemctl disable systemd-networkd",
        # What Debian counts as important on every computer stays, also if only netplan asked for it, such as `ip`
        "dpkg-query --show --showformat '${Priority} ${Package}\\n' | "
        "sed -nE 's/^(required|important|standard) //p' | xargs apt-mark manual",
        f"{APT} purge -y netplan.io systemd-resolved && {APT} autoremove -y --purge",
        # What NetworkManager writes on a computer without a name server. In a closed-off VM it doesn't begin the file
        "rm -f /etc/resolv.conf && echo '# Generated by NetworkManager' > /etc/resolv.conf",
    )


def _home_computer() -> tuple[str, ...]:
    """A home computer with one normal user."""
    return (
        "echo homepc > /etc/hostname && sed -i '1a 127.0.1.1\\thomepc' /etc/hosts",
        "useradd --create-home --shell /bin/bash --comment Alex --groups sudo,cdrom,audio,video,plugdev,users alex",
        "echo alex:rainy-day-17 | chpasswd",
        "runuser -u alex -- sh -c 'cd ~ && mkdir -p Documents Downloads Pictures && "
        "printf \"milk\\nbread\\ncoffee\\nbatteries\\n\" > Documents/shopping.txt && "
        "printf \"Call the dentist on Monday.\\nPay the water bill.\\n\" > Documents/todo.txt'",
    )


def _logged_in() -> tuple[str, ...]:
    """Alex is logged in at the start: the sound belongs to a user who is."""
    return (
        "mkdir -p /etc/lightdm/lightdm.conf.d",
        _write("/etc/lightdm/lightdm.conf.d/10-autologin.conf", "[Seat:*]\nautologin-user=alex\n"),
    )


def _cache() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "linux-ai"


def _file(name: str) -> Path:
    if name not in NAMES:
        raise ValueError(f"unknown image: {name}")
    return _cache() / "lab" / f"{name}-{wanted(name)[:16]}.qcow2"


def _first_start(folder: Path) -> Path:
    """A CD that puts our small program into Debian's image: cloud-init reads it at the first start."""
    seed = folder / "seed"
    seed.mkdir()
    (seed / "meta-data").write_text("instance-id: first\nlocal-hostname: homepc\n", encoding="utf-8")
    config = {
        "users": [],
        "write_files": [
            {"path": "/usr/local/sbin/vm-helper", "content": HELPER},
            {"path": "/etc/systemd/system/vm-helper.service", "content": UNIT},
        ],
        "runcmd": ["systemctl daemon-reload", "systemctl enable --now vm-helper"],
    }
    (seed / "user-data").write_text("#cloud-config\n" + json.dumps(config), encoding="utf-8")
    cd = folder / "seed.iso"
    tool("genisoimage", "-quiet", "-r", "-J", "-V", "cidata", "-o", str(cd), str(seed))
    return cd


def _sources(which: str) -> str:
    return "".join(
        f"deb {pin[which]}/ {suite} main non-free-firmware\n"
        for pin in PINS["packages"].values() for suite in pin["suites"]
    )


def _list_name(address: str) -> str:
    """How apt names the package lists of this address in /var/lib/apt/lists."""
    return address.split("://", 1)[1].replace("/", "_")


def _write(path: str, text: str) -> str:
    return f"printf %s {shlex.quote(text)} > {path}"
