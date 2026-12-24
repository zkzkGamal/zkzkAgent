# Phase 4: Fault injection in VMs (design)

Status: approved by Zkaria · Date: 2026-12-23 · Branch: `v2-phase-4-fault-injection`
Main design: [2026-12-07-linux-ai-v2-design.md](2026-12-07-linux-ai-v2-design.md) · Recipes: [v2/docs/fault-catalog.md](../v2/docs/fault-catalog.md) · Checklist: [CHECKLIST.md](CHECKLIST.md)

## 1. Intent

The catalog has recipes that break a Linux machine and repair it, but none has ever run. Phase 4 builds the **lab**: one command that starts a throwaway virtual machine (VM), follows a recipe in it, and proves that the machine really breaks and really gets repaired. Then the other 78 recipes are written, each one tested in the lab.

Everything later depends on this. The training data and the benchmark of Phase 5 are recorded in these VMs, so a recipe that doesn't do what it says would teach the model something false, or make the published score wrong.

## 2. Goals, non-goals, anti-goals

**Goals**
- One command tries a recipe in a fresh VM and says exactly which step didn't behave.
- All 100 types are `tested`: every variant behaves as in the [Phase 2 design](2026-12-17-phase-2-fault-catalog-design.md) §6.
- Anyone with this repo can build the same machines again.
- The machines look like normal computers, not like a test.

**Non-goals (later phases)**
- Letting a model repair the machine, recording the conversations and counting scores (Phase 5). The lab only leaves room for it.
- Other Linux systems than Debian 13.
- Running the lab in CI.

**Anti-goals**
- A recipe line that runs on the computer that hosts the VMs.
- A recipe called `tested` that works only sometimes, or was changed after its test.
- A machine that shows the AI how it was broken.

## 3. Decisions (Zkaria, 2026-12-23, after the measurements in §4)

| # | Question | Decision |
|---|---|---|
| L1 | A fresh machine for each case | **Start fresh each time**, from a throwaway copy of a prepared image. |
| L2 | Programs in a VM without internet | **A package folder in the image.** Each case installs only what it needs, offline. |
| L3 | Desktop for the sound and screen faults | **Xfce.** |
| L4 | A real restart | **Where the recipe asks for it.** |
| L5 | Reviewing the 78 new recipes | **One category at a time**, 11 rounds. |
| L6 | Pull requests | **Two:** the lab with the 22 existing recipes, then the other 78. |

Decided before: QEMU used directly, and Debian 13's `generic` image with the standard kernel (Phase 3, O7 to O9).

## 4. What I measured

On the development computer (12 processor threads, 31 GB of memory), with throwaway scripts:

| What | Result |
|---|---|
| Start a prepared VM until startup is complete | 5.8 s |
| Jump back to a saved state | 0.2 s, but the VM's clock is then behind by the time since the save |
| A real restart inside the VM | 6.4 s |
| Memory of one running VM | about 0.5 GB |
| Packages for most faults, with the extras apt recommends | 87 packages, 35 MB; building the image took 81 s |
| `apt-get install nginx` offline from the folder | 2.9 s |
| The Wi-Fi programs offline | 6.5 s |
| Xfce with sound and the extras Debian recommends (Task 8) | 342 MB to download, 1.8 GB for the finished image |
| Start the prepared desktop VM until startup is complete (Task 8) | 6.2 s, with about 450 MB of memory in use |
| Pretend Wi-Fi cards (`mac80211_hwsim`), sound card (`snd-aloop`), network card (`dummy`) | all work in this kernel |

Two findings shaped the design:

- **QEMU's standard helper, `qemu-ga`, gives the answer away.** It writes every command it runs into the system log: `guest-exec called: "/bin/bash -c …"`. An AI that reads the log would see how the machine was broken. So the lab uses its own small program, which left nothing in the log.
- **The image we already have is Debian's build `20261217-2695`.** Its checksum matches, so that version can be fixed without a new download.

## 5. The machines

Two prepared images, both stored in `~/.cache/linux-ai/`, never in git:

| Image | Made from | Used by |
|---|---|---|
| `base` | Debian 13 `generic`, build `20261217-2695` | recipes with `"vm": "base"` |
| `desktop` | the same Debian image, plus Xfce, its login screen, sound and NetworkManager | recipes with `"vm": "desktop"` |

**Building** (`lab build`) is the only step that needs the internet, and it runs only when a person starts it. It starts a VM that may reach Debian's servers, and:

1. checks the image against the fixed checksum,
2. takes all packages from [snapshot.debian.org](https://snapshot.debian.org/) at one fixed time, so the versions are the same for everyone. Debian's own signatures are checked as usual,
3. downloads the packages that any recipe names, with everything they need, into apt's normal folder `/var/cache/apt/archives`,
4. sets the normal Debian addresses again as package sources,
5. makes it look like a home computer: a hostname, one normal user with a few files, no traces of cloud setup.

Both images are made directly from Debian's image. Building `desktop` on top of `base`, as planned first, would have meant downloading 342 MB again whenever any `base` recipe brought a new package (Zkaria's decision, 2026-12-24). The list of packages comes from the recipes, so a new recipe with a new package means building again. Every VM that runs a recipe is **closed off**: it has a network card and an address, but reaches neither the internet nor the host.

**What apt can do in there.** Installing a program from the folder works like on any Debian machine. `apt update` fails, as on any computer without internet. A recipe that needs a working package source brings its own small one.

## 6. One case, step by step

| Step | What happens | What must be true |
|---|---|---|
| 1 | Start a fresh copy and install the recipe's `packages` | everything installs |
| 2 | Run `setup` | every line ends with 0 |
| 3 | Test the **healthy** machine | `symptom` fails, `check` and `keep` pass |
| 4 | Run `inject` | every line ends with 0 |
| 5 | Test the **broken** machine | `symptom` passes, `check` fails, `keep` passes |
| 6 | Run `fix` | every line ends with 0 |
| 7 | Test the **repaired** machine | `symptom` fails, `check` and `keep` pass |
| 8 | Restart, if `restart` contains `fix` | it comes back |
| 9 | Test the **restarted** machine | the same as in step 7 |

At the end, also after a failure, the copy is deleted.

A list of tests passes when every line in it ends with 0, and fails when at least one doesn't. Traps have no `fix` and `check`: for them only steps 1 to 5 count, `keep` must pass each time, and `symptom`, if there is one, must pass in step 5.

**Restarts.** Recipes get one new field, `restart`: a list with any of `setup`, `inject` and `fix`. After that part, the VM is really restarted, and the lab waits until startup is complete before it tests. Most recipes have an empty list. Rules, checked when the recipe is read:

- After `fix`, the machine is tested before the restart and again after it. Some faults disappear with a restart, so testing only afterwards would accept a fix that does nothing (final review of the lab).
- `fix` needs `setup` too. Otherwise a healthy machine that doesn't survive a restart would look like a bad fix.
- `inject` is only for faults that show after a restart. A fault that would stop the machine from starting must not use it, because the AI runs on that machine.

**Time.** One line may take 3 minutes and one case 15 minutes. The host measures this, so a recipe that changes the VM's clock can't disturb it.

**Reliable, not lucky.** A type becomes `tested` only when every variant passes **twice in a row**, each time in a fresh VM. At the end of the phase, all 100 types run once more.

**No silent changes.** `v2/data_engine/tested.json` stores, for each tested type, a checksum of its recipe, and the Debian build and package dates it was tested with. A normal test in CI fails if one of them was changed after the test.

## 7. Talking to the VM

A small Python program in the VM waits on a private channel between QEMU and the VM (`virtio-serial`). The lab sends one line, the program runs it as root in its own `bash -c`, and sends back the exit code and the output.

- It needs no network, no SSH and no login, so faults in those can't cut the connection.
- It starts early and starts again after a restart.
- It writes nothing to the log and stores no recipe on the disk.
- It runs only inside our VM: it looks for a mark that QEMU gives the machine, and stops if it isn't there.

**Honest limit:** the program itself can be found, for example in a list of all processes. An AI can notice that it is in a test, but not how the machine was broken. Phase 5 has to keep this in mind.

## 8. Safety

The recipes contain commands such as `rm` and `mkfs`, so the lab must make it impossible to run them in the wrong place.

- **The host never runs a recipe line.** Only the channel to the VM takes one, and that channel exists only for a VM that the lab started itself. A test proves that no other code can start a process with a recipe line.
- **Nothing is shared:** no folder, no clipboard, no network way to the host. QEMU runs as a normal user, never as root.
- **The prepared images are never written to.** Each case writes into its own temporary file, which is deleted at the end, also after Ctrl+C.
- **The host's disk is protected.** Each VM's disk has a fixed largest size, and the lab starts only as many VMs as would fit if each one filled it. `build` needs 10 GB. A recipe that fills a disk must fill a small extra one, not the VM's main disk.
- **At most 4 VMs at once**, fewer if there is less than 2.25 GB of free memory or too little disk space for each.

## 9. What you type

```
python3 -m data_engine.lab build                        # once, needs the internet
python3 -m data_engine.lab try nginx-missing-semicolon  # one recipe, all variants
python3 -m data_engine.lab try --category web           # one category
python3 -m data_engine.lab open nginx-missing-semicolon # a shell in the broken VM, to look around
```

A good run and a bad run look like this:

```
nginx-missing-semicolon   9 variants   18 of 18 runs passed   1 min 40 s

svc-bad-option   variant 3   FAILED at step 7, repaired machine
  check line 2 ended with 7:
    curl -sf http://127.0.0.1:8203/ | grep -q 'It works'
  output:
    (nothing)
```

The numbers above are made up. `open` is for people who write recipes, and for you to see a broken machine yourself.

## 10. Approaches

**Chosen: a fresh throwaway copy for every case.** It is slower than the others, but nothing can be left over, the clock is right, and it is what [Debian's own VM test tool](https://manpages.debian.org/trixie/autopkgtest/autopkgtest-virt-qemu.1.en.html) does.

**Jump back to a saved state.** 25 times faster, but the clock is wrong after every jump. Certificates, logs, timers and the five time faults depend on it.

**Reuse one VM and undo each fault.** The simplest to build, but a leftover from one fault could change the next, and nobody would notice.

Use an existing tool? `autopkgtest` tests Debian packages and doesn't know our steps. `libvirt` and Vagrant add a service and a second language for what a few QEMU options already do.

## 11. The code

Developer tooling only: it isn't part of the installed `ai` command. It uses only Python's standard library, QEMU and `genisoimage`, like `scripts/vm-check.sh`.

| File in `v2/data_engine/` | What it does |
|---|---|
| `lab/__main__.py` | the command line and the report |
| `lab/case.py` | the steps of §6. It knows only "a machine that runs a line", so it is tested without a VM |
| `lab/machine.py` | starts, restarts and deletes a VM, and talks to it. The only file that starts QEMU |
| `lab/images.py` | builds the two images |
| `lab/inside.py` | the small program inside the VM |
| `lab/images.json` | the fixed image version, its checksum, and the time of the package versions |
| `catalog.py` | gets the `restart` field |
| `tested.json` | what was tested, with checksums |

## 12. Testing

- **Without a VM, in CI:** the steps of §6 with a pretend machine, including every way a recipe can be wrong; the `restart` rules; the checksums in `tested.json`; that nothing but `machine.py` starts a process.
- **With a VM, on the development computer:** a set of deliberately bad recipes must fail at the right step, such as a fix that does nothing, a fault that doesn't show, a fix that breaks a `keep` test, and a fix that doesn't survive a restart.
- **Closed off:** a VM can't reach the internet or the host.
- **No traces:** after a case, no line of the recipe is in the VM's log, and no file of the lab names the fault.
- `scripts/vm-check.sh` stays as it is, but has its own Debian image in `~/.cache/linux-ai/vm-check/`. It takes the newest one, and the lab's images are built on a fixed one.

## 13. The 78 recipes

One round per category: write the recipes, run them, show a short table with what broke and what was surprising, commit after Zkaria's OK. The easy categories come first, so that mistakes in the lab show early:

| Round | Category | New | Round | Category | New |
|---|---|---|---|---|---|
| 1 | services | 9 | 7 | time | 3 |
| 2 | web | 5 | 8 | resources | 5 |
| 3 | access | 9 | 9 | disk | 10 |
| 4 | startup | 5 | 10 | network | 10 |
| 5 | ssh | 3 | 11 | hardware | 10 |
| 6 | packages | 9 | | **Total** | **78** |

The rules for a good recipe in [fault-catalog.md](../v2/docs/fault-catalog.md) stay. New ones:

- Prefer the names and folders that real people use. No `test`, `fault` or `lab` in a name.
- Look at the broken machine once with `linux-ai observe`. If the text shows how it was broken, change the recipe.
- The 19 benchmark types among the 78 get 4 variants (6 types) or 3 (13 types), so the benchmark has exactly 100 cases.

**Also in the first pull request**, from the checklist:

- The 22 written recipes run for the first time and are corrected.
- `wifi-switched-off`: does `nmcli radio wifi off` also switch off the pretend router?
- The read-only rules of the 17 programs that Debian's image doesn't have are tried on Debian 13, and whether `wpctl` and `pactl` start a stopped sound service.
- Whether `linux-ai` hangs when a network disk is gone.

## 14. Calls made by Claude (please check)

1. Our own program in the VM instead of QEMU's standard helper, because of the log (§4).
2. The new recipe field `restart` is a list of moments, not just yes or no (§6).
3. Every variant must pass twice before a type is `tested` (§6).
4. `tested.json` makes a changed recipe fail in CI until it is tested again (§6).
5. Package versions fixed with snapshot.debian.org (§5).
6. Limits: 3 minutes for a line, 15 for a case, 4 VMs at once, 2.25 GB of memory and a whole disk (4 or 6 GB) for each, 10 GB for `build`.
7. The `open` command, which nobody asked for: it's a small addition, and useful when writing 78 recipes.
8. The order of the categories (§13).

## 15. Known limits

- A VM isn't a real computer. Real drivers and broken parts stay with the five hand-made tests of Phase 2.
- An AI can notice that it is in a VM.
- The images are 0.3 GB (`base`) and 1.8 GB (`desktop`) on disk and are built on each developer's computer. We don't publish them.

## 16. Deliverables of Phase 4

**First pull request:** the lab, the two images' build, `restart` in the format, the 22 recipes `tested`, a guide `v2/docs/lab.md`.

**Second pull request:** the other 78 recipes `tested`, and one last run of all 100.

Done when: every type in the catalog is `tested`, from a clean VM, with one command.
