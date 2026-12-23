"""v2's read-only rules: system, service, user, package, hardware and web programs (Phase 3 design §8.2)."""

import shlex

import pytest

from fake_paths import NO_LINKS, FakePaths
from linux_ai.domain.read_only import classify
from zkzk_shared.domain.command_policy import Tier

PASS = [
    # disks
    "df -h", "df -hl -x squashfs -x efivarfs", "df /srv", "lsblk -f", "lsblk -o NAME,SIZE,FSTYPE", "findmnt /data",
    "findmnt -rn -o TARGET,SOURCE,FSTYPE,OPTIONS", "findmnt --verify", "swapon --show", "lsof +L1", "lsof -i :80",
    "lsof -nP -iTCP -sTCP:LISTEN", "lsof -p 1200", "lvs", "vgs -o +vg_free", "pvs",
    # processes and memory
    "ps aux", "ps -aux", "ps -ef", "ps ax -o pid,args", "ps -eo pid,user,pcpu,comm --sort=-pcpu", "ps -p 1 -o args",
    "pgrep -a nginx", "free -m", "uptime", "uptime -p", "top -bn1", "top -b -n 2 -d 1 -w 200",
    # services, logs and startup
    "systemctl", "systemctl status nginx --no-pager", "systemctl cat nginx", "systemctl is-enabled nginx",
    "systemctl list-timers --all", "systemctl --failed", "systemctl show -p MainPID --value nginx.service",
    "systemctl --user status pipewire", "systemctl status 'nginx*'",
    "systemctl list-units --state=failed,auto-restart --plain --no-legend --no-pager",
    "journalctl -u nginx -n 30 --no-pager", "journalctl -xeu nginx", "journalctl -b", "journalctl -b -1 -p err",
    "journalctl -b-1", "journalctl --boot=-1", 'journalctl --since "1 hour ago"', "journalctl --since -10m",
    "journalctl -u ssh -S '-1h 30min' -U -5m", "journalctl _PID=1",
    "journalctl /usr/sbin/nginx", "journalctl -k -b -p warning -n 500 -o short --no-hostname --no-pager",
    "systemd-analyze", "systemd-analyze blame", "systemd-analyze critical-chain nginx.service",
    "loginctl list-sessions",
    # this system
    "uname -a", "hostname", "hostname -I", "date", "date +%s", "date -u '+%F %T'", "date -I",
    "date -Iseconds", "timedatectl", "timedatectl status",
    "timedatectl show -p Timezone -p NTPSynchronized -p TimeUSec", "id sara", "groups sara", "whoami",
    "sysctl vm.swappiness", "sysctl net/ipv4/ip_forward", "sysctl -a", "lsmod", "modinfo iwlwifi",
    "lspci -k", "lspci -nnk", "lsusb",
    # users and login
    "getent passwd sara", "getent group", "chage -l sara", "passwd -S sara", "visudo -c",
    "visudo -cf /etc/sudoers.d/backup", "crontab -l", "crontab -l -u sara", "sshd -t", "sshd -T",
    "ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub", "ssh-keygen -l -E md5 -f /home/sara/.ssh/known_hosts",
    "which nginx", "which -a python3",
    # packages
    "dpkg -l nginx", "dpkg -l 'nginx*'", "dpkg --audit", "dpkg -S /usr/sbin/nginx", "dpkg -V nginx",
    "dpkg-query -L nginx",
    "apt-cache policy nginx", "apt-mark showhold", "apt-get -s install nginx", "apt-get -s -f install",
    "apt-get --simulate dist-upgrade", "apt-get -s install 0ad 3270-common 7zip nginx=1.26.3-3+deb13u1",
    # desktop hardware
    "rfkill", "rfkill list", "rfkill list wifi", "wpctl status", "wpctl get-volume @DEFAULT_AUDIO_SINK@",
    "pactl info", "pactl list short sinks", "aplay -l",
    # web servers
    "nginx -t", "nginx -T", "apache2ctl configtest", "apache2ctl -S",
    "openssl x509 -in /etc/ssl/certs/site.pem -noout -dates",
    "openssl x509 -noout -checkend 0 -in /etc/ssl/certs/site.pem",
]

REFUSED = [
    # logs: deleting, rotating, writing a file, waiting for ever
    "journalctl --vacuum-size=1M", "journalctl --vacuum-si=1M", "journalctl --rotate", "journalctl --flush",
    "journalctl --since --rotate", "journalctl --since -f", "journalctl -n -10m",
    "journalctl --cursor-file=/tmp/c", "journalctl -f", "journalctl -fu nginx", "journalctl -D /tmp",
    # services
    "systemctl restart nginx", "systemctl start nginx", "systemctl edit nginx", "systemctl show-environment",
    "systemctl show", "systemctl --user show -p Environment", "systemctl show --all",  # without a unit: the same
    "systemctl -H host status", "systemctl --root=/mnt status", "systemctl --failed restart nginx",
    "systemctl help nginx", "systemctl set-default multi-user.target", "loginctl terminate-user sara",
    "systemd-analyze log-level debug", "systemd-analyze cat-config /etc/shadow",
    # this system
    "date -Id 010100002030", "date -uIns 010100002030",  # -I takes the rest of its word, so the next one sets the clock
    "timedatectl timesync-status", "timedatectl show-timesync",  # both start a stopped systemd-timesyncd
    "date -s 2020-01-01", "date --set=2020-01-01", "date -f dates.txt", "date 010100002020", "hostname evil",
    "hostname -F name.txt", "hostname -b evil", "sysctl -w vm.swappiness=1", "sysctl vm.swappiness=1", "sysctl -p",
    "sysctl --system", "sysctl kernel/../../../etc/shadow", "sysctl /etc/shadow",  # names are paths in /proc/sys
    "timedatectl set-time 10:00", "timedatectl set-ntp false", "timedatectl --monitor show",
    "lspci -xxx", "lspci -q", "lsusb -D /dev/bus/usb/001/001", "modinfo /tmp/evil.ko", "id -u -- sara",
    # disks, processes and memory
    "swapon", "swapon /swapfile", "swapon -a", "swapon --show -a", "findmnt --poll", "df --sync", "lsof -r 1", "lsof -d +L1",
    "free -s 1", "lvs --config x", "top", "top -n 1", "pgrep -F /tmp/pid",
    # ps can print every program's environment, which can hold passwords
    "ps e", "ps auxe", "ps -auxe", "ps aux e", "ps aux -e", "ps -ef aux", "ps -e -u x", "ps -eo pid,environ",
    # users and login
    "passwd", "passwd sara", "passwd -l sara", "passwd -S -l sara", "chage -E 0 sara", "chage -l -E 0 sara", "crontab",
    "crontab -r", "crontab -e", "crontab jobs.txt", "crontab -l jobs.txt", "visudo", "visudo -f /etc/sudoers.d/x",
    "ssh-keygen", "ssh-keygen -l", "ssh-keygen -f /tmp/new", "ssh-keygen -lf /home/sara/.ssh/id_ed25519",
    "ssh-keygen -R host -f /home/sara/.ssh/known_hosts", "ssh-keygen -l -f /tmp/a.pub -t rsa", "ssh-keygen -lf /tmp/a.pub b",
    "ssh-keygen -p -f /tmp/a", "ssh-keygen -lf /dev/watchdog",
    "visudo -c -f /etc/shadow", "sshd", "sshd -f /tmp/c -t", "sshd -D", "getent shadow", "getent gshadow", "getent",
    # packages
    "apt-get install nginx", "apt-get -s -o Debug::NoLocking=1 install nginx", "apt-get -s update",
    "apt-get -s download nginx", "apt-mark hold nginx", "apt-cache gencaches", "apt-cache show /tmp/a.deb",
    "apt-get -s install tmp/a.deb",
    # apt reads a yes or no after an option as its value, so these are real installs
    "apt-get install -y -s no nginx", "apt-get remove -y -s 0 nginx", "apt-get upgrade -y -s off",
    "apt-get install -y --simulate false nginx", "apt-get install -ys No nginx", "apt-get install -s 0x0 nginx",
    "apt-get install -s 0b0 nginx", "apt-get install -s 0B00 nginx",  # zero too, since Debian 13's C library
    "apt-get install -s 00 nginx", "apt-get install --dry-run without nginx", "apt-get install -s disable nginx",
    "dpkg -i a.deb", "dpkg --configure -a",
    "dpkg -l --configure -a", "dpkg -P nginx", "dpkg", "dpkg-query --admindir=/tmp -l",
    # desktop hardware
    "rfkill block all", "rfkill unblock wifi", "rfkill event", "wpctl set-mute @DEFAULT_SINK@ 1", "wpctl",
    "pactl set-sink-mute 0 1", "pactl subscribe", "pactl -s tcp:host list", "aplay", "aplay /tmp/a.wav",
    "aplay -l /tmp/a.wav",
    # web servers
    "nginx", "nginx -s stop", "nginx -c /tmp/n.conf -t", "nginx -t -g x", "apache2ctl", "apache2ctl restart",
    "apache2ctl -t -f /tmp/c", "openssl x509 -in /etc/a.pem -out b.pem", "openssl genrsa", "openssl",
    "openssl x509 -in /etc/ssl/private/site.key -noout",
    "openssl x509 -in file:/etc/ssl/private/site.pem -noout",  # -in takes addresses too
    # programs that are never on the list
    "modprobe iwlwifi", "blkid", "dmesg", "mkdir /x", "sed -n 1p /etc/fstab", "awk 1 /etc/fstab", "sort /etc/fstab",
    "man ls", "env", "xargs", "echo hi",
]


@pytest.mark.parametrize("command", PASS)
def test_system_commands_pass(command):
    verdict = classify(command, NO_LINKS)
    assert (verdict.tier, verdict.reason) == (Tier.READ_ONLY, f"{command.split()[0]} is on the read-only list.")
    assert verdict.argv == tuple(shlex.split(command))  # exactly as typed


@pytest.mark.parametrize("command", REFUSED)
def test_system_commands_refused(command):
    verdict = classify(command, NO_LINKS)
    assert (verdict.tier, verdict.argv) == (Tier.DANGEROUS, None)
    assert "failed" not in verdict.reason  # refused by a rule, not by a crash in one


def test_named_files_follow_links():
    paths = FakePaths(links={"/tmp/link": "/etc/ssl/private/site.key", "/tmp/rules": "/etc/shadow"})
    assert classify("openssl x509 -in /tmp/link -noout", paths).tier is Tier.DANGEROUS
    assert classify("visudo -cf /tmp/rules", paths).tier is Tier.DANGEROUS
