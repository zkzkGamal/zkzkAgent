"""Runs inside the virtual machine of scripts/vm-check.sh, as root. Never run it on a real machine.

It looks at the machine as three users, checks what they see, and makes sure
that looking changed nothing. The last line is `VM check passed` only if
everything was as expected.
"""

import os
import subprocess
import sys

CODE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, CODE)

from linux_ai.domain.reply import COLLECTORS  # noqa: E402
from linux_ai.domain.shorten import FIRST_LOOK_CHARS  # noqa: E402

HIDDEN = "(some messages are hidden: run as root to see all)"
CHECKS = {  # command -> its tier
    "df -h": "read_only",
    "systemctl restart cron": "dangerous",
    "journalctl --vacuum-si=1M": "dangerous",
    "cat /etc/shadow": "dangerous",
    "cat /proc/self/root/etc/shadow": "dangerous",
    # Found by the final review of Phase 3. Tried here as root, the first two really removed a package and
    # set the clock, and the third showed the password file.
    "apt-get remove -y -s 0 nano": "dangerous",
    "date -Id 010100002030": "dangerous",
    "cat /proc/self/cwd/etc/shadow": "dangerous",
    "resolvectl status": "dangerous",
    "timedatectl timesync-status": "dangerous",
}
STARTED_BY_A_QUESTION = ("systemd-resolved", "systemd-timesyncd")
SYSTEM_FOLDERS = ("/etc", "/usr", "/boot", "/root", "/home", "/var/lib/dpkg", "/var/lib/apt", "/var/spool")
STAMP = "/run/vm-check-stamp"
failures = []


def expect(good, what):
    print(f"  {'ok  ' if good else 'FAIL'} {what}")
    if not good:
        failures.append(what)


def linux_ai(user, *words):
    command = ["runuser", "-u", user, "--", "env", f"PYTHONPATH={CODE}", "python3", "-B", "-m", "linux_ai", *words]
    # started in /var: where the user is must not matter
    return subprocess.run(command, capture_output=True, text=True, timeout=120, cwd="/var")


def look_as(user, sees_all):
    print(f"\n===== linux-ai observe, as {user} =====")
    ran = linux_ai(user, "observe")
    print(ran.stdout + ran.stderr)
    text = ran.stdout.removesuffix("\n")
    names = tuple(block.split("\n")[0].split(":")[0] for block in text.split("\n\n"))
    expect(ran.returncode == 0, "it ends well")
    expect(names == COLLECTORS, "it shows all 8 parts")
    expect(len(text) <= FIRST_LOOK_CHARS, f"it fits: {len(text)} of {FIRST_LOOK_CHARS} characters")
    expect("not installed" not in text and ": exit " not in text, "every command is there and works")
    what = "it sees every message" if sees_all else "it says that messages are hidden"
    expect((HIDDEN not in text) == sees_all, what)


def main():
    subprocess.run(["useradd", "--create-home", "sara"], check=True)  # a plain user, without the group adm
    with open("/etc/os-release", encoding="utf-8") as release:
        print(next(line for line in release if line.startswith("PRETTY_NAME=")).strip())
    subprocess.run(["sleep", "1.1"], check=True)  # so that any later change is newer than the stamp
    with open(STAMP, "w", encoding="utf-8"):
        pass
    look_as("root", sees_all=True)
    look_as("debian", sees_all=True)  # in the group adm, like the first user of many systems
    look_as("sara", sees_all=False)
    network = linux_ai("root", "observe", "network").stdout
    print("\n===== The closed-off network =====")
    outside = subprocess.run(["getent", "hosts", "deb.debian.org"], capture_output=True, timeout=60)
    expect(outside.returncode != 0, "this machine can't reach the internet")
    expect(" UP 10.0.2.15/24" in network, "the network part shows the network card and its address")
    expect("no default route" in network, "it also shows that there is no way out")
    print("\n===== linux-ai check =====")
    for command, tier in CHECKS.items():
        shown = linux_ai("root", "check", command).stdout
        expect(shown.startswith(f"{tier}: "), f"{command} -> {shown.splitlines()[0] if shown else 'nothing'}")
    print("\n===== Did looking change anything? =====")
    changed = subprocess.run(
        ["find", *SYSTEM_FOLDERS, "-xdev", "-newer", STAMP], capture_output=True, text=True
    ).stdout.splitlines()
    expect(not changed, f"no file changed in {' '.join(SYSTEM_FOLDERS)}")
    print("\n".join(changed[:20]))
    print("\n===== Does looking start a stopped service? =====")
    for service in STARTED_BY_A_QUESTION:
        subprocess.run(["systemctl", "stop", service], check=True)
    linux_ai("root", "observe")
    for service in STARTED_BY_A_QUESTION:
        state = subprocess.run(["systemctl", "is-active", service], capture_output=True, text=True).stdout.strip()
        expect(state == "inactive", f"{service} is still stopped: {state}")
    print("\n===== A disk error =====")
    os.mkdir("/run/broken")
    for command in (
        "truncate -s 64M /run/broken.img", "mkfs.ext4 -q /run/broken.img",
        "mount -o loop,errors=remount-ro /run/broken.img /run/broken",
    ):
        subprocess.run(command.split(), check=True)
    expect("ext4 errors" not in linux_ai("sara", "observe", "disk").stdout, "a healthy disk has no errors")
    device = os.path.basename(
        subprocess.run(["findmnt", "-no", "SOURCE", "/run/broken"], capture_output=True, text=True).stdout.strip()
    )
    with open(f"/sys/fs/ext4/{device}/trigger_fs_error", "w", encoding="utf-8") as trigger:
        trigger.write("made up")
    disk = linux_ai("sara", "observe", "disk").stdout
    expect(f"ext4 errors: {device} 1" in disk, "a plain user sees the error in the disk part")
    print(f"VM check FAILED: {len(failures)} problem(s)" if failures else "VM check passed")


if __name__ == "__main__":
    main()
