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
    "tail -50 /var/log/nginx/error.log",  # the old short way to write -n 50
    "head -20 /etc/fstab",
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
    "ls -l /proc/123/fd",
    "cat /proc/123/status",
    "cat /sys/class/net/eth0/carrier",
    "grep -rs [1-9] /sys/fs/ext4 --include=errors_count",
]

REFUSED = [
    "tail -f /var/log/syslog",
    "tail --follow /var/log/syslog",
    "tail -50f /var/log/syslog", "tail -50 -f /var/log/syslog", "tail -50 /etc/shadow", "cat -50 /etc/fstab",
    "tail /etc/fstab -50",  # only in front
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
    # through /proc, a name can mean another folder for us than for the command
    "cat /proc/self/cwd/etc/shadow", "cat /proc/thread-self/cwd/etc/hostname", "cat proc/self/cwd/x",
    "cat /proc/1/root/etc/hostname", "cat /tmp/../proc/1/task/1/cwd/x", "grep -r x /proc/self/cwd/srv",
    # reading these takes data away from a running program, or acts on the hardware
    "cat /proc/123/fd/3", "cat /proc/123/task/123/fd/3", "cat /proc/123/map_files/1-2", "cat /proc/bus/pci/00/00.0",
    "cat /sys/kernel/debug/x", "cat /sys/kernel/tracing/trace_pipe", "lsattr /proc/123/fd/3",
    "cat /sys/devices/pci0000:00/0000:00:1f.0/config", "cat /sys/devices/pci0000:00/0000:00:1f.0/resource0",
    "grep -r x /sys", "grep -r x /sys/devices", "grep -r x /sys/class/net",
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
    # copies of a whole system: snapshots, backups and mounted disks
    "/timeshift/snapshots/2026-12-17_10-00-01/localhost/etc/shadow", "/.snapshots/1/snapshot/etc/shadow",
    "/mnt/etc/shadow", "/mnt/home/sara/.ssh/id_ed25519", "/media/sara/backup/root/.gnupg/a", "/srv/git/.ssh/id_rsa",
    # Wi-Fi passwords
    "/run/NetworkManager/system-connections/home.nmconnection", "/etc/netplan/50-cloud-init.yaml",
    "/etc/network/interfaces", "/etc/network/interfaces.d/wlan0",
    # browsers and mail, also as snap and flatpak
    "/home/sara/snap/firefox/common/.mozilla/firefox/a.default/logins.json", "/home/sara/.thunderbird/a/logins.json",
    "/home/sara/snap/chromium/common/chromium/Default/Cookies",
    "/home/sara/.var/app/org.mozilla.firefox/.mozilla/firefox/a/key4.db",
    "/home/sara/.var/app/com.google.Chrome/config/google-chrome/Default/Cookies",
    "/home/sara/.local/share/kwalletd/kdewallet.kwl",
    # the memory of programs, written to the disk
    "/swapfile", "/swap.img", "/swap/swapfile", "/var/lib/systemd/coredump/core.app.1000.zst",
    "/var/crash/_usr_bin_app.1000.crash",
    # passwords given to services, and private keys in any folder
    "/run/credentials/app.service/token", "/etc/credstore/token", "/srv/id_ed25519", "/srv/id_rsa.bak",
    "/srv/privkey.pem", "/etc/nginx/privkey1.pem",
    # keys of paired Bluetooth devices, and logins that MariaDB, printers and OpenVPN keep on the disk
    "/var/lib/bluetooth/00:11:22:33:44:55/AA:BB:CC:DD:EE:FF/info", "/etc/mysql/debian.cnf",
    "/etc/cups/printers.conf", "/etc/cups/printers.conf.O", "/etc/openvpn/client.conf",
    "/etc/openvpn/client/login.txt", "/mnt/etc/mysql/debian.cnf",
    # logins of apt, VPNs, file sharing, mail, directories and clocks
    "/etc/apt/auth.conf", "/etc/apt/auth.conf.d/private.conf", "/etc/ipsec.secrets", "/etc/ipsec.d/private/a.pem",
    "/etc/swanctl/private/a.pem", "/etc/swanctl/swanctl.conf", "/etc/samba/smbpasswd",
    "/var/lib/samba/private/secrets.tdb", "/etc/rsyncd.secrets", "/etc/exim4/passwd.client",
    "/etc/postfix/sasl_passwd", "/etc/postfix/sasl_passwd.db", "/etc/msmtprc", "/etc/sssd/sssd.conf",
    "/etc/sssd/conf.d/home.conf", "/etc/nslcd.conf", "/etc/chrony/chrony.keys",
    "/var/lib/systemd/credential.secret",
    # logins of programs in a home folder; .npmrc can be in any project
    "/home/sara/.msmtprc", "/home/sara/.config/msmtp/config", "/home/sara/.npmrc", "/srv/shop/.npmrc",
    "/home/sara/.pypirc", "/home/sara/.cargo/credentials.toml", "/home/sara/.config/gh/hosts.yml",
    "/home/sara/.config/rclone/rclone.conf", "/home/sara/.config/gcloud/credentials.db",
    "/home/sara/.azure/msal_token_cache.json", "/home/sara/.vnc/passwd", "/home/sara/.config/tigervnc/passwd",
    "/home/sara/.claude/.credentials.json", "/home/sara/.config/remmina/remmina.pref",
    "/home/sara/.local/share/remmina/office.remmina", "/home/sara/.smbcredentials",
]
PUBLIC_PARTNERS = [
    "/etc/passwd", "/etc/group", "/etc/ssh/ssh_host_ed25519_key.pub", "/etc/ssh/sshd_config",
    "/etc/ssl/certs/ssl-cert-snakeoil.pem", "/etc/letsencrypt/live/site.org/fullchain.pem",
    "/home/sara/.ssh/id_ed25519.pub", "/home/sara/.ssh/config", "/home/sara/.ssh/known_hosts",
    "/home/sara/.ssh/authorized_keys", "/home/sara/.bashrc", "/etc/nginx/sites-enabled/app", "/proc/1/status",
    "/srv/id_ed25519.pub", "/mnt/etc/passwd", "/etc/network/if-up.d/x", "/etc/NetworkManager/NetworkManager.conf",
    "/mnt/home/sara/.ssh/config", "/home/sara/.config/app/settings.ini", "/srv/fullchain.pem",
    "/etc/mysql/mariadb.conf.d/50-server.cnf", "/etc/cups/cupsd.conf", "/etc/bluetooth/main.conf",
    "/etc/apt/sources.list", "/etc/apt/sources.list.d/debian.sources", "/etc/apt/apt.conf.d/50unattended-upgrades",
    "/etc/samba/smb.conf", "/etc/postfix/main.cf", "/etc/chrony/chrony.conf", "/etc/ipsec.conf",
    "/home/sara/.config/gh/config.yml", "/home/sara/.cargo/config.toml", "/home/sara/.claude/settings.json",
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


def test_detours_on_the_real_disk(tmp_path, monkeypatch):
    # the checker's own folder must not matter: the command runs in /
    from zkzk_shared.infrastructure.command_gate import LocalPaths

    (tmp_path / "etc").mkdir()
    (tmp_path / "etc" / "passwd").write_text("made up")
    (tmp_path / "link").symlink_to("/proc/self/cwd/etc/shadow")
    monkeypatch.chdir(tmp_path)
    for path in ("/proc/self/cwd/etc/shadow", "/proc/self/root/etc/shadow", f"{tmp_path}/link"):
        assert V2_POLICY.classify(f"cat {path}", LocalPaths(cwd="/")).tier is Tier.DANGEROUS, path


class SilentFolder(FakePaths):
    """The folder itself is found, but looking through it never ends (a network disk that is gone)."""

    def below(self, folder, most):
        raise TimeoutError("no answer after 10 seconds")


def test_a_folder_that_does_not_answer_is_refused_with_the_reason():
    verdict = V2_POLICY.classify("grep -r x /mnt/nas", SilentFolder())
    assert verdict.tier is Tier.DANGEROUS
    assert "/mnt/nas did not answer" in verdict.reason


FOLDER_READS = ["grep -r BEGIN /srv/app", "diff /srv/empty /srv/app", "diff -N /srv/empty /srv/app"]


@pytest.mark.parametrize("command", FOLDER_READS)
def test_folders_are_looked_through_first(command):
    def tier(*below):
        return V2_POLICY.classify(command, FakePaths(folders={"/srv/app": below})).tier

    assert tier("/srv/app/settings", "/srv/app/sub/notes") is Tier.READ_ONLY
    assert tier("/srv/app/settings", "/srv/app/sub/site.key") is Tier.DANGEROUS
    assert tier("/srv/app/.ssh", "/srv/app/.ssh/id_rsa") is Tier.DANGEROUS
    assert tier("/srv/app/link", "/etc/shadow") is Tier.DANGEROUS  # where a link in it leads
    assert tier("/srv/app/link", "/dev/watchdog") is Tier.DANGEROUS
    assert tier(*(f"/srv/app/{n}" for n in range(10_001))) is Tier.DANGEROUS  # too many to look through


def test_the_secret_file_in_a_folder_is_named():
    paths = FakePaths(folders={"/srv/app": ["/srv/app/a\x1b[2J.key"]})
    reason = V2_POLICY.classify("grep -r x /srv/app", paths).reason
    assert "a\\x1b[2J.key" in reason  # named, but a name can't repaint the terminal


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
    joined = Options(short="u", short_optional="I", short_valued="d")
    assert read_options(("-uId", "1"), joined) == ((("-u", None), ("-I", "d")), ("1",))  # as GNU date reads it
    assert read_options(("-I", "x"), joined) == ((("-I", None),), ("x",))
    optional = Options(long_optional=frozenset({"--classify"}))
    assert read_options(("--classify", "/etc"), optional) == ((("--classify", None),), ("/etc",))  # never the next word
