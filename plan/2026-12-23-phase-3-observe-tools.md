# Phase 3: Observe tools — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans, inline (Zkaria's rule: no subagents). Every task STOPS twice for Zkaria's OK: before building, and before committing. Every command is shown in the chat before it runs. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Eight read-only collectors that show a machine's state in 2,000 characters, v2's own read-only command rules, and `linux-ai observe` / `linux-ai check`, checked on the dev machine and in a fresh Debian 13 VM.

**Architecture:** The rules and the shortening are pure code in `domain/`. One small hook in `zkzk_shared`'s policy lets v2 check each program's words. `infrastructure/shell.py` is the only code that runs a command. `application/observe.py` puts collectors and commands into blocks that fit the budget.

**Tech Stack:** Python ≥3.10 standard library, `zkzk_shared`, pytest. QEMU 6.2 and `genisoimage` for the VM check (already installed on the dev machine).

**Spec:** [2026-12-17-phase-3-observe-tools-design.md](2026-12-17-phase-3-observe-tools-design.md) (approved). Reply format: [v2/docs/tool-schema.md](../v2/docs/tool-schema.md).

## Global Constraints

- The runtime (`v2/src/linux_ai/`, `shared/src/`) imports only the standard library and `zkzk_shared`; layers point inward (the existing architecture tests).
- `domain/` does no I/O. Only `infrastructure/shell.py` starts a process.
- Python ≥3.10 (CI runs 3.10 and 3.13).
- Numbers: `FIRST_LOOK_CHARS = 2_000` (1,600 until Task 8; Zkaria, 2026-12-23), `STEP_CHARS = 1_000`, time limit 10 seconds, read limit 200,000 bytes.
- Collectors, in this order: `system`, `errors`, `failed_units`, `kernel`, `disk`, `memory`, `processes`, `network`.
- Commands run with `PATH=/usr/sbin:/usr/bin:/sbin:/bin`, `LC_ALL=C.UTF-8`, `HOME=/nonexistent`, in `/`, input from `/dev/null`, no shell.
- **v2 never expands wildcards or `~`** (Zkaria, 2026-12-23): what is shown is exactly what runs.
- `V1_POLICY` gives exactly the results it gives today: `shared/tests/test_command_gate.py` and v1's 85 tests pass unchanged.
- `V2_POLICY.writes` is empty: anything that isn't read-only is DANGEROUS and needs an explicit yes.
- No literal web address in `v2/src` (the CI network grep): write scheme names and `://` separately.
- Test samples are made up. **No output from a real machine goes into git.**
- Nothing in Phase 3 changes the system. Tests run only harmless programs (`true`, `false`, `sleep`, `yes`, `printf`, `cat`, `env`, `pwd`, `sh -c` for the runner's own tests).
- No v1 file changes. Branch `v2-phase-3-observe-tools`. Commits end with `Co-Authored-By: Claude <noreply@anthropic.com>`. Nobody pushes without Zkaria's OK.

## Calls this plan makes (please check)

1. **`~` is not expanded either,** for the same reason as wildcards. A `~` or a wildcard in a file name is refused with the reason `write the full path: ~ and wildcards are not expanded`. Patterns that a program matches itself (`find -name '*.gz'`, `grep`, `journalctl -g`) stay allowed.
2. **`df` leaves out squashfs and efivarfs itself** (`-x squashfs -x efivarfs`), instead of our code filtering them.
3. **The read limit counts bytes** (200,000), because a process gives bytes.
4. **`HOME=/nonexistent`**, so `top` ignores `~/.toprc`, which could change its columns. *Corrected in Task 7:* `curl` still finds `~/.curlrc`, because it also looks up the home folder in the user list. That is fine: it is the user's own file, and a proxy in it can be the very thing to repair.
5. **A program check that crashes counts as DANGEROUS,** never as read-only.
6. **`--` is refused in every program.** It's rarely needed, and programs disagree on what it means.

## Review Focus

1. **Output that isn't UTF-8,** such as a binary file read by `cat` or a Latin-1 log: shown with replacement characters, never a crash. (Task 7)
2. **One enormous line,** such as a 1 MB log line: cut inside the line, still within the limit. (Task 6)
3. **A child that keeps the output open** after its parent exits (`sh -c 'sleep 30 & echo started'`): the runner still returns at the time limit. (Task 7)
4. **A user without journal rights:** the collector says that messages are hidden. An empty log never looks healthy. (Task 8)
5. **A secret file reached by a detour:** `/proc/self/root/etc/shadow`, `/etc/../etc/shadow`, `//etc//shadow`, a link in `/tmp`. (Task 3)

---

### Task 1: The eighth collector, `system`

**Files:** Modify `v2/src/linux_ai/domain/reply.py`, `v2/docs/tool-schema.md` (collector table); Test `v2/tests/test_reply_parse.py`.

**Produces:** `COLLECTORS = ("system", "errors", "failed_units", "kernel", "disk", "memory", "processes", "network")`. `REPLY_SCHEMA` follows it on its own.

- [ ] **Step 1: Write the failing test.** `test_system_is_a_collector`: `parse_reply('{"step":"observe","why":"Check the clock.","collectors":["system"]}')` returns `Observe("Check the clock.", ("system",))`.
- [ ] **Step 2: Run it.** `cd v2 && python3 -m pytest tests/test_reply_parse.py -q`. Expected: FAIL, `ReplyError: unknown collector: system`.
- [ ] **Step 3: Implement.** Add the name. In the doc, add the row `system` | the Linux name and version, kernel, uptime, clock and broken packages.
- [ ] **Step 4: Run everything.** `cd v2 && python3 -m pytest -q`. Expected: 0 failed (the schema and doc tests follow the new list).
- [ ] **Step 5: STOP. Show the diff and the output; wait for OK.**
- [ ] **Step 6: Commit** `feat(v2): add the system collector to the reply format`

---

### Task 2: A check per program in the shared policy

**Files:** Modify `shared/src/zkzk_shared/domain/command_policy.py`, `shared/src/zkzk_shared/infrastructure/command_gate.py`; Test `shared/tests/test_command_policy.py`, `shared/tests/test_command_gate.py`.

**Produces** (in `zkzk_shared.domain.command_policy`):
- `Check = Callable[[tuple[str, ...], Paths], str | None]`: gets the words after the program and returns a reason to refuse, or `None`.
- `CommandPolicy(..., checks: Mapping[str, Check] = {}, expand: bool = True)`. Frozen like the other fields. `expand=False`: no `~` and no wildcard expansion; the words go to the check and into `argv` unchanged.
- `Paths.real(path: str) -> str`: `path` with every link followed, made absolute against the working folder.
- `LocalPaths.real`: `os.path.realpath`, relative to `cwd`.

The check runs after `option_rules`. Its reason becomes a DANGEROUS verdict. If it raises, the verdict is DANGEROUS with `the check for <program> failed`.

- [ ] **Step 1: Write the failing tests:** `test_a_check_can_refuse`, `test_a_check_gets_the_words` (records what it got), `test_no_expansion_keeps_words` (a `FakePaths` whose `glob` and `home` raise is never called), `test_checks_cannot_be_changed_later`, `test_a_crashing_check_is_dangerous`, `test_local_paths_real_follows_links` (a link in `tmp_path`). `FakePaths` gets `real`.
- [ ] **Step 2: Run them.** `cd shared && python3 -m pytest -q`. Expected: FAIL, `TypeError: ... unexpected keyword argument 'checks'`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** `cd shared && python3 -m pytest -q`, `python3 -m pytest tests -q` (v1). Expected: 0 failed. `test_command_gate.py`'s v1 cases unchanged.
- [ ] **Step 5: STOP. Show the diff and the output; wait for OK.**
- [ ] **Step 6: Commit** `feat(shared): let a command policy check each program's words`

---

### Task 3: v2's rules: the option reader and the file programs

**Files:** Create `v2/src/linux_ai/domain/read_only.py`; Test `v2/tests/test_read_only_files.py`.

**Produces** (in `linux_ai.domain.read_only`):
- `Options`, frozen: `short: str = ""` (letters without a value), `short_valued: str = ""`, `long: frozenset[str]`, `long_valued: frozenset[str]`, `negative: frozenset[str]` (options whose value may be a negative number).
- `class Refused(Exception)`, whose message is the reason.
- `read_options(words: tuple[str, ...], options: Options) -> tuple[tuple[tuple[str, str | None], ...], tuple[str, ...]]`: the options with their values, and the other words.
- `SECRET_PLACES: tuple[str, ...]` (patterns for `fnmatch` on real paths), `is_secret(path: str) -> bool`, `holds_secret(folder: str) -> bool`.
- `V2_POLICY: CommandPolicy` (`expand=False`, empty `writes`), and `classify(command: str, paths: Paths) -> Verdict`.

**How options are read:** `--name` must be in `long` exactly; `--name=value` or `--name value` must be in `long_valued`. A short form of a long option is refused because it is not exact. `-tulnp` is read letter by letter; a letter in `short_valued` takes the rest of the word, or the next word, as its value. A value that starts with `-` is refused unless the option is in `negative` and the value is `-` and digits. `--` is refused.

**Files group:** `cat` `head` `tail` `wc` `grep` `ls` `stat` `file` `find` `du` `namei` `readlink` `realpath` `lsattr` `getfacl` `cmp` `diff`. The exact options come from the Debian 13 manual pages, shown in the diff for review.

The programs that read a file's **contents** (`cat`, `head`, `tail`, `wc`, `grep`, `file`, `cmp`, `diff`, and `openssl x509 -in` in Task 4) send every file name through `paths.real`. They refuse it if it `is_secret`, if it is in `/dev` other than `/dev/null`, or if it is `/proc/kcore` or `/proc/kmsg`. Recursive `grep` and `diff` are refused on a folder for which `holds_secret` is true. The programs that show only names, owners and permissions (`ls`, `stat`, `find`, `du`, `namei`, `readlink`, `realpath`, `lsattr`, `getfacl`) may look at secret places (design §8.3).

- [ ] **Step 1: Write the failing tests.**
  - `test_file_commands_pass`, parametrized; each gives READ_ONLY with `argv` equal to the words: `cat /etc/fstab`, `head -n 20 /var/log/syslog`, `tail -n 50 /var/log/nginx/error.log`, `ls -la /srv/photos`, `stat -c %U /srv/app`, `find /var/log -name '*.gz' -size +10M`, `du -xh --max-depth=1 /var`, `grep -rn server_name /etc/nginx`, `namei -l /srv/a/b`, `lsattr /etc/resolv.conf`, `readlink -f /etc/resolv.conf`, `wc -l /etc/passwd`, `file /usr/bin/ls`, `cmp /etc/a.conf /etc/a.conf.bak`, `diff -u /etc/a.conf /etc/a.conf.bak`, `getfacl /srv`, `realpath /etc/x`, `stat /etc/shadow`, `ls -la /home/sara/.ssh` (names and permissions of secret places may be shown).
  - `test_file_commands_refused`, parametrized; DANGEROUS with a reason: `tail -f /var/log/syslog`, `tail --follow /var/log/syslog`, `file -C`, `file -m magic /bin/ls`, `find / -delete`, `find . -fprint out`, `grep -f /tmp/patterns /etc/fstab`, `ls --colo=never /`, `du --files0-from=list`, `wc --files0-from=list`, `cat -- /etc/fstab`, `cat ~/.bashrc`, `cat /var/log/*.log`, `cat /etc/shadow`, `head /home/sara/.ssh/id_ed25519`, `cat /etc/NetworkManager/system-connections/home.nmconnection`, `cat /proc/1/environ`, `cat /dev/watchdog`, `head -c 100 /dev/sda`, `cat /proc/kcore`, `grep -r root /etc`, `grep -r x /home`, `diff -r /etc /mnt/backup/etc`.
  - `test_secret_places`: one real path per `SECRET_PLACES` line is secret, and its public partner is not (`/etc/ssh/ssh_host_ed25519_key` and `….pub`, `/home/sara/.ssh/id_rsa` and `/home/sara/.ssh/config`).
  - `test_detours_to_secrets` (Review Focus 5): `FakePaths.real` maps `/proc/self/root/etc/shadow`, `/etc/../etc/shadow`, `//etc//shadow` and `/tmp/link` to `/etc/shadow`; each is refused.
  - `test_reading_options`: `-tulnp` is split; `-n20` and `-n 20` give the same value; `--lines=20` and `--lines 20`; `-b -1` passes only where `negative` allows it.
- [ ] **Step 2: Run them.** `cd v2 && python3 -m pytest tests/test_read_only_files.py -q`. Expected: FAIL, `ModuleNotFoundError: No module named 'linux_ai.domain.read_only'`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run everything.** `cd v2 && python3 -m pytest -q`. Expected: 0 failed.
- [ ] **Step 5: STOP. Show the diff, the option lists and the output; wait for OK.**
- [ ] **Step 6: Commit** `feat(v2): add v2's read-only rules: the option reader and file programs`

---

### Task 4: v2's rules: system, services, packages, users, hardware, web

**Files:** Modify `v2/src/linux_ai/domain/read_only.py`; Test `v2/tests/test_read_only_system.py`.

**Programs:** the groups Disks, Processes and memory, Services and logs, This system, Users and login, Packages, Desktop hardware and Web servers in design §8.2. `journalctl` may also take matches such as `_PID=1` and absolute program paths.

- [ ] **Step 1: Write the failing tests.**
  - `test_system_commands_pass`: `df -h`, `lsblk -f`, `findmnt /data`, `swapon --show`, `lsof +L1`, `lsof -i :80`, `lvs`, `ps aux`, `ps -eo pid,user,pcpu,comm --sort=-pcpu`, `pgrep -a nginx`, `free -m`, `uptime`, `systemctl status nginx --no-pager`, `systemctl cat nginx`, `systemctl is-enabled nginx`, `systemctl list-timers --all`, `systemctl --failed`, `journalctl -u nginx -n 30 --no-pager`, `journalctl -xeu nginx`, `journalctl -b -1 -p err`, `journalctl --since "1 hour ago"`, `systemd-analyze blame`, `uname -a`, `hostname -I`, `date +%s`, `timedatectl status`, `id sara`, `sysctl vm.swappiness`, `lsmod`, `modinfo iwlwifi`, `lspci -k`, `getent passwd sara`, `chage -l sara`, `passwd -S sara`, `visudo -c`, `crontab -l -u sara`, `sshd -t`, `dpkg -l nginx`, `dpkg --audit`, `apt-cache policy nginx`, `apt-mark showhold`, `apt-get -s install nginx`, `rfkill list`, `wpctl status`, `pactl list short sinks`, `aplay -l`, `nginx -t`, `apache2ctl configtest`, `openssl x509 -in /etc/ssl/certs/site.pem -noout -dates`.
  - `test_system_commands_refused`: `journalctl --vacuum-size=1M`, `journalctl --vacuum-si=1M`, `journalctl --rotate`, `journalctl --flush`, `journalctl --cursor-file=/tmp/c`, `journalctl -f`, `systemctl restart nginx`, `systemctl start nginx`, `systemctl edit nginx`, `systemctl show-environment`, `systemctl -H host status`, `systemctl --root=/mnt status`, `date -s 2020-01-01`, `date --set=2020-01-01`, `date -f dates.txt`, `hostname evil`, `hostname -F name.txt`, `sysctl -w vm.swappiness=1`, `sysctl vm.swappiness=1`, `sysctl -p`, `sysctl --system`, `swapon /swapfile`, `swapon -a`, `passwd sara`, `passwd -l sara`, `chage -E 0 sara`, `crontab -r`, `crontab -e`, `crontab jobs.txt`, `visudo`, `visudo -f /etc/sudoers.d/x`, `sshd`, `sshd -f /tmp/c -t`, `apt-get install nginx`, `apt-get -s -o Debug::NoLocking=1 install nginx`, `apt-mark hold nginx`, `dpkg -i a.deb`, `dpkg --configure -a`, `nginx`, `nginx -s stop`, `nginx -c /tmp/n.conf -t`, `apache2ctl restart`, `openssl x509 -in a.pem -out b.pem`, `openssl genrsa`, `getent shadow`, `rfkill block all`, `wpctl set-mute @DEFAULT_SINK@ 1`, `pactl set-sink-mute 0 1`, `modprobe iwlwifi`, `blkid`, `dmesg`, `mkdir /x`, `sed -n 1p /etc/fstab`, `awk 1 /etc/fstab`, `sort /etc/fstab`, `man ls`, `env`, `xargs`, `echo hi`.
- [ ] **Step 2: Run them.** Expected: FAIL; the new programs are DANGEROUS (`'df' is not on the read-only list`).
- [ ] **Step 3: Implement**, with each manual page open.
- [ ] **Step 4: Run everything.** Expected: 0 failed.
- [ ] **Step 5: STOP. Show the diff, the option lists and the output; wait for OK.**
- [ ] **Step 6: Commit** `feat(v2): add read-only rules for system, service, package, user, hardware and web programs`

---

### Task 5: Network rules, the rules at scale, and the list for people

**Files:** Modify `v2/src/linux_ai/domain/read_only.py`; Create `v2/docs/read-only-commands.md`; Test `v2/tests/test_read_only_network.py`, `v2/tests/test_read_only_scale.py`, `v2/tests/test_read_only_doc.py`.

**Network rules** (design §8.4): `ip` (only show forms of `address`, `route`, `route get`, `link`, `neigh`, `rule`); `ss` (no `-K`, `-D`, `-F`, `-N`, `-r`); `ping` (`-c` 1 to 5 required, one host); `getent hosts` / `ahosts` (one name); `resolvectl` (`status`, `query`, `dns`, `domain`); `nmcli` (show forms of `general`, `device`, `connection`, `radio`; no `-s`/`--show-secrets`); `nft list ruleset`; `iptables` (`-L`, `-S` and their display options only); `ufw status`; `iw` (`dev`, `dev X link`, `dev X info`, `reg get`). `curl`: one address; scheme `http` or `https`; this machine (`127.0.0.1`, `localhost`, `[::1]`) any path; another host only `/` or no path, with no `?`, `#` or `@`; options only `-s -S -f -I -i -v -k -4 -6`, `-m`/`--max-time`, `--connect-timeout` and `-o /dev/null`.

- [ ] **Step 1: Write the failing tests.**
  - `test_network_pass`: `ip -br a`, `ip route`, `ip route get 1.1.1.1`, `ss -tulnp`, `ping -c 3 192.168.1.1`, `getent hosts example.org`, `resolvectl status`, `nmcli device status`, `nmcli connection show`, `nft list ruleset`, `iptables -L -n -v`, `ufw status verbose`, `curl -sI http://127.0.0.1:8080/app/health`, `curl -s -o /dev/null --max-time 10 https://example.org/`.
  - `test_network_refused`: `ip link set eth0 down`, `ip addr add 10.0.0.2/24 dev eth0`, `ip route del default`, `ip netns exec x ls`, `ip -batch cmds`, `ss -K dst 1.2.3.4`, `ss -D out`, `ping 192.168.1.1` (no `-c`), `ping -c 100 x`, `ping -f x`, `nmcli -s connection show home`, `nmcli radio wifi off`, `nmcli connection up home`, `nft flush ruleset`, `iptables -F`, `iptables -Z`, `ufw disable`, `curl https://example.org/page`, `curl https://example.org/?q=x`, `curl https://user@example.org/`, `curl -L https://example.org/`, `curl -d x https://example.org/`, `curl -o /tmp/x http://127.0.0.1/`, `curl -K cfg http://127.0.0.1/`, `curl example.org`.
  - `test_options_at_scale`: seed `20261223`; for every program, 500 random option words (random letters, cut-off long names, and the known bad words above) added to a passing command. Whatever is READ_ONLY uses only words that the program's rules list.
  - `test_catalog_fixes_are_not_read_only`: every `fix` line of every case of the 22 recipes (`data_engine.catalog.cases`) is not READ_ONLY under `V2_POLICY`.
  - `test_doc_lists_every_program`: every program in `V2_POLICY.read_only` appears as `` `name` `` in `read-only-commands.md`, and the doc names no program that the policy lacks.
- [ ] **Step 2: Run them.** Expected: FAIL (network programs not on the list; doc missing).
- [ ] **Step 3: Implement**, and write the doc: what may run without asking, by group, what is never read-only and why, and the secret places.
- [ ] **Step 4: Run everything.** Expected: 0 failed.
- [ ] **Step 5: STOP. Show the diff and the output; wait for OK.**
- [ ] **Step 6: Commit** `feat(v2): add network rules and the read-only command list for people`

---

### Task 6: Shortening

**Files:** Create `v2/src/linux_ai/domain/shorten.py`; Test `v2/tests/test_shorten.py`.

**Produces:** `FIRST_LOOK_CHARS = 1_600` (2,000 since Task 9), `STEP_CHARS = 1_000`; `Kind` (`LOG`, `TABLE`, `EXACT`); `kind_of(argv: tuple[str, ...]) -> Kind`; `safe(text: str) -> str`; `group_repeats(text: str) -> str`; `squeeze(text: str) -> str`; `cut(text: str, limit: int) -> str`; `shares(limit: int, sizes: Sequence[int]) -> tuple[int, ...]`; `shorten(text: str, kind: Kind, limit: int) -> str` (safe, then by kind, then cut).

- [ ] **Step 1: Write the failing tests.**
  - `safe`: `"\x1b[31mred"` → `"\\x1b[31mred"`; `"\u202e"` → `"\\u202e"`; newlines and tabs stay; Arabic letters stay.
  - `group_repeats`: `Dec 17 10:00:01 app[12]: retry 1` … `Dec 17 10:52:10 app[12]: retry 31` give one line ending `(31 times, last 10:52:10)`; lines without a time end `(31 times)`; groups keep the order of their first line; a line seen once is unchanged.
  - `squeeze`: `"  PID USER   %CPU"` → `"PID USER %CPU"`.
  - `cut`: the result is never longer than `limit`; text within the limit is unchanged; the first and last lines survive with `… (cut 120 lines here)` between; one 1 MB line is cut inside, ending in `… (cut N characters here)` (Review Focus 2); `limit` below 60 raises `ValueError`.
  - `shares`: `shares(1600, [20, 20, 900, 900]) == (20, 20, 780, 780)`; `sum(shares(10, [5, 5, 5])) == 10`; sizes within the limit come back unchanged.
  - `kind_of`: `journalctl …` and `tail … /var/log/x` → LOG; `df`, `free`, `ps`, `ss`, `ip`, `lsblk`, `findmnt`, `top`, `swapon`, `lsof`, `lvs`, `systemctl list-units` → TABLE; `cat /etc/nginx/nginx.conf` → EXACT.
  - `test_rare_error_survives`: 10,000 repeated lines plus one different line, shortened as LOG to 1,000 characters, still contain the different line.
- [ ] **Step 2: Run them.** Expected: FAIL, `ModuleNotFoundError`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run everything.** Expected: 0 failed.
- [ ] **Step 5: STOP. Show the diff and the output; wait for OK.**
- [ ] **Step 6: Commit** `feat(v2): shorten command output: safe text, grouped repeats, both ends, fair shares`

---

### Task 7: Running one command

**Files:** Create `v2/src/linux_ai/domain/ran.py`, `v2/src/linux_ai/application/ports.py`, `v2/src/linux_ai/infrastructure/shell.py`; Test `v2/tests/test_shell.py`.

**Produces:**
- `domain.ran`: `Ran`, frozen: `exit_code: int | None`, `output: str`, `note: str | None = None`. It lives in `domain/` because the collectors (Task 8) read it, and `domain/` never imports `application/`.
- `application.ports`: `Shell(Protocol)`: `run(self, argv: tuple[str, ...]) -> Ran`.
- `infrastructure.shell`: `FIXED_PATH = "/usr/sbin:/usr/bin:/sbin:/bin"`; `clean_env(environ: Mapping[str, str]) -> dict[str, str]`; `LocalShell(timeout: float = 10.0, max_bytes: int = 200_000)` with `run`.

`clean_env` sets `PATH`, `LC_ALL` and `LANG` (`C.UTF-8`), `HOME=/nonexistent`, `TERM=dumb`, `NO_COLOR=1`, `SYSTEMD_COLORS=0`, `SYSTEMD_PAGER=cat`, `PAGER=cat`. It passes on only `USER`, `LOGNAME`, `XDG_RUNTIME_DIR`, `DBUS_SESSION_BUS_ADDRESS` and the proxy variables (`http_proxy`, `https_proxy`, `no_proxy`, `all_proxy`, and the same in capitals). The program is found with `shutil.which(argv[0], path=FIXED_PATH)`. Output and errors are read together, as UTF-8 with replacement. The process gets its own group, which is killed on a limit. Notes: `not installed`, `no answer after 10 seconds`, `stopped after 200,000 bytes`; each has `exit_code=None`.

`LocalShell` runs whatever it is given. Only `application/observe.py` calls it, always with words the policy accepted.

- [ ] **Step 1: Write the failing tests:** `true` → 0 and `false` → 1; a missing program → `not installed`; `sleep 30` with `timeout=0.5` returns in under 5 s with the note; `sh -c 'sleep 30 & echo started'` with `timeout=1` returns in under 5 s (Review Focus 3); `yes` with `max_bytes=1000` → the note, and output of at most 1,000 bytes; `printf '\377\376'` → replacement characters (Review Focus 1); `cat` with no file returns at once with no output; `env` shows only the allowed names; a fake `cat` placed first in the test's own `PATH` is not used; `pwd` prints `/`.
- [ ] **Step 2: Run them.** Expected: FAIL, `ModuleNotFoundError`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run everything.** Expected: 0 failed; the architecture tests still pass.
- [ ] **Step 5: STOP. Show the diff and the output; wait for OK.**
- [ ] **Step 6: Commit** `feat(v2): run one read-only command: no shell, fixed path, time and size limits`

---

### Task 8: The collectors

**Files:** Create `v2/src/linux_ai/domain/collectors.py`; Test `v2/tests/test_collectors.py`.

**Produces:** `Collector`, frozen: `name: str`, `commands: tuple[tuple[str, ...], ...]`, `kind: Kind`, `show: Callable[[tuple[Ran, ...]], str]`. `COLLECTOR_SPECS: Mapping[str, Collector]`, in `COLLECTORS` order. `show` gives the content without the name, or `none`.

**Commands:** as in design §6, except `df -hl -x squashfs -x efivarfs` and `df -il -x squashfs -x efivarfs` (call 2).

**Filters:**
- `system`: the `PRETTY_NAME=` line, the kernel, uptime and the three `timedatectl` lines; `dpkg --audit` output only if not empty; nothing for `dpkg` when it is not installed.
- `errors`: journal lines without ` kernel: `. `-- No entries --` becomes `none`.
- `failed_units`, `kernel`: rows as they are; empty becomes `none`.
- Both journal collectors: a `Hint:` line or `insufficient permissions` becomes the first line, `(some messages are hidden: run as root to see all)` (Review Focus 4).
- `disk`: header; the `/` row; rows at 80% or more in either `df`; `read-only: <target> <source> <type>` for `/dev/…` filesystems mounted `ro`, except `iso9660` and `udf`; `(N more filesystems, all below 80%)`.
- `memory`: all lines.
- `processes`: the second `top` measurement: its `top -` line, then `PID USER %CPU %MEM COMMAND` for the 4 highest by CPU and the 3 highest by memory, without repeats.
- `network`: `ip -brief address` without `lo` and names starting `docker`, `br-`, `veth`, `virbr` or `vnet`, plus `(N virtual interfaces not shown)`; the default route or `no default route`; `nameserver` and `search` lines, or the error when the file is missing.
- A command that fails: `<program>: exit N` and its output. A note: `<program>: not installed`.

- [ ] **Step 1: Write the failing tests:** each collector with a made-up healthy sample and a broken one, such as `/` at 99%, a crash-looping service, a missing `resolv.conf`, swap 0, a runaway process in the second `top` measurement only, and a journal hint; `test_names_match_reply_format` (keys equal `COLLECTORS`); `test_every_collector_command_is_read_only` (each command's words, joined, are READ_ONLY under `V2_POLICY`).
- [ ] **Step 2: Run them.** Expected: FAIL, `ModuleNotFoundError`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run everything.** Expected: 0 failed.
- [ ] **Step 5: STOP. Show the diff and the output; wait for OK.**
- [ ] **Step 6: Commit** `feat(v2): add the eight collectors and their filters`

---

### Task 9: `linux-ai observe` and `linux-ai check`

**Files:** Create `v2/src/linux_ai/application/observe.py`; Modify `v2/src/linux_ai/interfaces/cli/main.py`, `v2/docs/tool-schema.md` (collector commands, the limits, the new cut marker); Test `v2/tests/test_observe.py`, `v2/tests/test_cli.py`.

**Produces:**
- `look(shell: Shell, names: Sequence[str], limit: int = STEP_CHARS) -> str` and `first_look(shell: Shell) -> str` (all collectors, `FIRST_LOOK_CHARS`).
- `command_blocks(shell: Shell, commands: Sequence[tuple[str, tuple[str, ...]]], limit: int = STEP_CHARS) -> str`: each item is the command as typed and its checked words. Used by the loop in Phase 5.
- Blocks: a one-line collector is `name: content`; otherwise `name` on its own line, then the content. A command is `$ <as typed>`, `exit N`, then the output, or the note in place of `exit N`. Blocks are separated by one empty line. The whole text, names included, is never longer than `limit`: blocks get `shares` of it.
- `main(argv: list[str] | None = None, shell: Shell | None = None) -> int`. `linux-ai observe [NAME ...]` prints the first look, or the named collectors, and writes `(N of LIMIT characters)` to stderr. `linux-ai check COMMAND` prints the tier, the reason and, if read-only, the exact words. It runs nothing.

- [ ] **Step 1: Write the failing tests:** the first look on a fake shell is at most 2,000 characters and names all 8 collectors; one collector with 50,000 characters doesn't push the others out; `command_blocks` shows a note and an exit code; `main(["observe"], shell=fake)` prints it and the size line; `main(["observe", "gpu"])` exits 2; `check "journalctl --vacuum-si=1M"` prints `dangerous` and names the option; `check "df -h"` prints `read_only` and `df -h`; `check` never calls the shell.
- [ ] **Step 2: Run them.** Expected: FAIL, `ModuleNotFoundError: No module named 'linux_ai.application.observe'`.
- [ ] **Step 3: Implement**, and update the reply format doc.
- [ ] **Step 4: Run everything.** Expected: 0 failed.
- [ ] **Step 5: Run on the dev machine.** `cd v2 && PYTHONPATH=src:../shared/src python3 -m linux_ai observe`. Expected: 8 blocks, and a size line of at most 2,000. Only the sizes go into the chat; the text stays in Zkaria's terminal.
- [ ] **Step 6: STOP. Show the diff and the output; wait for OK.**
- [ ] **Step 7: Commit** `feat(v2): add linux-ai observe and linux-ai check`

---

### Task 10: The VM check

**Files:** Create `scripts/vm-check.sh`, `scripts/vm-check-inside.py`.

**What it does:** It stops if less than 5 GB is free, or if the image is missing; in that case it prints the download commands below. It checks the image against `SHA512SUMS` and creates a throwaway overlay file on top of it. It builds two CD images with `genisoimage`: the cloud-init seed (`meta-data`, `user-data`) and our code (`v2/src`, `shared/src`). It starts `qemu-system-x86_64 -enable-kvm -m 2048 -smp 2` without a window, with a closed-off network card (`-nic user,restrict=on`) and a 600-second limit.

Inside the VM, cloud-init runs `python3 -m linux_ai observe` three times: as root, as the default user `debian`, and as a plain user without the group `adm`. It also runs `linux-ai check` on 5 commands, writes the results to the serial console between `=== LINUX-AI VM CHECK START` and `=== LINUX-AI VM CHECK END`, and powers off. The script prints that part, deletes the overlay, and exits 0 only if every run shows 8 collectors within 2,000 characters.

- [ ] **Step 1: Write the script.** Check it with `bash -n scripts/vm-check.sh`, and with `shellcheck` if installed.
- [ ] **Step 2: Run it without the image.** Expected: it stops and prints the download commands.
- [ ] **Step 3: STOP. Ask Zkaria before downloading 417 MB.** After his OK:
  ```bash
  mkdir -p ~/.cache/linux-ai && cd ~/.cache/linux-ai
  curl -fL -C - -O https://cloud.debian.org/images/cloud/trixie/latest/debian-13-generic-amd64.qcow2
  curl -fL -O https://cloud.debian.org/images/cloud/trixie/latest/SHA512SUMS
  sha512sum --ignore-missing -c SHA512SUMS
  ```
  Expected: `debian-13-generic-amd64.qcow2: OK`.
- [ ] **Step 4: Run it.** `scripts/vm-check.sh`. Expected: both runs printed, `VM check passed`, no overlay left, under 5 minutes. Fix anything that differs on Debian 13 in the task that owns it, with a test.
- [ ] **Step 5: STOP. Show the diff and the output; wait for OK.**
- [ ] **Step 6: Commit** `feat(v2): add scripts/vm-check.sh, the Debian 13 VM check`

---

### Task 11: Phase 3 wrap-up

**Files:** Modify `CLAUDE.md` §4 (`dmesg` → `journalctl -k`) and §6 (`max_seq_length=4096`; on out-of-memory, `2048` or `r=8`), `plan/2026-12-07-linux-ai-v2-design.md` §8 (Phase 4's VM tool is decided: QEMU), `plan/CHECKLIST.md`, `plan/diagrams/04-roadmap.svg` (Phase 3 done, Phase 4 now), `v2/README.md` (`observe`, `check`).

New checklist boxes:
- **Phase 5:** which commands are plain writes; what the loop does when a session is full.
- **Phase 7:** a read-only sandbox as a second layer.
- **Phase 9:** the shared policy expands quoted wildcards and `~`, unlike bash. Fixing it changes `V1_POLICY`'s results, so it needs Zkaria's OK.

- [ ] **Step 1: Update the files.** Run `scripts/check.sh`. Expected: every check passes.
- [ ] **Step 2: Final review** of the whole branch against the design and this plan's Review Focus, by Claude (no subagent, Zkaria's rule). Findings go to Zkaria.
- [ ] **Step 3: STOP. Show the diff, the review and the output; wait for OK.**
- [ ] **Step 4: Commit** `docs(plan): mark Phase 3 done`. Push and open the pull request only when Zkaria says so.
