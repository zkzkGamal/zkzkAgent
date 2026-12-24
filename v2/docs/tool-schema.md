# The reply format

Linux AI's model answers every turn with **one JSON object and nothing else**. The object names one step, says why, and gives the action. This page describes that format for anyone who reads or writes replies: people building the training data, fine-tuning the model, or contributing code.

**What exists today:** the format, the JSON schema, the two checks and the collectors are in the code. The runtime that asks the model, runs fixes and takes snapshots is built in later phases; this page describes what it will do.

## The steps

| Step | What it does | Fields, in order |
|---|---|---|
| `observe` | Asks the runtime to look at parts of the system again | `step`, `why`, `collectors` |
| `hypothesize` | Lists likely causes, most likely first | `step`, `why`, `causes` |
| `probe` | Runs commands that only read, to test a cause | `step`, `why`, `cmds` |
| `fix` | Runs one command that changes something | `step`, `why`, `cmd` |
| `verify` | Runs commands that only read, to see if the fix worked | `step`, `why`, `cmds` |
| `rollback` | Undoes the last fix | `step`, `why` |
| `ask` | Asks the user one question | `step`, `why`, `question` |
| `done` | Ends the session and explains what happened | `step`, `fixed`, `summary` |

The runtime does three things without being asked:

- **First look:** it runs every collector before the model's first turn.
- **Snapshots:** it takes one before any command that changes the system. The model never asks for one.
- **Rollback:** it undoes the fix when the verify step fails. The model can also ask for this with `rollback`.

## The fields

Every field of a step is required, and no other field is allowed.

| Field | Type | Limit |
|---|---|---|
| `why` | text: one sentence in English, shown to the user before the step runs | 200 characters |
| `collectors` | list of names from [the collectors](#the-collectors) | 1 to 3 items |
| `causes` | list of texts | 1 to 3 items, 150 characters each |
| `cmds` | list of commands that only read | 1 to 3 items, 300 characters each |
| `cmd` | one command that changes something | 300 characters |
| `question` | text | 200 characters |
| `fixed` | `true` or `false` | |
| `summary` | text: what was wrong, what fixed it, and what the user can learn from it | 800 characters |

Three more rules apply:

- **No text is empty** or only spaces.
- **No hidden or control characters**, so no line breaks or tabs either. What the user reads before saying yes must be exactly what runs. Visible characters from any script are fine, such as a file name in Arabic.
- **No repeated items** in a list.

## Good replies

One reply per step, from a session where nginx would not start. Some turns are left out.

```json
{"step": "observe", "why": "nginx is down, so I want the latest errors and failed services.", "collectors": ["errors", "failed_units"]}
{"step": "hypothesize", "why": "nginx failed right at startup, which fits these two causes.", "causes": ["a syntax error in the nginx config", "another program is using port 80"]}
{"step": "probe", "why": "The status shows the last error, and nginx can test its own config.", "cmds": ["systemctl status nginx --no-pager", "nginx -t"]}
{"step": "ask", "why": "Line 12 of the site config is broken, so a recent edit is likely.", "question": "Did you edit /etc/nginx/sites-enabled/app before this started?"}
{"step": "fix", "why": "Line 12 is missing a ';' at the end, so nginx refuses to start.", "cmd": "sed -i '12s/$/;/' /etc/nginx/sites-enabled/app"}
{"step": "rollback", "why": "The config test now fails on line 12 itself, so my edit was wrong."}
{"step": "verify", "why": "The config must pass its test and nginx must be running.", "cmds": ["nginx -t", "systemctl is-active nginx"]}
{"step": "done", "fixed": true, "summary": "nginx was down because line 12 of its site config had no ';' at the end. I added it, the config test passed, and nginx is running again. Next time, run `nginx -t` after you edit an nginx config: it names the broken line."}
```

## Bad replies

**A write mixed in with reads.** Nothing in the list runs, not even the first command. The error is `cmds[1] is not read-only: writes must be alone`.

```json bad
{"step": "probe", "why": "Check nginx, then restart it.", "cmds": ["systemctl status nginx", "systemctl restart nginx"]}
```

**A field that doesn't belong.** The model can't rate its own command as safe. The error is `unexpected field: tier`.

```json bad
{"step": "fix", "why": "Restart nginx with the new config.", "cmd": "systemctl restart nginx", "tier": "read_only"}
```

**A hidden character.** `\u202e` makes the text after it display backwards, so the user would approve something other than what runs. The error is `cmd contains a hidden or control character`.

```json bad
{"step": "fix", "why": "Delete the old log file.", "cmd": "rm /var/log/app\u202egol.old"}
```

**No `why`.** Every step explains itself, except `done`, whose `summary` is the explanation. The error is `missing field: why`.

```json bad
{"step": "probe", "cmds": ["df -h"]}
```

## The collectors

A collector is a fixed look at one part of the system. It takes no arguments. For anything more specific, such as one service's log, use `probe`.

| Name | Looks at |
|---|---|
| `system` | the Linux name and version, kernel, uptime, clock and broken packages |
| `errors` | errors in the system log since the last boot |
| `failed_units` | systemd units that failed |
| `kernel` | recent kernel warnings and errors |
| `disk` | free space and inodes on each filesystem |
| `memory` | RAM and swap |
| `processes` | the processes using the most CPU and memory |
| `network` | addresses, routes and DNS |

These commands are behind them. All of them only read, and none of them uses the network.

| Name | Commands | What is kept |
|---|---|---|
| `system` | `cat /etc/os-release`<br>`uname -sr`<br>`uptime -p`<br>`timedatectl show -p Timezone -p NTPSynchronized -p TimeUSec`<br>`dpkg --audit` | The name line of the first, and all of the others. `dpkg` only where it is installed |
| `errors` | `journalctl -b -p err -n 500 -o short --no-hostname --no-pager _TRANSPORT=audit _TRANSPORT=driver _TRANSPORT=syslog _TRANSPORT=journal _TRANSPORT=stdout` | All lines. The kernel is left out, because it has its own collector |
| `failed_units` | `systemctl list-units --state=failed,auto-restart --plain --no-legend --no-pager` | All rows. `auto-restart` is a service that crashes again and again |
| `kernel` | `journalctl -k -b -p warning -n 500 -o short --no-hostname --no-pager` | All lines |
| `disk` | `df -hl -x squashfs -x erofs -x iso9660 -x udf -x efivarfs`<br>`df -il -x squashfs -x erofs -x iso9660 -x udf -x efivarfs`<br>`findmnt -rn -o TARGET,SOURCE,FSTYPE,OPTIONS`<br>`grep -rs [1-9] /sys/fs/ext4 --include=errors_count` | The row of `/`, filesystems that are 80% full or more, disks mounted read-only, and disks where ext4 counted errors. After an error ext4 may stop all writing, and since Linux 6.12 the mount options don't show that. CDs and other images are left out: they are always full |
| `memory` | `free -m` | All lines |
| `processes` | `top -b -n 2 -d 1 -w 200` | From the second measurement: the load, the 4 programs using the most CPU and the 3 using the most memory |
| `network` | `ip -brief address`<br>`ip route show default`<br>`cat /etc/resolv.conf` | Real interfaces, the default route, and the DNS servers |

A healthy part takes one short line, such as `errors: none`. Something that could not be seen is always named, such as `free: not installed`, so it never looks healthy.

To see what the model would see on your machine, run `linux-ai observe`, or `linux-ai observe disk errors` for some parts only. Without installing anything, from the `v2` folder:

```bash
PYTHONPATH=src:../shared/src python3 -m linux_ai observe
```

## What the model gets back

Before its first turn, the model gets the **first look**: a block for every collector. This one is from a healthy, made-up machine:

```first look
system
PRETTY_NAME="Debian GNU/Linux 13 (trixie)"
Linux 6.12.48+deb13-amd64
up 3 hours, 12 minutes
Timezone=Africa/Cairo
NTPSynchronized=yes
TimeUSec=Thu 2026-12-17 10:00:00 EET

errors: none

failed_units: none

kernel: none

disk
Filesystem Size Used Avail Use% Mounted on
/dev/vda1 20G 4.2G 15G 23% /
(2 more filesystems, all below 80%)

memory
total used free shared buff/cache available
Mem: 7941 1200 5100 12 1641 6500
Swap: 2047 0 2047

processes
top - 10:00:01 up 3:12, 1 user, load average: 0.10, 0.08, 0.05
PID USER %CPU %MEM COMMAND
900 sara 1.0 2.5 firefox-esr
700 root 0.0 1.1 Xorg
1 root 0.0 0.2 systemd

network
enp1s0 UP 192.168.1.20/24 fe80::1/64
default via 192.168.1.1 dev enp1s0 proto dhcp metric 100
search home.example
nameserver 192.168.1.1
```

After a step runs, the runtime sends one message with a block for each command: the command, its exit code, and its output. An empty line separates the blocks.

```
$ nginx -t
exit 1
nginx: [emerg] unexpected "}" in /etc/nginx/sites-enabled/app:13

$ journalctl -u app
exit 0
Dec 17 10:22:10 app[922]: retry 22 (31 times, last 10:52:10)
```

- A command that did not finish has the reason in place of its exit code: `not installed`, `could not be started`, `no answer after 10 seconds`, or `stopped after 10 seconds: the end may be missing`.
- `wpctl` and `pactl` would start a stopped sound service, so they don't run then. The model reads `not run: the sound service is not running for this user, and this command would start it`.
- If a command writes more than 200,000 bytes, its start and its end are kept, with a marker between them: `… (cut 3,170 bytes here)`.
- After `ask`, the model gets the user's answer.
- If the user refuses a command, the model gets `The user declined: <cmd>`.

Text costs time: we estimate that a weak CPU reads about 60 characters a second. So output is shortened, in this order:

1. **Made safe to show.** Control and hidden characters become visible escapes such as `\x1b`.
2. **Shortened by kind.** In logs, lines that differ only in their numbers become one line with a count, and it names up to three other devices, addresses or services: `… (12 times, last 10:52:10, also sda2, sda3)`. Long names and names with an id or a date in them are only counted: `also sda2 and 1 more`. A stack trace of the kernel becomes `(stack trace, 27 lines not shown)`. In tables, the spaces that align the columns go. Files such as settings stay exactly as they are.
3. **Cut to the limit.** The start and the end stay, with a marker between them: `… (cut 120 lines here)`.

| What | Limit |
|---|---|
| The first look, all collectors together | 2,000 characters |
| Everything one step shows | 1,000 characters |

The blocks share the limit: what a short block doesn't need goes to the long ones. If something important was cut, the model can ask for one collector alone, or use a more exact command.

## How a reply is checked

1. **Shape:** `parse_reply` checks the JSON, the fields, the limits and the characters, and returns one typed object per step. It knows nothing about what a command does.
2. **Safety tier:** `check_tiers` asks the command policy about each command. Every command in a `probe` or `verify` must be read-only, and the command in a `fix` must not be. The tier always comes from the policy, never from the model.

A bad reply raises `ReplyError`, with one short sentence saying what is wrong. The runtime sends that sentence back and the model gets **one more try**. If the second reply is also bad, the session stops and the user is told. Every bad reply is logged.

A reply that passes both checks runs according to its tier:

| Tier | What happens |
|---|---|
| Read-only | runs automatically |
| Writes | snapshot first; asks the user if it is risky |
| Dangerous | snapshot first; never runs without the user's explicit yes |

## Sending the schema to llama-server

`REPLY_SCHEMA` makes llama-server produce only JSON of the right shape. It goes in the body of a request to `/v1/chat/completions`:

```python
"response_format": {"type": "json_schema", "json_schema": {"schema": REPLY_SCHEMA}}
```

Keep three things in mind:

- **The schema is not added to the prompt.** The prompt, or the fine-tuning, has to teach the model the format.
- **llama-server silently skips schema keywords it doesn't support.** Use only the ones in the allow-list in `test_reply_schema.py`.
- **The schema can't check everything.** Repeated items, hidden characters, texts of only spaces and safety tiers are caught by the two checks above, so always run both.

## Where it lives

| File | What it holds |
|---|---|
| [`reply.py`](../src/linux_ai/domain/reply.py) | the steps, the limits, the collector names and `parse_reply` |
| [`reply_schema.py`](../src/linux_ai/domain/reply_schema.py) | `REPLY_SCHEMA` |
| [`tiers.py`](../src/linux_ai/domain/tiers.py) | `check_tiers` |
| [`collectors.py`](../src/linux_ai/domain/collectors.py) | the commands of each collector, and which lines are kept |
| [`shorten.py`](../src/linux_ai/domain/shorten.py) | the limits, and how text is shortened |
| [`observe.py`](../src/linux_ai/application/observe.py) | the blocks the model gets |
| [`test_tool_schema_doc.py`](../tests/test_tool_schema_doc.py) | runs every example on this page through both checks |

Which commands count as read-only is listed in [read-only-commands.md](read-only-commands.md). The reasons behind these choices are in the [Phase 1 design](../../plan/2026-12-07-phase-1-tool-schema-design.md) and the [Phase 3 design](../../plan/2026-12-17-phase-3-observe-tools-design.md).
