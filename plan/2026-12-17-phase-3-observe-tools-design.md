# Phase 3: Observe tools (design)

Status: approved by Zkaria · Date: 2026-12-17 · Branch: `v2-phase-3-observe-tools`
Main design: [2026-12-07-linux-ai-v2-design.md](2026-12-07-linux-ai-v2-design.md) · Reply format: [v2/docs/tool-schema.md](../v2/docs/tool-schema.md) · Checklist: [CHECKLIST.md](CHECKLIST.md)

## 1. Intent

The observe tools are the AI's eyes. They look at the machine, shorten what they see so a small model on a weak CPU can read it, and make sure that looking never changes anything. This is the first part of v2 that runs commands on a real system.

## 2. Goals, non-goals, anti-goals

**Goals**
- Eight collectors that show the state of the machine in about 1,000 tokens together.
- v2's own list of read-only commands, with the exact options each one may use.
- One safe way to run a read-only command: no shell, a time limit, a size limit.
- `linux-ai observe`, so a person can see exactly what the model will see.

**Non-goals (later phases)**
- The agent loop, snapshots, fixes and the model client. Nothing in Phase 3 changes the system.
- Which commands are plain writes. Until that is decided, everything that isn't read-only needs the user's explicit yes (Phase 5).
- Fault injection (Phase 4).

**Anti-goals**
- A "read-only" command that changes something through an option we forgot.
- A private key or password in the output.
- Losing the one line that matters because the text was too long.

## 3. Decisions (Zkaria, 2026-12-17, after the research in §4)

| # | Question | Decision |
|---|---|---|
| O1 | Session size | **4,096 tokens** for a whole repair (§5). Changes CLAUDE.md §6 (`max_seq_length` 2048 → 4096). Phase 6 tests whether that trains on 8 GB. |
| O2 | What a collector shows | **Real lines, filtered**: real command output, only the rows that matter (§6). |
| O3 | Shortening | **Group repeats, then keep the start and the end** (§7). |
| O4 | Eighth collector | **Yes: `system`** (Linux version, kernel, clock, broken packages). Changes the Phase 1 reply format. |
| O5 | Files the AI may read | **All except secret places** (§8.3). |
| O6 | Network tests | **Small tests only**: ping, name lookup, any page on this machine, the front page of another site (§8.4). |
| O7 | VM check | **In Phase 3**, not moved to Phase 4 (§11). |
| O8 | VM tool | **QEMU directly**, for Phase 3 and Phase 4. |
| O9 | Debian 13 image | Downloaded at the VM task, after asking (417 MB). |

## 4. What we found

**Measured on the dev machine** (Ubuntu 22.04, i7-10850H, CPU only, 4 threads, local models in Ollama):

| What | Result |
|---|---|
| Reading speed | `qwen3.5:0.8b` 62 tokens/s, `qwen3:4b` 18 tokens/s. Estimate for our 2B–3B candidates: about 30 |
| Characters per token | log lines 2.2 to 2.7; tables 1.6 to 1.7, because the spaces used for alignment cost tokens |
| Raw output since the last boot | kernel warnings 105,338 characters; `ps aux` 116,097 |
| Repeats | 148 error lines are 24 different messages; the last 20 hold only 4 |
| `dmesg` | refused for a normal user; `journalctl -k` shows the same messages and worked |

**From others:**

| Source | What we take from it |
|---|---|
| [TACO](https://arxiv.org/abs/2604.19572) (2026) | Cutting terminal output blindly can remove the line the next step needs. |
| [Beyond Token Savings](https://arxiv.org/abs/2609.32961) (2026, about 35,000 runs) | Fewer tokens don't always mean a faster agent, so measure the effect on repairs in Phase 6. |
| [llama.cpp issue 19858](https://github.com/ggml-org/llama.cpp/issues/19858) | On Qwen3.5-type models the server can be forced to read the whole session again. **Text already sent is never edited or removed**, only added to. |
| [CVE-2026-28363](https://cvemon.intruder.io/cves/CVE-2026-28363) | An agent blocked `sort --compress-program`, but GNU programs accept short forms, so `--compress-prog` ran. List the allowed options exactly and refuse everything else. |
| [Pwning Claude Code in 8 Different Ways](https://flatt.tech/research/posts/pwning-claude-code-in-8-different-ways) (2026) | `man`, `sort` and `sed` look read-only but can run other programs. They stay off our list. |
| [linux-mcp-server](https://github.com/rhel-lightspeed/linux-mcp-server) (Red Hat) | A read-only Linux diagnosis server also uses fixed commands for its first look. Its default of 100 log lines is too much for our model. |
| Debian 13 manual pages | `ss -K` closes connections and `ss -D` writes a file; `journalctl` can delete, rotate and flush logs, and `--cursor-file` writes one. |

## 5. The budget

Limits are in characters, because the runtime can't count tokens without the model. At about 2 characters per token:

| Part | Limit | About |
|---|---|---|
| First look, all 8 collectors together | 2,000 characters | 1,000 tokens, 33 s of reading at 30 tokens/s |
| Output of one step (1 to 3 commands or collectors) | 1,000 characters | 500 tokens, 17 s |

**Fair shares.** The parts of a look share its limit. A part that needs less than its share leaves the rest to the others. A healthy collector takes one short line, so the space goes to the collectors that have something to say.

**Does a repair fit?** Estimate, to be measured on recorded sessions in Phase 5:

| Part of the session | Tokens |
|---|---|
| Instructions and the user's report | 350 |
| First look | 1,000 |
| Causes, two probes, fix, verify, final explanation | 1,450 |
| **A normal repair** | **2,800** |
| One failed fix: rollback, another probe, fix and verify | 870 |
| **With one retry** | **3,670 of 4,096** |

What the runtime does when a session is full belongs to the loop (Phase 5).

**Changed on 2026-12-23 (Zkaria):** the first look was 1,600 characters. On the dev machine, with 12 different errors and 92 kernel warnings, that showed only 2 messages of each. 2,000 shows 3. The model can ask for `errors` alone and then sees 8. Phase 5 measures this again on recorded faults.

## 6. The collectors

Every command below ran on the dev machine. The Debian 13 run is in §11.

| Name | Commands | What is kept |
|---|---|---|
| `system` (new) | `cat /etc/os-release`, `uname -r`, `uptime -p`, `timedatectl show -p Timezone -p NTPSynchronized -p TimeUSec`, `dpkg --audit` | The system's name and version, and the other lines as they are. `dpkg` only where it is installed. |
| `errors` | `journalctl -b -p err -n 500 -o short --no-hostname --no-pager` | Everything except kernel lines, which `kernel` shows. Repeats grouped. |
| `failed_units` | `systemctl list-units --state=failed,auto-restart --plain --no-legend --no-pager` | All rows. `auto-restart` catches a service that crashes again and again, which `--failed` misses. |
| `kernel` | `journalctl -k -b -p warning -n 500 -o short --no-hostname --no-pager` | Repeats grouped. |
| `disk` | `df -hl`, `df -il`, `findmnt -rn -o TARGET,SOURCE,FSTYPE,OPTIONS`, `grep -rs [1-9] /sys/fs/ext4 --include=errors_count` | The row for `/`; filesystems at 80% or more, in space or inodes; disks mounted read-only; disks where ext4 counted errors, because since Linux 6.12 the mount options no longer show that ext4 stopped writing (final review); a count of the others. Image filesystems that are always full (`squashfs`, `efivarfs`) are left out. |
| `memory` | `free -m` | All 3 lines. |
| `processes` | `top -b -n 2 -d 1 -w 200` | From the second measurement: the line with the load, the 4 processes using the most CPU and the 3 using the most memory. The first measurement is an average since the start, which hides a program that went wrong an hour ago. |
| `network` | `ip -brief address`, `ip route show default`, `cat /etc/resolv.conf` | Real interfaces (without `lo`, containers and virtual bridges) and a count of the others; the default route or `no default route`; the DNS server lines, or the error if the file is missing. |

Example, on a machine whose main disk is nearly full:

```
disk
Filesystem Size Used Avail Use% Mounted on
/dev/vda1 20G 19G 0.2G 99% /
(2 more filesystems, all below 80%)
```

- **Nothing to report** is one line: `failed_units: none`.
- **A command that fails** shows its name, exit code and error. A missing program shows `not installed`.
- **No rights:** the runtime uses the rights of whoever starts it. When the system hides something, such as other users' log messages, the collector says so. An empty log must never look like a healthy one.
- The first look sends **nothing to the network**.

**Which categories does this cover?**

| Category | Seen in the first look | Found with probes, for example |
|---|---|---|
| Disk and mounts | `disk`, `kernel` | `du`, `lsblk`, `lsof +L1`, `cat /etc/fstab` |
| Network and DNS | `network` | `ping`, `getent hosts`, `ip route get`, `nft list ruleset` |
| Desktop hardware | `kernel`, `failed_units` | `rfkill`, `nmcli`, `lsmod`, `wpctl status` |
| Packages | `system` | `apt-cache policy`, `apt-mark showhold`, `apt-get -s install` |
| Services | `failed_units`, `errors` | `systemctl status`, `systemctl cat`, `journalctl -u`, `ss -tlnp` |
| Permissions, users, login | `errors` | `namei -l`, `stat`, `id`, `lsattr`, `visudo -c` |
| Startup | `failed_units`, `kernel` | `systemd-analyze blame`, `systemctl is-enabled`, `sysctl` |
| Web servers | `failed_units`, `errors` | `nginx -t`, `apache2ctl configtest`, `curl`, `openssl x509` |
| Resources | `memory`, `processes`, `kernel` | `ps`, `swapon --show`, `systemctl show` |
| SSH | `failed_units`, `errors` | `sshd -t`, `sshd -T`, `ls -l` |
| Time and schedules | `system` | `timedatectl`, `systemctl list-timers`, `crontab -l` |

## 7. Shortening

Applied to collectors and to the model's own probes, in this order:

1. **Make it safe to show.** Control characters, terminal codes and hidden Unicode become visible escapes like `\x1b`. A line in a log can't repaint the user's terminal.
2. **Shorten by kind.** The kind comes from the program, never from a guess about the text:

| Kind | For | What happens |
|---|---|---|
| Log | `journalctl`, files in `/var/log` | Lines that differ only in their numbers become one line, in the order they first appeared: `… (31 times, last 10:52:10)`. Since Phase 4 the line also names up to three other devices, addresses or services (`also sda2, sda3`), and a stack trace of the kernel becomes one line, `(stack trace, 27 lines not shown)`: two memory kills gave 54 such lines, and they pushed 26 lines out of the first look |
| Table | `df`, `free`, `ps`, `ss`, `ip`, `lsblk`, `systemctl list-…` and similar | Runs of spaces become one space |
| Exact | everything else, such as `cat` of a settings file | Nothing. Spaces at the start of a line can matter, and the model needs the exact text to fix it |

3. **Cut to the limit.** Keep the start and the end, whole lines where possible, and say what is missing: `… (cut 120 lines here)`.

The [reply format page](../v2/docs/tool-schema.md) gets the limits and the new marker.

## 8. The read-only rules

### 8.1 How they work

`zkzk_shared.domain.command_policy` still gives the tier. It gets one small addition: a policy may carry a **check per program**, which sees the final words of the command and returns a reason to refuse. `V1_POLICY` has none, so v1's results don't change. v2's list and checks live in `v2/src/linux_ai/domain/read_only.py`.

- **Every option is listed.** An option that isn't on the program's list is refused, including short forms of long options (`--vacuum-si`). Joined short options (`-tulnp`) are split and checked letter by letter.
- **No option hides as a value.** A value that starts with `-` is refused, except a negative number where the program takes one (`journalctl -b -1`).
- **Subcommands are listed too:** `systemctl status` is fine, `systemctl restart` isn't.
- **Shell operators stay refused**, as today. The model doesn't need `| tail`: the runtime shortens the output.

### 8.2 The programs

Each one helps with at least one of the 100 fault types. The exact options are written with the Debian 13 manual page open, in the plan's tasks.

| Group | Programs | Special rules |
|---|---|---|
| Files | `cat` `head` `tail` `wc` `grep` `ls` `stat` `file` `find` `du` `namei` `readlink` `realpath` `lsattr` `getfacl` `cmp` `diff` | §8.3. No `tail -f`, no `file -C`. `find` keeps v1's list of read-only tests. |
| Disks | `df` `lsblk` `findmnt` `swapon` `lsof` `lvs` `vgs` `pvs` | `swapon` only with `--show`. |
| Processes and memory | `ps` `pgrep` `free` `uptime` | |
| Services, logs and startup | `systemctl` `journalctl` `systemd-analyze` `loginctl` | Only subcommands that show something. |
| This system | `uname` `hostname` `date` `timedatectl` `id` `groups` `whoami` `sysctl` `lsmod` `modinfo` `lspci` `lsusb` | `hostname` takes no name; `date` takes only a `+format`; `sysctl` takes no `=`. |
| Users and login | `getent` `chage` `passwd` `visudo` `crontab` `sshd` | Only `chage -l`, `passwd -S`, `visudo -c`, `crontab -l`, `sshd -t` and `sshd -T`. `getent` not for `shadow`. |
| Packages | `dpkg` `dpkg-query` `apt-cache` `apt-mark` `apt-get` | `apt-get` only as a rehearsal (`-s`); `apt-mark` only `showhold`. |
| Network | `ip` `ss` `ping` `curl` `nmcli` `nft` `iptables` `ufw` | §8.4. Only the forms that show something; no `resolvectl`, which starts a stopped systemd-resolved (final review); no `ss -K` or `-D`; no `nmcli --show-secrets`. |
| Desktop hardware | `rfkill` `iw` `wpctl` `pactl` `aplay` | Only listing. |
| Web servers | `nginx` `apache2ctl` `openssl` | `nginx -t` and `-T` without another config file; `apache2ctl` only its tests; `openssl x509` without `-out`. |

**Left out on purpose:** `mkdir` (it writes), `sed`, `awk`, `sort`, `man`, `less`, `xargs` and `env` (they can run other programs), `dmesg` (`journalctl -k` does the same), `blkid` (it can write a cache file; `lsblk -f` does the same), `echo` (it shows nothing about the system).

### 8.3 Files

Two kinds of files can't be read as a probe. Their names, owners and permissions can still be listed.

- **Secret places:** password files (`/etc/shadow`, `/etc/gshadow` and their copies); private keys (SSH, TLS, WireGuard, OpenVPN, IPsec, GnuPG, paired Bluetooth devices); saved Wi-Fi passwords; logins kept by system programs, such as apt, MariaDB, CUPS, Samba and Postfix; browser profiles, key rings and password stores; login files such as `~/.netrc` and `~/.aws`; shell history; `/proc/*/environ`; swap files and crash files. They count at any depth, so a Timeshift copy of `/etc/shadow` is secret too. The full list is in the code, with a test for each line.
- **Device files and memory:** everything in `/dev` except `/dev/null`, plus `/proc/kcore`, `/proc/kmsg`, the registers of PCI cards, and the kernel's test files in `/sys`. Opening some of these can hang, or even restart the machine (`/dev/watchdog`).
- **Paths through a running program**, such as `/proc/123/fd/3` and `/proc/self/cwd`: reading can take data away from the program, or the name means another file for the check than for the command.

The path is checked **after** `~`, wildcards and links are followed, so `/etc/sha*`, a link in `/tmp` and `/proc/self/root/etc/shadow` are caught too. A recursive `grep`, or a `diff` of folders, is refused on a folder that contains a secret place, such as `/etc`. Any other folder is looked through first: one secret file in it, or more than 10,000 files, and the command is refused (final review).

A read that is refused here is not impossible. The model can put it in a `fix` step, where the user sees it and must say yes, or ask the user.

**Honest limit:** a list of secret places can miss one, such as a password in an app's own settings file.

### 8.4 Network tests

| Allowed | Limits |
|---|---|
| `ping` | `-c` is required, 1 to 5 packets |
| `getent hosts` | one name |
| `curl` to this machine (`127.0.0.1`, `localhost`, `[::1]`) | any page, one at a time: `[1-9]` in an address means many pages, so it is refused |
| `curl` to another site | only its front page: no path, no `?`, no user name |

`curl` only reads: no data to send, no extra headers, no output file except `/dev/null`, no following of redirects. The user's own `~/.curlrc` can still turn these on. A name or host can still carry a few characters out. That is the price of being able to test the network at all.

## 9. Running a command

One function in `infrastructure/` runs a read-only command. It takes the checked words from the policy, never a text.

- **No shell**, and input from `/dev/null`, so nothing waits for an answer.
- **Fixed search path** `/usr/sbin:/usr/bin:/sbin:/bin`. A fake `cat` in the user's folder is never used, and `sshd` and `nginx` are found for a normal user too.
- **Clean environment:** English output (`LC_ALL=C.UTF-8`), no pager, no colors, and only the few variables that are needed, such as the proxy settings and the user's session bus. This machine itself is never asked through a proxy.
- **10 seconds**, then the command and its children are stopped, and the model reads `no answer after 10 seconds`, or `stopped after 10 seconds: the end may be missing` if there was some output. On a dying disk, that is a finding in itself.
- **10 seconds for following a path** too (Phase 4). The check follows links before the command runs, and with a network disk that was gone it waited for ever; not even Ctrl+C ended it. Now the command is refused, with the reason.
- **`wpctl` and `pactl` run only while the sound service runs** (Phase 4). Measured on Debian 13: they start a stopped one through its socket. `systemctl --user is-active` is asked first, and it starts nothing.
- **200,000 bytes** at most are kept: the start and the end, because the newest lines of a log come last (final review).

## 10. Approaches

| Question | Picked | Not picked |
|---|---|---|
| Where v2's rules live | A small hook in the shared policy, the rules in v2 | All rules in `shared/`: v1 doesn't need them. A second policy in v2: two places would decide what is safe. |
| How a wrong "read-only" is prevented | Exact lists | Blocking known bad options: the research shows why this fails. A read-only sandbox around each command: worth having as a second layer, but it can't stop `systemctl restart`, which only sends a message to systemd. Raised again in Phase 7. |
| How to count the budget | Characters | Asking llama-server to count tokens: exact, but needs the model running in every test. |

**Layout**

| File in `v2/src/linux_ai/` | What it holds |
|---|---|
| `domain/read_only.py` | v2's policy: programs, options, secret places, network rules |
| `domain/shorten.py` | safe text, grouping, cutting, fair shares |
| `domain/collectors.py` | each collector's commands and filter |
| `application/observe.py` | runs collectors through a `Shell` port and fits them into the budget |
| `infrastructure/shell.py` | runs one command (§9) |
| `interfaces/cli/` | `linux-ai observe [name …]` |

## 11. The VM check

`scripts/vm-check.sh` starts a fresh Debian 13 machine, runs the observe tools in it, prints the result and deletes the machine's changes.

- **Image:** Debian's own `debian-13-generic-amd64.qcow2`, 417 MB, kept in `~/.cache/linux-ai/`, checked against Debian's `SHA512SUMS`. The `generic` image has the standard kernel that Phase 4 needs.
- **Reset:** the image is never written to. Changes go into a small separate file, which is deleted at the end.
- **No way out:** the VM has a closed-off network card. It gets an address but can reach neither the host nor the internet. (Without any card, Debian waits 2 minutes for one.) There is no shared folder: our code goes in on a read-only CD image.
- **Space:** the dev machine has 17 GB free. The script stops if less than 5 GB is free.
- It doesn't run in CI. A run takes about 20 seconds.
- **Looking must change nothing:** after the runs, no file in the system folders may be newer than before.

## 12. Testing

| What | How |
|---|---|
| Rules | For every program: forms that must pass, and forms that must be refused. Includes every write form named in this design, `date -s`, `hostname NAME`, `file -C`, `mkdir`. |
| Rules, at scale | Random options on every program: whatever is accepted uses only listed options. |
| Collectors and rules together | Every collector command is read-only under v2's own policy. |
| Our catalog | Every `fix` line in the 22 recipes is refused as a probe. |
| Shortening | Nothing over the limit; the first and last lines survive; a rare error among 10,000 repeats survives. |
| Filters | Made-up sample output, healthy and broken. **No text from a real person's machine goes into git.** |
| Runner | Real harmless commands: time limit, size limit, a fake `cat` earlier in the path. |
| By hand | `linux-ai observe` on the dev machine, then in the VM. |

## 13. Calls made by Claude (please check)

1. Limits: 2,000 characters for the first look (1,600 until Task 8), 1,000 per step, 10 seconds, 200,000 bytes kept at most.
2. Grouping only for logs and space removal only for tables, so settings files stay exact.
3. A collector leaves out `exit 0`. Only a failure shows an exit code.
4. The thresholds: 80% for disks; 4 processes by CPU and 3 by memory.
5. The program list in §8.2, and what is left out.
6. Until plain writes are decided, every command that isn't read-only counts as DANGEROUS and needs an explicit yes.
7. The VM script is in `scripts/`, because nothing in `v2/data_engine/` may run commands yet.
8. CLAUDE.md §4 says `dmesg`; it becomes `journalctl -k`.

## 14. Deliverables of Phase 3

- The code and tests in §10 and §12, and the new check in `shared/`.
- `v2/docs/tool-schema.md`: 8 collectors, their commands, the limits, the new marker.
- `v2/docs/read-only-commands.md`: the list for people, checked against the code by a test.
- `scripts/vm-check.sh`, and one successful run on Debian 13.
- CLAUDE.md §4 and §6, the main design and the checklist updated.

**Done when** `linux-ai observe` runs on the dev machine and in a fresh Debian 13 VM, its output fits the budget, and every test passes.
