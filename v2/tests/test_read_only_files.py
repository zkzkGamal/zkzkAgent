"""v2's read-only rules: the option reader and the file programs (Phase 3 design §8.1-8.3)."""

import pytest

from fake_paths import NO_LINKS, FakePaths
from linux_ai.domain.read_only import (
    SECRET_PLACES,
    V2_POLICY,
    Options,
    Refused,
    holds_secret,
    is_secret,
    read_options,
)
from zkzk_shared.domain.command_policy import Tier

PASS = [
    "cat /etc/fstab",
    "head -n 20 /var/log/syslog",
    "tail -n 50 /var/log/nginx/error.log",
    "ls -la /srv/photos",
    "stat -c %U /srv/app",
    "find /var/log -name '*.gz' -size +10M",
    "find /var/log -mtime -7 -type f",
    "du -xh --max-depth=1 /var",
    "grep -rn server_name /etc/nginx",
    "namei -l /srv/a/b",
    "lsattr /etc/resolv.conf",
    "readlink -f /etc/resolv.conf",
    "wc -l /etc/passwd",
    "file /usr/bin/ls",
    "cmp /etc/a.conf /etc/a.conf.bak",
    "diff -u /etc/a.conf /etc/a.conf.bak",
    "getfacl /srv",
    "realpath /etc/x",
    "stat /etc/shadow",  # names, owners and permissions of secret places may be shown
    "ls -la /home/sara/.ssh",
]

REFUSED = [
    "tail -f /var/log/syslog",
    "tail --follow /var/log/syslog",
    "file -C",
    "file -m magic /bin/ls",
    "find / -delete",
    "find . -fprint out",
    "grep -f /tmp/patterns /etc/fstab",
    "ls --colo=never /",
    "namei --nosymlinks /srv/a",  # in Debian 13's manual, but the program doesn't know it; -n works
    "du --files0-from=list",
    "wc --files0-from=list",
    "cat -- /etc/fstab",
    "cat ~/.bashrc",
    "cat /var/log/*.log",
    "cat /etc/shadow",
    "head /home/sara/.ssh/id_ed25519",
    "cat /etc/NetworkManager/system-connections/home.nmconnection",
    "cat /proc/1/environ",
    "cat /dev/watchdog",
    "head -c 100 /dev/sda",
    "cat /proc/kcore",
    "grep -r root /etc",
    "grep -r x /home",
    "diff -r /etc /mnt/backup/etc",
    "diff /etc /mnt/backup/etc",  # two folders: diff reads every file in them, even without -r
    "diff -r /srv/a /srv/b",  # follows links inside the folders, which nobody checked
    "grep -R x /srv/app",  # the same; -r doesn't follow them
    "grep -r x",  # no folder: searches the one it runs in, which is /
    "grep -e x /etc/shadow",
    "find . -name -perm -delete",  # -perm is the name here, so -delete is an action
]


@pytest.mark.parametrize("command", PASS)
def test_file_commands_pass(command):
    verdict = V2_POLICY.classify(command, NO_LINKS)
    assert (verdict.tier, verdict.reason) == (Tier.READ_ONLY, f"{command.split()[0]} is on the read-only list.")
    assert verdict.argv == tuple(w.strip("'") for w in command.split())  # exactly as typed


@pytest.mark.parametrize("command", REFUSED)
def test_file_commands_refused(command):
    verdict = V2_POLICY.classify(command, NO_LINKS)
    assert (verdict.tier, verdict.argv) == (Tier.DANGEROUS, None)
    assert verdict.reason.strip()


SECRET_EXAMPLES = [
    "/etc/shadow", "/etc/gshadow-", "/var/backups/shadow.bak", "/etc/security/opasswd",
    "/etc/ssh/ssh_host_ed25519_key", "/etc/ssl/private/ssl-cert-snakeoil.key",
    "/etc/letsencrypt/live/site.org/privkey.pem", "/etc/letsencrypt/archive/site.org/privkey1.pem",
    "/etc/wireguard/wg0.conf", "/home/sara/.ssh/id_ed25519", "/root/.ssh/id_rsa",
    "/home/sara/.gnupg/private-keys-v1.d/a.key",
    "/etc/NetworkManager/system-connections/home.nmconnection", "/etc/wpa_supplicant/wpa_supplicant.conf",
    "/var/lib/iwd/home.psk", "/home/sara/.mozilla/firefox/a.default/logins.json",
    "/home/sara/.config/google-chrome/Default/Login Data", "/home/sara/.local/share/keyrings/login.keyring",
    "/home/sara/.aws/credentials", "/home/sara/.netrc", "/root/.bash_history", "/srv/app/.env",
    "/etc/nginx/ssl/site.key", "/proc/1/environ", "/proc/self/mem",
    "/etc/shadow.bak", "/proc/1/task/1/environ", "/proc/1/task/1/mem",  # a copy; the same data through a thread
]
PUBLIC_PARTNERS = [
    "/etc/passwd", "/etc/group", "/etc/ssh/ssh_host_ed25519_key.pub", "/etc/ssh/sshd_config",
    "/etc/ssl/certs/ssl-cert-snakeoil.pem", "/etc/letsencrypt/live/site.org/fullchain.pem",
    "/home/sara/.ssh/id_ed25519.pub", "/home/sara/.ssh/config", "/home/sara/.ssh/known_hosts",
    "/home/sara/.ssh/authorized_keys", "/home/sara/.bashrc", "/etc/nginx/sites-enabled/app", "/proc/1/status",
]


@pytest.mark.parametrize("path", SECRET_EXAMPLES)
def test_secret_examples(path):
    assert is_secret(path)


@pytest.mark.parametrize("path", PUBLIC_PARTNERS)
def test_public_partners(path):
    assert not is_secret(path)


@pytest.mark.parametrize("place", SECRET_PLACES)
def test_every_secret_place_line(place):
    # one made-up path per line of the list, so no line is dead
    assert is_secret(place.replace("/**", "/sub/file").replace("*", "x"))


def test_folders_that_hold_secrets():
    for folder in ("/", "/etc", "/home", "/home/sara", "/root", "/home/sara/.ssh", "/etc/ssl/private", "/proc"):
        assert holds_secret(folder), folder
    for folder in ("/etc/nginx", "/var/log", "/srv/app", "/home/sara/scripts"):
        assert not holds_secret(folder), folder


@pytest.mark.parametrize("detour", ["/proc/self/root/etc/shadow", "/etc/../etc/shadow", "//etc//shadow", "/tmp/link"])
def test_detours_to_secrets(detour):
    paths = FakePaths(links={detour: "/etc/shadow"})  # what the real disk's realpath gives
    assert V2_POLICY.classify(f"cat {detour}", paths).tier is Tier.DANGEROUS


def test_reading_options():
    letters = Options(short="tulnp")
    assert read_options(("-tulnp",), letters) == (tuple((f"-{c}", None) for c in "tulnp"), ())
    lines = Options(short_valued="n", long_valued=frozenset({"--lines"}), negative=frozenset({"-n"}))
    assert read_options(("-n20", "f"), lines) == read_options(("-n", "20", "f"), lines) == ((("-n", "20"),), ("f",))
    assert read_options(("--lines=20",), lines) == read_options(("--lines", "20"), lines) == ((("--lines", "20"),), ())
    assert read_options(("-n", "-5"), lines) == ((("-n", "-5"),), ())  # a negative number where allowed
    for words in (("--lines", "-5"), ("--line=5",), ("-x",), ("--",), ("-n",)):
        with pytest.raises(Refused):
            read_options(words, lines)
    optional = Options(long_optional=frozenset({"--classify"}))
    assert read_options(("--classify", "/etc"), optional) == ((("--classify", None),), ("/etc",))  # never the next word
