"""Files that are never read without the user's yes (Phase 3 design §8.3). Pure: works on paths as text."""

from __future__ import annotations

import posixpath
from fnmatch import fnmatchcase

from linux_ai.domain.read_only.options import Refused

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


def is_device(path: str) -> bool:
    """Reading these can hang, or act on the hardware: opening /dev/watchdog can restart the machine."""
    parts = _parts(path)
    return (parts[:1] == ["dev"] and parts != ["dev", "null"]) or parts in (["proc", "kcore"], ["proc", "kmsg"])


def holds_device(folder: str) -> bool:
    parts = _parts(folder)
    return parts in ([], ["proc"]) or parts[:1] == ["dev"]


def full_path(word: str) -> None:
    if word.startswith("~") or any(c in word for c in "*?["):
        raise Refused(f"Write the full path instead of {word!r}: ~ and wildcards are not expanded.")
