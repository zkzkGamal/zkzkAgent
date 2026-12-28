# The fault catalog

The catalog is a list of 100 ways a Linux machine can go wrong, with a recipe for each: how to break a machine, how to see the problem, how to fix it, and how to prove that it's fixed. The recipes produce Linux AI's training data and its benchmark. This page is for people who write or review them.

> **Warning:** these recipes break machines on purpose. Never run one on a computer you use. They are meant only for throwaway virtual machines.

**What exists today:** the list of 100 types, the first 65 recipes, and [the lab](lab.md), a tool that runs recipes in throwaway virtual machines (VMs). 62 of them are tested there. The 3 newest, about time and scheduled jobs, still wait for their final test. The other 35 recipes are written later in Phase 4.

## What the recipes are for

The model never sees a recipe, because a recipe contains the answer.

1. A script follows the recipe inside a fresh VM, so something really breaks.
2. The whole repair is recorded as a conversation, with the real output of every command.
3. The model learns from those conversations, or is tested on the same kind of broken VM.

## The 100 types

| Category | Id | Types | Benchmark only | Examples |
|---|---|---|---|---|
| Disk and mounts | `disk` | 12 | 4 | a log fills the disk, a bad `fstab` line |
| Network and DNS | `network` | 12 | 4 | a DNS server that doesn't answer, a missing route |
| Desktop hardware, simulated | `hardware` | 12 | 3 | a wrong Wi-Fi password, muted sound |
| Packages | `packages` | 11 | 3 | an interrupted install, a missing signing key |
| Services | `services` | 11 | 3 | a crash loop, a port already in use |
| Permissions, users, login | `access` | 11 | 3 | a wrong owner, a broken `sudo` rule |
| Startup | `startup` | 7 | 2 | a service that isn't enabled |
| Web servers | `web` | 7 | 2 | a missing `;`, an expired certificate |
| Memory and CPU | `resources` | 7 | 2 | a stuck program, unused swap |
| SSH | `ssh` | 5 | 2 | a key that everyone can read |
| Time and scheduled jobs | `time` | 5 | 2 | a wrong clock, a job that never runs |
| **Total** | | **100** | **30** | |

The full list is in [`catalog.json`](../data_engine/catalog.json). Each entry has a `status`: `planned` (only listed), `written` (has a recipe) or `tested` (the recipe worked in a VM).

## A recipe

Each recipe is one JSON file, `v2/data_engine/faults/<id>.json`. This one removes the "executable" mark from a script:

```json
{
  "id": "access-script-not-executable",
  "report": [
    "When I run {{folder}}/{{script}} I get 'Permission denied', even as root.",
    "My {{script}} script stopped working after I copied it from a USB stick."
  ],
  "vm": "base",
  "packages": ["util-linux"],
  "restart": [],
  "setup": [
    "mkdir -p {{folder}}",
    "printf '#!/bin/sh\\necho \"{{word}} done\"\\n' > {{folder}}/{{script}}",
    "chmod 755 {{folder}}/{{script}}"
  ],
  "inject": [
    "chmod 644 {{folder}}/{{script}}"
  ],
  "symptom": [
    "! {{folder}}/{{script}}"
  ],
  "fix": [
    "chmod +x {{folder}}/{{script}}"
  ],
  "check": [
    "{{folder}}/{{script}} | grep -qx '{{word}} done'",
    "runuser -u nobody -- {{folder}}/{{script}} | grep -qx '{{word}} done'"
  ],
  "keep": [
    "test -z \"$(find {{folder}}/{{script}} -perm /022)\"",
    "grep -q '{{word}} done' {{folder}}/{{script}}"
  ],
  "variants": [
    {"folder": "/usr/local/bin", "script": "backup.sh", "word": "backup"},
    {"folder": "/opt/scripts", "script": "send-report", "word": "report"},
    {"folder": "/srv/jobs", "script": "cleanup-photos.sh", "word": "cleanup"}
  ]
}
```

| Field | What it holds |
|---|---|
| `id` | the same id as in the list and in the file name |
| `report` | 1 to 3 ways a user might describe the problem |
| `vm` | `base` (no desktop) or `desktop` (Xfce, sound and NetworkManager) |
| `packages` | Debian packages installed before the recipe starts |
| `restart` | after which parts the VM is really restarted: any of `setup`, `inject` and `fix`, or none |
| `setup` | commands that build a healthy starting state |
| `inject` | commands that break it |
| `symptom` | tests that pass only while the problem is there |
| `fix` | one known way to fix it |
| `check` | tests that pass only when the problem is gone |
| `keep` | tests that must pass the whole time: what a fix must not break |
| `variants` | the values for the slots |

Each line runs as root in its own `bash -c`, in order. A list of tests passes when every line in it exits with 0.

**Slots and variants.** `{{folder}}` is a slot, and each row of `variants` gives every slot a value. One recipe therefore makes several cases with different names, paths and ports, so the model can't learn the words by heart. Values may contain only letters, digits and `. _ / @ : -`, and can't start with `-`.

**Restarts.** `"restart": ["setup", "fix"]` proves that a repair lasts: the machine is restarted after the setup, and once more after the fix. The repaired machine is tested before and after that restart, because the restart alone may cure the fault. Use it when the user would expect the repair to survive a restart, such as a mount or a service. `fix` needs `setup` too, because a healthy machine that doesn't survive a restart would look like a bad fix. Add `inject` only if the problem shows after a restart, and never if it would stop the machine from starting. Leave the list empty if the scene itself can't survive a restart, such as a pretend network.

**How many variants.** A type used for training has 9: eight to train on, and the last one for the second score below. A benchmark type has 3 or 4.

## How to write a good recipe

- **Test what the user notices.** "The page loads" is a good check. "Our own fix was typed" is a bad one, because other fixes work too.
- **Don't accept half a fix.** If a service must also start after a restart, check that too.
- **Use `keep` against careless fixes.** Ask what someone in a hurry would do, such as `chmod 777`, deleting data or running a service as root, and add a test that catches it. Then try it the other way round: a different but good repair must still pass.
- **Protect what isn't the user's.** A pretend router runs on the same machine, so the AI could stop it or change it instead of the laptop. Add a `keep` test that it still runs, and delete its settings file once it has started.
- **Put facts only the user knows in `report`.** Nobody can guess a Wi-Fi password, so every report must include it.
- **Work without internet.** Build small packages or pretend servers inside the VM.
- **Never lock out root.** The AI runs on the machine it repairs, so the machine must stay up with a working root shell.
- **Wait for something, not for a number of seconds.** `timeout 60 sh -c 'until …; do sleep 1; done'` is better than `sleep 60`.
- **Ask more than once.** A service needs a moment after its start, and nginx answers in the old way for a moment after a reload. Test a page with `curl -sf --retry 5 --retry-delay 1 --retry-connrefused`, also in `symptom`. A Wi-Fi card needs 5 to 9 seconds to connect again, so ask with `timeout 30 sh -c 'until ping …; do sleep 2; done'`. Four of our first recipes failed because they asked too early.
- **A machine may show that it is a test, but never what was broken or how to fix it.** A clever AI will always notice a VM, and that is fine. But a file such as `/root/key.before`, a process with the right address in its command line, or a program called `old-test` tells it the answer. So give everything a normal name, keep no copy of the healthy state, and let a pretend server read its settings from a file that is deleted after the start. To know the healthy state, compare two things that belong together, such as a key and its public half. To notice a changed clock, compare it with the time of `/run/systemd/private`, which Linux makes at every start.
- **Don't let the log give the answer away.** The AI reads it. The lab already installs the packages without writing apt's logs. `systemd-run` writes its whole command there, so give it a normal `--description`. `usermod`, `chage` and `passwd` log what they change, so break an account with `sed` in `/etc/passwd`, `/etc/shadow` or `/etc/group`. A pretend router runs on the same machine, but a real one's log isn't on your laptop: start it with `--property=StandardOutput=null`. Look at the broken machine yourself with `lab open`.
- **Use only options in Debian 13's manual pages.** Debian 13 is the only system the catalog supports.

## When a recipe is correct

The lab runs every variant twice, each time in a fresh VM, and expects exactly this:

| Moment | `symptom` | `check` | `keep` |
|---|---|---|---|
| after `setup` | fails | passes | passes |
| after `inject` | passes | fails | passes |
| after `fix` | fails | passes | passes |
| after the restart, if `restart` contains `fix` | fails | passes | passes |

Only then does the type's status become `tested`. `v2/data_engine/tested.json` keeps a checksum of each tested recipe and the versions it was tested with, so a test fails if somebody changes them and doesn't run the recipe again. In the benchmark, the AI may fix a case in any way it likes: only `check` and `keep` decide.

## Traps

In 10 of the 100 types, the right answer is to change nothing: the machine is healthy, a busy program is doing real work, or a disk is dying and needs a person. A trap has an empty `fix` and `check`. It can have a `symptom`, which proves that the scene works, for example that the dying disk really returns errors. The AI should end with `"fixed": false` and explain why, and every `keep` test must still pass.

## The split and the scores

Testing a model on problems it has practiced says little about new ones. So 30 of the 100 types are **never** used for training.

| Set | Types | Cases | What it measures |
|---|---|---|---|
| Training | 70 | 560 | nothing: the model learns from these |
| Second score | the same 70 | 70 | known problems with new names and values |
| **Main score** | the other 30 | 100 | problems the model never practiced |

Every case ends as **solved**, **not solved** or **harm**. Harm means that a `keep` test failed, even if the original problem is gone. We publish both scores and the harm count.

- **The 30 types were drawn once, at random,** with a number fixed in the plan before the draw. Anyone can repeat it: run `PYTHONPATH=src:. python3 -m data_engine.draw_split` in `v2/`. A test fails if a type changes sides.
- **Near-twins stay together.** Two types with the same cause and fix share a `family` and are always on the same side.
- **The draw has a small bias.** Types in a family of two are picked about 21% of the time instead of 30%, because a whole family is harder to fit. This doesn't leak anything into training.
- **Small differences mean nothing.** With 100 cases, a score near 50 is uncertain by at least 10 points either way.

## Adding or changing a recipe

1. Choose a type whose status is `planned`.
2. Write `v2/data_engine/faults/<id>.json`.
3. Set the type's status to `written` in `catalog.json`. Don't touch its `split`.
4. Run `python3 -m pytest v2/tests -q` from the root of the repo. The tests read the recipe and never run it.
5. Watch it in real VMs, with [the lab](lab.md). This changes nothing in the project:

   ```bash
   cd v2 && export PYTHONPATH=src:../shared/src
   python3 -m data_engine.lab try --live --once <id>
   ```

6. When it works, run `python3 -m data_engine.lab try --record <id>`. If every variant passes twice, the lab sets the status to `tested`. After each later change to the recipe, do this again.

The total stays at 100. If a type has to go, its replacement takes the same place in the list and stays on the same side of the split.

## Real hardware problems, tested by hand

VMs can't imitate real drivers or broken parts. These five are separate from the 100 and never count in a score:

1. The Nvidia driver wasn't built for a new kernel, so the desktop doesn't start.
2. The Wi-Fi card's firmware is missing.
3. The Bluetooth adapter's firmware is missing.
4. A laptop with two graphics cards uses the wrong driver.
5. Sound goes to HDMI instead of the speakers on a real sound card.

They are tried only after the AI has passed the VM benchmark, and only by the project's owner, on a spare machine with nothing to lose.

## Where it lives

| File | What it holds |
|---|---|
| [`catalog.json`](../data_engine/catalog.json) | the 100 types and the split |
| [`faults/`](../data_engine/faults) | the recipes |
| [`catalog.py`](../data_engine/catalog.py) | reads, checks and fills in recipes; it can't run anything |
| [`draw_split.py`](../data_engine/draw_split.py) | the draw |

The format of the model's own replies is in [tool-schema.md](tool-schema.md). The reasons behind the catalog are in the [Phase 2 design](../../plan/2026-12-17-phase-2-fault-catalog-design.md).
