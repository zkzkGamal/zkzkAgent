# The reply format

Linux AI's model answers every turn with **one JSON object and nothing else**. The object names one step, says why, and gives the action. This page describes that format for anyone who reads or writes replies: people building the training data, fine-tuning the model, or contributing code.

**What exists today:** the format, the JSON schema and the two checks are in the code. The runtime that runs the commands and takes snapshots is built in later phases; this page describes what it will do.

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
| `errors` | errors in the system log since the last boot |
| `failed_units` | systemd units that failed |
| `kernel` | recent kernel warnings and errors |
| `disk` | free space and inodes on each filesystem |
| `memory` | RAM and swap |
| `processes` | the processes using the most CPU and memory |
| `network` | addresses, routes and DNS |

Phase 3 decides the exact commands behind each one.

## What the model gets back

After a step runs, the runtime sends one message with a block for each command: the command, its exit code, and its output. Long output is cut, with a marker.

```
$ nginx -t
exit 1
nginx: [emerg] unexpected "}" in /etc/nginx/sites-enabled/app:13
… (output cut at N characters)
```

- A collector's block starts with its name instead of `$ command`.
- After `ask`, the model gets the user's answer.
- If the user refuses a command, the model gets `The user declined: <cmd>`.

Phase 3 sets N, the output limit.

## How a reply is checked

1. **Shape:** `parse_reply` checks the JSON, the fields, the limits and the characters, and returns one typed object per step. It knows nothing about what a command does.
2. **Safety tier:** `check_tiers` asks the command policy about each command. Every command in a `probe` or `verify` must be read-only, and the command in a `fix` must not be. The tier always comes from the policy, never from the model.

A bad reply raises `ReplyError`, with one short sentence saying what is wrong. The runtime sends that sentence back and the model gets **one more try**. If the second reply is also bad, the session stops and the user is told. Every bad reply is logged.

There is one known gap: extremely nested JSON (about a thousand levels on Python 3.10) raises Python's `RecursionError` instead of `ReplyError`. Code that checks replies made without the schema should expect both.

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
| [`test_tool_schema_doc.py`](../tests/test_tool_schema_doc.py) | runs every example on this page through both checks |

The reasons behind these choices are in the [Phase 1 design](../../plan/2026-12-07-phase-1-tool-schema-design.md).
