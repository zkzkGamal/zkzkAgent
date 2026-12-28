# The lab

The lab proves that a [fault recipe](fault-catalog.md) does what it says. It starts a fresh virtual machine (VM), breaks it with the recipe, repairs it with the recipe, and tests it before and after each step. Then it deletes the machine. This page is for people who write or check recipes.

**You don't need the lab to use Linux AI.** It is a tool for developers and is never installed with the `ai` command.

## What you need

- A Linux computer with an x86-64 processor and **KVM**, which lets a VM run at almost full speed. `ls -l /dev/kvm` shows whether you have it. Your user must be allowed to use it: on many systems that means being in the group `kvm`.
- `sudo apt install qemu-system-x86 qemu-utils genisoimage` on Debian and Ubuntu.
- At least 10 GB of free disk space to build the images. They use about 2.5 GB of it for good.
- 2.25 GB of free memory for each VM that runs at the same time.
- Free disk space for each VM that runs at the same time, in your temporary folder: 4 GB for a `base` VM and 6 GB for a `desktop` VM. They seldom use that much, and it is free again afterwards.
- The internet once, to build the images. After that the lab works offline.

The lab refuses to run as root, because it never needs to.

## Start

```bash
cd v2
export PYTHONPATH=src:../shared/src
python3 -m data_engine.lab build                          # once, needs the internet
python3 -m data_engine.lab selftest                       # does the lab itself work here?
python3 -m data_engine.lab try nginx-missing-semicolon    # one recipe: every variant twice
```

`build` makes two images from Debian's own: `base`, without a desktop, and `desktop`, with Xfce, sound and NetworkManager. If Debian's image isn't there yet, `build` prints the command that downloads it (about 420 MB). The desktop is another large download of about 340 MB. Run `build` again when the lab says that an image is older than the recipes. It then makes only what is missing or old.

## Try a recipe

```bash
python3 -m data_engine.lab try svc-bad-option dns-resolv-missing   # some recipes
python3 -m data_engine.lab try --category web                      # one category
python3 -m data_engine.lab try --all                               # every recipe
python3 -m data_engine.lab try --live --once svc-bad-option        # watch every line
python3 -m data_engine.lab try --record svc-bad-option             # and mark it as tested
```

| Option | What it does |
|---|---|
| `--category` | every recipe of one category, such as `web` or `ssh` |
| `--all` | every recipe that is written |
| `--variant` | only the variant with this number |
| `--once` | each variant once instead of twice, for a first look |
| `--live` | shows every line and its output while it runs, one VM after the other. It is slower |
| `--record` | marks each recipe as `tested` if every variant passed twice. It can't be used with `--once` or `--variant` |

Without `--live`, up to 4 VMs at once run side by side, and fewer if there is too little memory or disk space for 4. The command ends with 0 if everything passed, 1 if something failed, 2 if it could not start, and 130 after Ctrl+C.

**Each run has up to nine steps:**

| Step | What happens | What must be true |
|---|---|---|
| 1 | install the `packages` | it works, without the internet |
| 2 | run `setup` | every line ends with 0 |
| 3 | test the healthy machine | `symptom` fails, `check` and `keep` pass |
| 4 | run `inject` | every line ends with 0 |
| 5 | test the broken machine | `symptom` passes, `check` fails, `keep` passes |
| 6 | run `fix` | every line ends with 0 |
| 7 | test the repaired machine | `symptom` fails, `check` and `keep` pass |
| 8 | restart, if `restart` contains `fix` | the VM comes back |
| 9 | test the restarted machine | the same as in step 7 |

A [trap](fault-catalog.md#traps) has no `fix`, so it ends after step 5. If `restart` contains `setup` or `inject`, the VM is really restarted at the end of step 2 or 4.

Step 7 and step 9 prove different things. Some faults disappear when the machine restarts, so without step 7 a fix that does nothing would pass. Step 9 proves that the repair lasts.

## Read a failure

This is a real report. The `fix` was changed so that it restarts nginx but doesn't repair the settings file:

```
nginx-missing-semicolon   variant 1   FAILED at step 6, fix (2 of 2 runs)
  line 1 of fix ended with 1:
    systemctl restart nginx
  output:
    Job for nginx.service failed because the control process exited with error code.
    See "systemctl status nginx.service" and "journalctl -xeu nginx.service" for details.
nginx-missing-semicolon   1 variant   0 of 2 runs passed   19 s
```

| The report says | Usual reason |
|---|---|
| `FAILED at step 1, start` | the VM didn't start. The reason stands below that line |
| `FAILED at step 1, packages` | `apt-get` could not install a package. Its own words stand under `output` |
| `FAILED at step 3` | `setup` isn't finished yet, or a test doesn't test what you think |
| `FAILED at step 5` | the fault doesn't show, or it also breaks something that `keep` protects |
| `symptom passed, but it must fail here` at step 7 | the fix doesn't repair the problem |
| the same at step 9 | the repair is gone after a restart |
| `1 of 2 runs` | the recipe works only sometimes. Most often it asks too early: wait for something, not for a number of seconds |
| `no answer after 180 seconds` | the line waits for something that never comes, such as a key press |
| `the machine failed` | the VM itself didn't start, or didn't come back after a restart |
| `the line ended vm-helper` | the line stops every Python program, and so also the one that runs the lines. Stop only the one you mean |

If you add a package to a recipe, `try` doesn't start at all: it says that the image is `missing or older than the recipes`. Run `build` then.

Only the last 4,000 characters of a line's output are kept.

## Look around in a broken machine

```bash
python3 -m data_engine.lab open nginx-missing-semicolon                 # broken
python3 -m data_engine.lab open nginx-missing-semicolon --at healthy    # before the fault
python3 -m data_engine.lab open nginx-missing-semicolon --at repaired   # after the fix
python3 -m data_engine.lab open nginx-missing-semicolon --variant 2     # with other names
```

You get a root shell. `--at` chooses the moment, and `--variant` the names and values. Break whatever you like: nothing you do there reaches your computer. `exit` or Ctrl+] deletes the machine, and so does the end of its 8 hours.

Look for anything that gives the answer away, such as the fault's name in `journalctl` or in the list of processes. The AI will see the same machine.

## Your computer is safe

The recipes contain commands such as `rm` and `mkfs`. So:

- **A recipe line never runs on your computer.** It is only written into a channel that leads into the VM. Only one file of the lab, `machine.py`, can start programs here, and it starts QEMU and the two tools that make disks.
- **A VM is closed off.** It reaches neither the internet nor your computer, and no folder is shared. `selftest` checks this against programs that really listen on your computer. The one exception is `build`, whose VM has the internet but never runs a recipe.
- **Every VM is new.** It writes into a temporary file, which is deleted at the end, also after Ctrl+C. The prepared images are never written to.
- **The VMs can't fill your disk.** The lab starts only as many as would fit if each one filled its own disk, and leaves 1 GB free. If not even one fits, it says so and starts nothing. Then set `TMPDIR` to a folder on a larger disk.

**Limits:** a VM has 2 minutes to start, a line has 3 minutes, and a whole run has 15 minutes.

## Check the lab itself

`python3 -m data_engine.lab selftest` runs 12 checks, each in its own VM. Ten recipes are bad on purpose, and the lab must notice each one at the right step. One good recipe must pass and leave no trace of its text in the VM. The last check tries to get out of the VM.

CI has no VMs. It checks the recipes as text, tests the lab with a pretend machine, and compares each tested recipe with its checksum in [`tested.json`](../data_engine/tested.json). If you change a recipe, or the Debian version or package dates in [`images.json`](../data_engine/lab/images.json), CI fails until you have run `try --record` again.

## What the lab can't do

- **A VM isn't a real computer.** Broken drivers and firmware can't be tested here. [Five hardware problems](fault-catalog.md#real-hardware-problems-tested-by-hand) are tried by hand.
- **A clever AI can notice that it is in a test:** a program called `vm-helper` runs in the VM, and the hardware is QEMU's. It can't see there how the machine was broken: [no recipe may leave a trace of that](fault-catalog.md#how-to-write-a-good-recipe).
- **Only Debian 13.** The package versions are fixed to one day, so that everyone gets the same machines.
- **It repairs with the known fix only.** Letting a model repair the machine, and counting its score, comes in Phase 5.

The reasons behind the lab are in the [Phase 4 design](../../plan/2026-12-23-phase-4-fault-injection-design.md).
