# What Linux AI may run without asking

Linux AI looks at your system before it suggests a repair. This page lists the commands it may run **without asking you**, because they only read. Every other command needs your yes.

The model never decides this. A fixed list in the code does, and a command that isn't exactly on the list counts as dangerous.

**What exists today:** the list and its checks are in the code, and Linux AI uses them to look at your system. The part that repairs things is still being built.

**Try it yourself.** This shows what Linux AI would say about a command, without running it:

```
$ linux-ai check "journalctl --vacuum-si=1M"
dangerous: '--vacuum-si' is not one of journalctl's read-only options.
It would need your explicit yes.
```

## How a command is checked

1. **No shell.** `;`, `|`, `>`, `$` and similar signs are refused, so one command can't hide another.
2. **The program** must be on the list below.
3. **Every option** must be on that program's own list, written out in full. Shortened options are refused, because they can hide something: `journalctl --vacuum-si=1M` deletes logs.
4. **Nothing is expanded.** `~` and wildcards such as `*.log` stay as they are, so the command you see is exactly the command that runs.
5. **Files** are checked after links are followed. A link to a private key counts as the private key. If a file's disk doesn't answer within 10 seconds, such as a network disk that is gone, the command isn't read-only.

## What may run without asking

| Group | Programs | Only like this |
|---|---|---|
| Show a file | `cat` `head` `tail` `wc` `grep` `file` `cmp` `diff` | Not the [files below](#files-that-are-never-read-without-your-yes). No `tail -f`, `grep -R` or `diff -r`. `grep -r` and `diff` read a whole folder only if it has at most 10,000 files and none of them is secret |
| Show names, owners and sizes | `ls` `stat` `find` `du` `namei` `readlink` `realpath` `lsattr` `getfacl` `which` | `find` only searches: no `-delete` or `-exec` |
| Disks | `df` `lsblk` `findmnt` `swapon` `lsof` `lvs` `vgs` `pvs` | `swapon` only with `--show`. `lsof` is much faster with `-nP`: without it, it asks for the name of every address |
| Processes and memory | `ps` `top` `pgrep` `free` `uptime` | `ps` never shows the environment of programs, which can hold passwords. `top` only with `-b` |
| Services, logs and startup | `systemctl` `journalctl` `systemd-analyze` `loginctl` | Only what shows something, such as `systemctl status`. `systemctl show` only with the name of a unit |
| This system | `uname` `hostname` `date` `timedatectl` `id` `groups` `whoami` `sysctl` `lsmod` `modinfo` `lspci` `lsusb` | No new name, time or setting |
| Users and login | `getent` `chage` `passwd` `visudo` `crontab` `sshd` `ssh-keygen` | Only `chage -l`, `passwd -S`, `visudo -c`, `crontab -l`, `ssh-keygen -l`, and `sshd` with `-t`, `-T` or `-G` |
| Packages | `dpkg` `dpkg-query` `apt-cache` `apt-mark` `apt-get` | `apt-get` only as a rehearsal, with `-s`. As root, apt may refresh its own cache in `/var/cache/apt` |
| Desktop hardware | `rfkill` `iw` `wpctl` `pactl` `aplay` | Only listing and showing. `wpctl` and `pactl` run only while the sound service is running, because looking would start it |
| Web servers | `nginx` `apache2ctl` `openssl` | Only checking the settings, and showing a certificate with `openssl x509`. `nginx -t` creates its log files, its temporary folders and an empty pid file if they are missing |
| Network | `ip` `ss` `networkctl` `nmcli` `nft` `iptables` `ip6tables` `ufw` | Only showing. `nmcli` never shows saved Wi-Fi passwords |
| Network tests | `ping` `curl` | See [below](#network-tests) |

## What is never read-only

| Command | Why |
|---|---|
| `sed -n 1p /etc/fstab`, `awk 1 /etc/fstab`, `sort /etc/fstab`, `man ls`, `xargs ls`, `env ls` | These programs can write files or run other programs |
| `ps auxe` | Shows the environment of every program, which can hold passwords |
| `journalctl --vacuum-size=1M`, `journalctl --rotate` | Deletes or rotates logs |
| `ss -K` | Closes network connections |
| `date 010100002020`, `hostname new-name`, `sysctl vm.swappiness=1` | A plain word is enough to change the setting |
| `date -Id 010100002030` | Sets the clock too: `-I` takes the `d`, so the number is a plain word |
| `apt-get remove -y -s no nginx` | apt reads `-s no` as "no rehearsal", so this really removes the package |
| `resolvectl status`, `timedatectl timesync-status` | Start their service if it is stopped, so looking would change the problem. `systemctl status systemd-resolved` and `cat /etc/resolv.conf` don't |
| `systemctl show`, `systemctl --user show` | Without a unit's name, they show the environment that services get, which can hold passwords |
| `diff /etc /mnt/backup/etc` | Compares every file in both folders, including the password file |
| `cat /proc/123/fd/3` | Can take data away from the running program 123 |
| `cat /proc/self/cwd/etc/hostname` | Can mean another file for the check than for the command |
| `systemd-analyze verify nginx.service` | As root it writes to `/run/systemd` |
| `dmesg` | `journalctl -k` shows the same messages |
| `blkid` | Can write a cache file. `lsblk -f` shows the same |
| `curl http://localhost/[1-100000]` | curl reads this as a hundred thousand pages, enough to overload a service |

A command that isn't read-only isn't forbidden. Linux AI shows it to you, with a reason, and runs it only if you say yes.

## Files that are never read without your yes

Their names, owners and permissions may be shown, because many repairs need them.

- **Password files:** `/etc/shadow`, `/etc/gshadow` and their copies.
- **Private keys:** SSH, TLS, WireGuard, OpenVPN, IPsec and GnuPG keys, the keys of paired Bluetooth devices, and any file named `*.key`, `privkey*.pem`, `id_rsa*`, `id_dsa*`, `id_ecdsa*` or `id_ed25519*`. Files named `*.pub`, and the public files in `~/.ssh` such as `config` and `known_hosts`, may be read.
- **Saved network passwords:** NetworkManager, netplan, `/etc/network/interfaces`, `wpa_supplicant`, `iwd` and PPP.
- **Passwords given to services:** `/run/credentials`, `/etc/credstore` and the key that systemd encrypts them with.
- **Logins kept by system programs:** apt (`/etc/apt/auth.conf`), MariaDB (`/etc/mysql/debian.cnf`), printers (`/etc/cups/printers.conf`), Samba, rsync, Exim, Postfix, msmtp, SSSD, `nslcd` and chrony. A recursive `grep` on a folder that holds one, such as `/etc/apt`, needs your yes too; one on `/etc/apt/sources.list.d` doesn't.
- **Personal logins:** browser and Thunderbird profiles, key rings and password stores, `~/.aws`, `~/.azure`, `~/.kube`, the logins of `gcloud`, `gh`, `rclone`, Cargo, Claude Code, Remmina and VNC, and files named `.netrc`, `.git-credentials`, `.pgpass`, `.my.cnf`, `.env`, `.npmrc`, `.pypirc`, `.msmtprc`, `.smbcredentials` or `*.remmina`.
- **History:** any file named `*_history`, such as `.bash_history`.
- **The environment and memory of programs:** in `/proc`, in files named `swapfile` or `swap.img`, and in the files that crashed programs leave behind.
- **Devices:** `/dev`, the registers of PCI cards, and the kernel's test files in `/sys/kernel/debug` and `/sys/kernel/tracing`. Opening some of them can hang or even restart the machine.

These places count everywhere: `/timeshift/snapshots/…/etc/shadow` and `/mnt/etc/shadow` are as secret as `/etc/shadow`.

**This list can miss something.** A password inside an app's own settings file looks like any other text, and so does a private key in a file with an ordinary name. If you know of a place that is missing, please open an issue.

## Network tests

| Command | Limit |
|---|---|
| `ping` | 1 to 5 packets to one host; `-c` is required |
| `getent hosts` | one name at a time |
| `curl` to this machine | any page, one at a time |
| `curl` to another site | only its front page, such as `https://example.org/` |

No option that sends data, saves a file or follows a redirect is allowed. But `curl` also reads your own settings in `~/.curlrc`: if you turned one of these on there, it stays on. A name in a test could still carry a few characters out of your machine. Without such tests, Linux AI couldn't tell a broken network from a site that is down.

## Adding a program

1. Read its manual page for **Debian 13**, and look for options that write, wait for ever, read other files or run other programs.
2. Add a rule to [`files.py`](../src/linux_ai/domain/read_only/files.py), [`system.py`](../src/linux_ai/domain/read_only/system.py) or [`network.py`](../src/linux_ai/domain/read_only/network.py). List only the options that a repair needs.
3. Add commands that must pass and commands that must be refused to the tests, and add the program to the table above. The tests fail if the page and the code differ.

The reasons behind these rules are in the [Phase 3 design](../../plan/2026-12-17-phase-3-observe-tools-design.md).
