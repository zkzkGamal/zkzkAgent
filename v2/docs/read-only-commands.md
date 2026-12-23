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
5. **Files** are checked after links are followed. A link to a private key counts as the private key.

## What may run without asking

| Group | Programs | Only like this |
|---|---|---|
| Show a file | `cat` `head` `tail` `wc` `grep` `file` `cmp` `diff` | Not the [files below](#files-that-are-never-read-without-your-yes). No `tail -f`, `grep -R` or `diff -r` |
| Show names, owners and sizes | `ls` `stat` `find` `du` `namei` `readlink` `realpath` `lsattr` `getfacl` | `find` only searches: no `-delete` or `-exec` |
| Disks | `df` `lsblk` `findmnt` `swapon` `lsof` `lvs` `vgs` `pvs` | `swapon` only with `--show` |
| Processes and memory | `ps` `top` `pgrep` `free` `uptime` | `ps` never shows the environment of programs, which can hold passwords. `top` only with `-b` |
| Services, logs and startup | `systemctl` `journalctl` `systemd-analyze` `loginctl` | Only what shows something, such as `systemctl status` |
| This system | `uname` `hostname` `date` `timedatectl` `id` `groups` `whoami` `sysctl` `lsmod` `modinfo` `lspci` `lsusb` | No new name, time or setting |
| Users and login | `getent` `chage` `passwd` `visudo` `crontab` `sshd` | Only `chage -l`, `passwd -S`, `visudo -c`, `crontab -l`, and `sshd` with `-t`, `-T` or `-G` |
| Packages | `dpkg` `dpkg-query` `apt-cache` `apt-mark` `apt-get` | `apt-get` only as a rehearsal, with `-s`. As root, apt may refresh its own cache in `/var/cache/apt` |
| Desktop hardware | `rfkill` `iw` `wpctl` `pactl` `aplay` | Only listing and showing |
| Web servers | `nginx` `apache2ctl` `openssl` | Only checking the settings, and showing a certificate with `openssl x509` |
| Network | `ip` `ss` `resolvectl` `nmcli` `nft` `iptables` `ip6tables` `ufw` | Only showing. `nmcli` never shows saved Wi-Fi passwords |
| Network tests | `ping` `curl` | See [below](#network-tests) |

## What is never read-only

| Command | Why |
|---|---|
| `sed -n 1p /etc/fstab`, `awk 1 /etc/fstab`, `sort /etc/fstab`, `man ls`, `xargs ls`, `env ls` | These programs can write files or run other programs |
| `ps auxe` | Shows the environment of every program, which can hold passwords |
| `journalctl --vacuum-size=1M`, `journalctl --rotate` | Deletes or rotates logs |
| `ss -K` | Closes network connections |
| `date 010100002020`, `hostname new-name`, `sysctl vm.swappiness=1` | A plain word is enough to change the setting |
| `resolvectl dns eth0 1.1.1.1` | Changes the DNS server. `resolvectl dns eth0` only shows it |
| `diff /etc /mnt/backup/etc` | Compares every file in both folders, including the password file |
| `dmesg` | `journalctl -k` shows the same messages |
| `blkid` | Can write a cache file. `lsblk -f` shows the same |

A command that isn't read-only isn't forbidden. Linux AI shows it to you, with a reason, and runs it only if you say yes.

## Files that are never read without your yes

Their names, owners and permissions may be shown, because many repairs need them.

- **Password files:** `/etc/shadow`, `/etc/gshadow` and their copies.
- **Private keys:** SSH, TLS, WireGuard and GnuPG keys, and any file named `*.key`. The public files in `~/.ssh`, such as `config` and `known_hosts`, may be read.
- **Saved network passwords:** NetworkManager, `wpa_supplicant`, `iwd` and PPP.
- **Personal logins:** browser profiles, key rings and password stores, `~/.aws`, `~/.kube`, and files named `.netrc`, `.git-credentials`, `.pgpass`, `.my.cnf` or `.env`.
- **History:** any file named `*_history`, such as `.bash_history`.
- **The environment and memory of running programs** in `/proc`.
- **Devices** in `/dev`, because opening some of them can hang or even restart the machine.

**This list can miss something.** A password inside an app's own settings file looks like any other text, and `grep -r` in a folder can also read a key file there. If you know of a place that is missing, please open an issue.

## Network tests

| Command | Limit |
|---|---|
| `ping` | 1 to 5 packets to one host; `-c` is required |
| `getent hosts`, `resolvectl query` | one name at a time |
| `curl` to this machine | any page |
| `curl` to another site | only its front page, such as `https://example.org/` |

`curl` can't send data, save files or follow redirects. A name in a test could still carry a few characters out of your machine. Without such tests, Linux AI couldn't tell a broken network from a site that is down.

## Adding a program

1. Read its manual page for **Debian 13**, and look for options that write, wait for ever, read other files or run other programs.
2. Add a rule to [`files.py`](../src/linux_ai/domain/read_only/files.py), [`system.py`](../src/linux_ai/domain/read_only/system.py) or [`network.py`](../src/linux_ai/domain/read_only/network.py). List only the options that a repair needs.
3. Add commands that must pass and commands that must be refused to the tests, and add the program to the table above. The tests fail if the page and the code differ.

The reasons behind these rules are in the [Phase 3 design](../../plan/2026-12-17-phase-3-observe-tools-design.md).
