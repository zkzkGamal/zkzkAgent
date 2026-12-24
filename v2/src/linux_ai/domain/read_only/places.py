"""Files that are never read without the user's yes (Phase 3 design §8.3). Pure: works on paths as text."""

from __future__ import annotations

import posixpath
import re
from fnmatch import fnmatchcase

from linux_ai.domain.read_only.options import Refused

# `*` matches inside one folder name; `/**` at the end means that folder and everything below it.
# These count at any depth, so a snapshot, a backup or a mounted disk is as secret as the original.
_SYSTEM_PLACES = (
    # passwords: shadow, gshadow and every copy of them
    "/etc/*shadow*", "/var/backups/*shadow*", "/etc/security/opasswd",
    # private keys
    "/etc/ssh/ssh_host_*_key", "/etc/ssl/private/**", "/etc/letsencrypt/archive/**",
    "/etc/letsencrypt/keys/**", "/etc/letsencrypt/live/*/privkey*.pem", "/etc/wireguard/**",
    "/etc/openvpn/**", "/etc/ipsec.secrets", "/etc/ipsec.d/private/**", "/etc/swanctl/**",
    "/etc/krb5.keytab", "/etc/chrony/chrony.keys", "/var/lib/bluetooth/**",
    # saved Wi-Fi and network passwords
    "/etc/NetworkManager/system-connections/**", "/run/NetworkManager/system-connections/**",
    "/var/lib/NetworkManager/secret_key", "/etc/wpa_supplicant.conf", "/etc/wpa_supplicant/*.conf",
    "/var/lib/iwd/**", "/etc/ppp/*-secrets", "/etc/netplan/**", "/run/netplan/**",
    "/etc/network/interfaces", "/etc/network/interfaces.d/**",
    # logins that programs keep; printers.conf.O is the copy CUPS makes, sasl_passwd.db the one Postfix reads
    "/etc/apt/auth.conf", "/etc/apt/auth.conf.d/**", "/etc/mysql/debian.cnf", "/etc/cups/printers.conf*",
    "/etc/samba/smbpasswd", "/var/lib/samba/private/**", "/etc/rsyncd.secrets",
    "/etc/exim4/passwd.client*", "/etc/postfix/sasl_passwd*", "/etc/msmtprc",
    "/etc/sssd/sssd.conf", "/etc/sssd/conf.d/**", "/etc/nslcd.conf",
    # passwords that systemd gives to services
    "/run/credentials/**", "/etc/credstore/**", "/var/lib/systemd/credential.secret",
    # the environment and memory of running programs, also through their threads
    "/proc/*/environ", "/proc/*/mem", "/proc/*/task/*/environ", "/proc/*/task/*/mem",
    # the memory of programs that crashed
    "/var/lib/systemd/coredump/**", "/var/crash/**",
)
# In any home folder, and `*config` because a flatpak app has its own `config`
_PERSONAL_PLACES = (
    ".ssh/**", ".gnupg/**", ".mozilla/**", ".thunderbird/**", "*config/google-chrome/**", "*config/chromium/**",
    "*config/BraveSoftware/**", "*config/microsoft-edge/**", "snap/chromium/**", ".local/share/keyrings/**",
    ".local/share/kwalletd/**", ".password-store/**", ".aws/**", ".azure/**", "*config/gcloud/**", ".kube/**",
    ".docker/config.json", "*config/gh/hosts.yml", "*config/rclone/**", ".cargo/credentials*",
    ".claude/.credentials.json", "*config/msmtp/config", "*config/remmina/**", ".vnc/passwd",
    "*config/tigervnc/passwd",
)
SECRET_PLACES: tuple[str, ...] = _SYSTEM_PLACES + tuple(
    f"{home}/{place}" for home in ("/root", "/home/*") for place in _PERSONAL_PLACES
)
# File names that are secret in any folder
SECRET_NAMES: tuple[str, ...] = (
    "*.key", "privkey*.pem", "id_rsa*", "id_dsa*", "id_ecdsa*", "id_ed25519*", "*_history", ".netrc",
    ".git-credentials", ".pgpass", ".my.cnf", ".env", ".npmrc", ".pypirc", ".msmtprc", ".smbcredentials", "*.remmina",
    "swapfile", "swap.img",  # the memory of every program
)
# Files in a .ssh folder that hold no secret, and that SSH repairs need
_PUBLIC_IN_SSH = ("config", "known_hosts", "known_hosts.old", "authorized_keys", "authorized_keys2")


def _parts(path: str) -> list[str]:
    return [part for part in posixpath.normpath(path).split("/") if part]


def _normal(path: str) -> str:
    return "/" + "/".join(_parts(path))


def _pattern(place: str) -> str:
    """A place as a regular expression, without the slash at its start."""
    folder = place.removesuffix("/**").lstrip("/")
    return re.escape(folder).replace(r"\*", "[^/]*") + ("(/.*)?" if place.endswith("/**") else "")


# One expression, because a whole folder may have to be looked through
_SECRET = re.compile(rf"/({'|'.join(map(_pattern, _SYSTEM_PLACES + _PERSONAL_PLACES + SECRET_NAMES))})\Z", re.DOTALL)
_FROM_THE_TOP = tuple((_parts(place.removesuffix("/**")), place.endswith("/**")) for place in SECRET_PLACES)


def is_secret(path: str) -> bool:
    """True if `path`, with its links already followed, may hold a password or a private key."""
    parts = _parts(path)
    if not parts or parts[-1].endswith(".pub") or (parts[-2:-1] == [".ssh"] and parts[-1] in _PUBLIC_IN_SSH):
        return False
    return _SECRET.search(_normal(path)) is not None


def holds_secret(folder: str) -> bool:
    """True if `folder` is, contains or is inside a secret place of this system. Only from the text: it can't
    know about copies and SECRET_NAMES, so a folder must be looked through as well."""
    parts = _parts(folder)
    return any(
        all(fnmatchcase(part, wanted) for part, wanted in zip(parts, place)) and (below or len(parts) <= len(place))
        for place, below in _FROM_THE_TOP
    )


# Reading these can hang, or act on the hardware: opening /dev/watchdog can restart the machine,
# and some PCI cards stop working when their registers are read.
_DEVICE = re.compile(
    r"/(dev(/(?!null\Z).*)?|proc/(kcore|kmsg|bus/pci(/.*)?)|sys/kernel/(debug|tracing)(/.*)?"
    r"|sys/devices/(.*/)?(config|rom|vpd|resource[0-9]\w*))\Z",
    re.DOTALL,
)
# Through a running program: its open files, where reading can take data away from it, and its folders,
# where a name may lead to another file for the command than for our check
_THROUGH_A_PROGRAM = re.compile(r"/proc/[^/]+/(task/[^/]+/)?(cwd|root|fd|map_files)(/.*)?\Z", re.DOTALL)


def is_device(path: str) -> bool:
    return _DEVICE.match(_normal(path)) is not None


def goes_through_a_program(path: str) -> bool:
    return _THROUGH_A_PROGRAM.match(_normal(path)) is not None


def holds_device(folder: str) -> bool:
    parts = _parts(folder)
    return parts in ([], ["proc"], ["proc", "bus"]) or parts[:1] == ["dev"] or (
        parts[:1] == ["sys"] and parts[:2] != ["sys", "fs"]
    )


def full_path(word: str) -> None:
    if word.startswith("~") or any(c in word for c in "*?["):
        raise Refused(f"Write the full path instead of {word!r}: ~ and wildcards are not expanded.")
