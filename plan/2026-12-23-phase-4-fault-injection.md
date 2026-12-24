# Phase 4: Fault injection in VMs — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans, inline (Zkaria's rule: no subagents without asking). Every task STOPS twice for Zkaria's OK: before building, and before committing. Every command is shown in the chat before it runs. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One command that runs a recipe in a throwaway Debian 13 VM and proves that it breaks and repairs the machine, and all 100 recipes `tested` with it.

**Architecture:** `lab/case.py` holds the steps of a case and knows only "a machine that runs a line", so it is tested without a VM. `lab/machine.py` is the only code that starts a program on the host; it starts QEMU and talks through two pipes to `lab/inside.py`, a small program in the VM. `lab/images.py` builds the two prepared images.

**Tech Stack:** Python ≥3.10 standard library, pytest, QEMU 6.2 or newer with KVM, `qemu-utils`, `genisoimage` (all installed on the dev machine).

**Spec:** [2026-12-23-phase-4-fault-injection-design.md](2026-12-23-phase-4-fault-injection-design.md) (approved). Recipe format: [v2/docs/fault-catalog.md](../v2/docs/fault-catalog.md).

## Global Constraints

- **The host never runs a recipe line.** Only `Machine.run` of a VM that the lab started takes one.
- `lab/machine.py` is the only file in `v2/data_engine/` that starts a process. `lab/inside.py` runs only in the VM.
- `v2/data_engine/lab/` imports only the standard library, `data_engine` and `linux_ai`. The runtime (`v2/src/linux_ai/`) never imports `data_engine`.
- No network code in Python: the lab talks through named pipes. Addresses of Debian's servers stand in `lab/images.json`. The CI network check stays as it is.
- Debian image: build `20261217-2695`, file `debian-13-generic-amd64-20261217-2695.qcow2`, checked with SHA-512. It is the same file as `~/.cache/linux-ai/debian-13-generic-amd64.qcow2`.
- Only `lab build` may start a VM that reaches the internet, and only a person starts it. Every other VM has `-nic user,model=virtio-net-pci,restrict=on`.
- QEMU runs as a normal user with `-sandbox on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny`, 2 GB of memory and 2 processors.
- Limits: 180 seconds for a line, 900 for a case, 60 for startup to settle, 4 VMs at once (fewer if less than 2.25 GB of free memory or less than a whole disk, 4 or 6 GB, for each), 10 GB of free disk space to build. Disk sizes: `base` 4 GB, `desktop` 6 GB. The host's clock measures all times.
- Machine names: hostname `homepc`, normal user `alex`. In the VM our program is called `vm-helper`. No file in the VM names a fault.
- Images, temporary files and logs are never in git. No output from a real machine goes into git.
- CI has no VM: everything that needs one is in `lab selftest`, which runs on the dev machine.
- No v1 file changes. Commits end with `Co-Authored-By: Claude <noreply@anthropic.com>`. Nobody pushes without Zkaria's OK.

## Calls this plan makes (please check)

1. **Named pipes instead of a socket** between the host and the VM. Then the lab has no network code, and the CI check needs no exception. Tried: the VM answers.
2. **`try` writes nothing.** Only `try --record` marks a type as `tested`, and only if every variant passed twice in that run.
3. **A startup that never settles is not an error.** After a restart the lab waits at most 60 seconds, because some faults make startup hang on purpose.
4. **`selftest`** is a command of the lab, not a script: it runs deliberately bad recipes and checks that each one fails at the right step.
5. **The 78 recipes have no code in this plan.** A round is the same work each time (Task 11), and the titles are in `catalog.json`.

## Review Focus

1. **A recipe line that leaves a program running in the background** (`setsid nohup socat … &`): the lab must not wait for it. (Task 3)
2. **A VM that doesn't come back after a restart:** a clear message within the limit, not an endless wait. (Task 3)
3. **Ctrl+C in the middle of four running VMs:** no QEMU process and no temporary file is left. (Task 5)
4. **A line that prints 100 MB or bytes that aren't text:** the report shows the last 4,000 characters, and the host's memory isn't filled. (Task 3)
5. **An image that is older than the recipes,** such as after a new package: the lab says "build again" instead of blaming the recipe. (Task 4)

---

# First pull request: the lab

### Task 1: The `restart` field

**Files:** Modify `v2/data_engine/catalog.py`, all 22 files in `v2/data_engine/faults/`, `v2/docs/fault-catalog.md`; Test `v2/tests/test_fault_format.py`.

**Produces:** `Fault.restart: tuple[str, ...]` and `Case.restart: tuple[str, ...]`, any of `"setup"`, `"inject"`, `"fix"`. In the JSON it stands after `packages`.

- [ ] **Step 1: Write the failing tests.** `FAULT` gets `"restart": ["setup", "fix"]`, and `test_design_example_fills` also asserts `filled[0].restart == ("setup", "fix")`. New rows in `BAD_FILES`: `restart=["check"]` → `unknown restart: check`; `restart=["fix"]` → `restart: fix needs setup`; `restart=["setup", "setup"]` → `restart has a repeated item`; no `restart` → `missing field: restart`. New row in `BAD_CASES`: a trap without `fix` and `check` but with `restart=["setup", "fix"]` → `a trap can't restart after fix`.
- [ ] **Step 2: Run them.** `cd v2 && python3 -m pytest tests/test_fault_format.py -q`. Expected: FAIL, `unexpected field: restart`.
- [ ] **Step 3: Implement** in `catalog.py`. Every fault file gets `"restart": []`; Task 7 decides which ones need more. In the guide: the example, a row in the table of fields, and one paragraph on when to use it.
- [ ] **Step 4: Run everything.** `cd v2 && python3 -m pytest -q`. Expected: 0 failed.
- [ ] **Step 5: STOP. Show the diff and the output; wait for OK.**
- [ ] **Step 6: Commit** `feat(v2): let a recipe ask for a real restart`

---

### Task 2: The steps of a case

**Files:** Create `v2/data_engine/lab/__init__.py`, `v2/data_engine/lab/case.py`; Test `v2/tests/test_lab_case.py`.

**Consumes:** `Case` from Task 1.

**Produces** (in `data_engine.lab.case`):

```python
@dataclass(frozen=True)
class Result:
    code: int | None  # None: it did not finish
    output: str       # what it printed, at most the last 4,000 characters
    note: str | None = None  # why it did not finish, such as "no answer after 180 seconds"

class Machine(Protocol):
    def run(self, line: str, seconds: float) -> Result: ...
    def restart(self) -> None: ...

class MachineError(Exception): ...  # the VM itself failed: it never started, or did not come back

@dataclass(frozen=True)
class Failure:
    step: int      # 1 to 7, design §6
    moment: str    # "packages", "setup", "healthy machine", "inject", "broken machine", "fix", "repaired machine"
    problem: str
    line: str | None = None
    result: Result | None = None

def try_case(case: Case, machine: Machine, clock: Callable[[], float] = time.monotonic) -> Failure | None
```

`problem` is one of: `line N of <list> ended with C`, `line N of <list>: <note>`, `<list> passed, but it must fail here`, `the machine failed: <MachineError text>`, `the case took longer than 900 seconds`. Packages are installed with one line: `DEBIAN_FRONTEND=noninteractive apt-get install -y --no-download <packages>`; no packages, no line.

- [ ] **Step 1: Write the failing tests** with a `PretendMachine` that keeps a set of facts (`healthy`, `broken`, `fixed`), answers each known line from them and records what ran:
  - `test_a_good_recipe_passes`: result `None`, and the recorded lines are exactly: packages, setup, symptom + check + keep, inject, symptom + check + keep, fix, symptom + check + keep.
  - `test_each_way_to_be_wrong`, parametrized, expects `(step, problem)`: package missing → 1; setup line ends with 2 → 2; symptom already there → 3; check fails when healthy → 3; inject fails → 4; symptom doesn't show → 5; check still passes when broken → 5; inject breaks a `keep` → 5; fix line fails → 6; fix does nothing → 7; fix breaks a `keep` → 7.
  - `test_a_failing_list_needs_only_one_failing_line`: a check of two lines where one fails counts as failing.
  - `test_restarts_come_after_their_part`: `restart=("setup","inject","fix")` gives a restart right after each part and before its tests.
  - `test_a_fix_that_does_not_survive_a_restart` → step 7.
  - `test_traps`: a trap ends after step 5; with a symptom, the symptom must pass in step 5 and isn't looked at in step 3.
  - `test_a_line_without_an_answer`, `test_a_machine_that_fails` (`restart` raises `MachineError`), `test_a_case_that_takes_too_long` (a pretend clock).
- [ ] **Step 2: Run them.** `cd v2 && python3 -m pytest tests/test_lab_case.py -q`. Expected: FAIL, `No module named 'data_engine.lab'`.
- [ ] **Step 3: Implement** `case.py`.
- [ ] **Step 4: Run everything.** `cd v2 && python3 -m pytest -q`. Expected: 0 failed.
- [ ] **Step 5: STOP. Show the diff and the output; wait for OK.**
- [ ] **Step 6: Commit** `feat(v2): add the steps that prove a recipe`

---

### Task 3: A throwaway VM

**Files:** Create `v2/data_engine/lab/inside.py`, `v2/data_engine/lab/machine.py`; Test `v2/tests/test_lab_inside.py`, `v2/tests/test_lab_machine.py`.

**Consumes:** `Result`, `MachineError` from Task 2.

**Produces** (in `data_engine.lab.machine`):
- `tool(*argv: str) -> None`: runs `qemu-img` or `genisoimage`; any other program name raises `ValueError`.
- `class VM`: `VM(disk: Path, cd: Path | None = None, internet: bool = False)`, a context manager and a `Machine`. It makes a temporary copy on top of `disk`, and deletes everything at the end, also after an error. `run`, `restart`, `power_off(save_as: Path)` (for building an image).
- `stop_all() -> None`: ends every VM of this process.

`inside.py` is one file that can be copied into a VM. On the wire, each side sends one JSON object per line:

| From the host | From the VM |
|---|---|
| `{"id": 7, "line": "…", "seconds": 180}` | `{"id": 7, "code": 0, "output": "…"}` or `{"id": 7, "note": "…"}` |
| | `{"ready": "<serial>", "boot": "<boot id>"}` at every start |

- The VM's serial number is `linux-ai-` and 16 random hex digits, new for each VM. `inside.py` stops with a message if `/sys/class/dmi/id/product_serial` doesn't start with `linux-ai-`. The host accepts only a `ready` with its own number.
- A line's output goes to `os.memfd_create`, not to a pipe, so a background program can't keep the lab waiting, and no file is written.
- A line that takes too long is ended with its whole group; the note is `no answer after 180 seconds`.
- `restart()` runs `systemctl reboot`, waits at most 120 seconds for a `ready` with a new boot id, then at most 60 for `systemctl is-system-running --wait`. No new `ready`: `MachineError("it did not come back after a restart")`.

- [ ] **Step 1: Write the failing tests without a VM.** For `inside.py`: `test_it_refuses_to_run_on_this_computer` (starts it as a program: exit code 1, nothing run), `test_a_line_runs_in_bash`, `test_a_background_program_is_not_waited_for` (`sleep 30 & echo started` answers within 2 seconds; the sleep is ended by the test), `test_long_output_keeps_its_end` (`yes | head -c 100M` gives 4,000 characters), `test_bytes_that_are_not_text`, `test_a_line_that_takes_too_long`. For `machine.py`: `test_qemu_options` (closed off unless `internet=True`; the sandbox; never `-virtfs`, `hostfwd` or `guestfwd`), `test_other_programs_are_refused`, `test_only_machine_starts_programs` (reads every file in `data_engine/` with `ast`: only `lab/machine.py` and `lab/inside.py` import `subprocess`, `pty`, `multiprocessing` or call `os.system`, `os.exec*`, `os.spawn*`, `os.popen`).
- [ ] **Step 2: Run them.** Expected: FAIL, no module.
- [ ] **Step 3: Implement** both files.
- [ ] **Step 4: Run everything.** `cd v2 && python3 -m pytest -q`. Expected: 0 failed. The CI network check of `scripts/check.sh` passes.
- [ ] **Step 5: Try it with a real VM,** by a throwaway script, with Debian's image and a small cloud-init CD: run a line; write a file; restart and see a new boot id and the file; a VM with `systemctl reboot` replaced by a power-off gives the `MachineError`; `getent hosts deb.debian.org` fails and the host's address doesn't answer; after the `with` block no QEMU process and no temporary file is left; nothing of the lines is in `journalctl`.
- [ ] **Step 6: STOP. Show the diff and the output; wait for OK.**
- [ ] **Step 7: Commit** `feat(v2): start, use and delete a throwaway VM`

---

### Task 4: The base image

**Files:** Create `v2/data_engine/lab/images.py`, `v2/data_engine/lab/images.json`; Test `v2/tests/test_lab_images.py`.

**Consumes:** `VM`, `tool`; `Fault.packages`, `Fault.vm`.

**Produces** (in `data_engine.lab.images`):
- `image(name: str) -> Path`: the prepared image `base` or `desktop`, or `NotBuilt` with the text `the <name> image is missing or older than the recipes: run python3 -m data_engine.lab build`.
- `build(name: str) -> Path`.
- `wanted(name: str) -> str`: a checksum of everything that goes into an image: `images.json`, the sorted packages, `inside.py` and the build lines. The image is stored as `~/.cache/linux-ai/lab/<name>-<first 16 digits>.qcow2`; older ones of the same name are deleted after a successful build.

`images.json` holds the image's file name, address, SHA-512 and disk sizes, and the snapshot times for `debian`, `debian-updates` and `debian-security`: the last ones before 2026-12-18T00:00Z.

The build lines, in this order: package sources set to the snapshot, with `Acquire::Check-Valid-Until "false"` only for this step; `apt-get update`; `apt-get install -y --download-only` for all packages; hostname `homepc`; user `alex` with a few ordinary files; `vm-helper` installed and enabled; Debian's normal sources again, with the package lists kept; cloud-init switched off and its files removed; logs emptied; power off.

- [ ] **Step 1: Write the failing tests without a VM:** `test_packages_come_from_the_recipes`, `test_a_new_package_needs_a_new_image` (`wanted` changes with a package, a build line, `inside.py` and the snapshot time), `test_an_old_image_is_named_as_such` (`NotBuilt` with the text above), `test_a_changed_debian_image_is_refused` (one byte differs → a message with both checksums), `test_a_missing_debian_image_shows_the_download_command`.
- [ ] **Step 2: Run them.** Expected: FAIL, no module.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run everything.** Expected: 0 failed.
- [ ] **Step 5: Build the base image** (about 35 MB from Debian's servers, about 90 seconds). Then, in a closed-off VM: `apt-get install -y nginx` works; every package of every `base` recipe installs; `hostname` is `homepc`; `/var/log` and the journal say nothing about the build or cloud-init; `linux-ai observe` in it shows nothing of the lab.
- [ ] **Step 6: STOP. Show the diff and the output; wait for OK.**
- [ ] **Step 7: Commit** `feat(v2): build the prepared Debian image`

---

### Task 5: `lab try`

**Files:** Create `v2/data_engine/lab/__main__.py`, `v2/data_engine/lab/tested.py`, `v2/data_engine/tested.json`; Test `v2/tests/test_lab_try.py`, `v2/tests/test_tested.py`.

**Consumes:** `try_case`, `VM`, `stop_all`, `image`, `cases`.

**Produces:**
- `python3 -m data_engine.lab build [base|desktop]`
- `python3 -m data_engine.lab try [ID …] [--category C] [--all] [--variant N] [--once] [--record]`. Without `--once` every variant runs twice. The report looks like the design's §9. Exit code 0 if everything passed, 1 if a recipe failed, 2 for a wrong call or a missing image.
- `tested.py`: `recipe_checksum(text: str) -> str` (SHA-256), `record(id: str) -> None` (writes `tested.json` and sets the status in `catalog.json`), `problems() -> list[str]`.
- `tested.json`: `{"<id>": {"recipe": "<sha256>", "image": "20261217-2695"}}`, sorted by id.

- [ ] **Step 1: Write the failing tests** with pretend machines:
  - `test_report_of_a_good_run`, `test_report_of_a_bad_run` (step, moment, line, exit code, output with hidden characters made visible by `safe`), `test_every_variant_runs_twice`, `test_at_most_four_at_once`, `test_less_memory_means_fewer`, `test_too_little_disk_space`.
  - `test_record_needs_every_variant_twice`: `--record` with `--variant`, `--once` or one failure writes nothing.
  - `test_ctrl_c_stops_every_machine`: `KeyboardInterrupt` in one of four → `stop_all` called, exit code 130.
  - `test_tested_types_are_unchanged`: `problems()` is empty for the repo. With made-up data it finds: a recipe changed after its test, a `tested` type without an entry, an entry without a `tested` type, another image version.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run everything.** Expected: 0 failed.
- [ ] **Step 5: The first real run:** `python3 -m data_engine.lab try access-script-not-executable`. Then press Ctrl+C during a run of 9 variants and show that no QEMU process and no temporary file is left.
- [ ] **Step 6: STOP. Show the diff and the output; wait for OK.**
- [ ] **Step 7: Commit** `feat(v2): add lab try, which proves a recipe in fresh VMs`

---

### Task 6: `lab selftest` and `lab open`

**Files:** Create `v2/data_engine/lab/selftest.py`; Modify `lab/__main__.py`, `lab/inside.py`, `lab/machine.py`; Test `v2/tests/test_lab_selftest.py`.

**Produces:**
- `python3 -m data_engine.lab selftest`: one VM per bad recipe; prints `ok` or `FAIL` for each and ends with exit code 0 only if all behaved.
- `python3 -m data_engine.lab open ID [--variant N] [--at healthy|broken|repaired]` (default `broken`): a root shell in the VM at that moment, in your terminal. `exit` deletes the VM. It uses a second pipe pair and a terminal (`pty`) inside the VM.

The bad recipes and the step where each must fail: a package that isn't in the folder (1), a setup line that fails (2), a symptom that is always there (3), a fault that doesn't show (5), an inject that breaks a `keep` (5), a fix that does nothing (7), a fix that breaks a `keep` (7), a fix that is gone after a restart (7), a line that never ends (4, with a limit of 5 seconds). One good recipe must pass. Two more checks: the VM reaches neither the internet nor the host, and after a case no line of the recipe is in the journal, in `/var/log` or in root's history.

- [ ] **Step 1: Write the failing tests without a VM:** `test_every_bad_recipe_is_valid_text` (it passes `parse_fault` and `cases`, so it fails for the reason we mean), `test_selftest_fails_if_a_bad_recipe_passes` (pretend machine), `test_open_stops_at_the_right_moment`.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run everything, then** `python3 -m data_engine.lab selftest`. Expected: every line `ok`, exit code 0, in about a minute.
- [ ] **Step 5: STOP. Show the diff and the output; Zkaria tries `lab open`; wait for OK.**
- [ ] **Step 6: Commit** `feat(v2): let the lab check itself, and open a broken machine`

---

### Task 7: The first real run of the 20 base recipes

**Files:** Modify the 20 `base` files in `v2/data_engine/faults/`, `v2/data_engine/catalog.json`, `v2/data_engine/tested.json`, `v2/docs/fault-catalog.md` (statuses, "what exists today").

- [ ] **Step 1: Run all 20 once** with `--once` and list every failure with its cause. No recipe is changed before the list is complete.
- [ ] **Step 2: Decide `restart` for each:** `["setup", "fix"]` where a user would expect the repair to last over a restart (a service, a mount, swap, a setting in `/etc`), plus `"inject"` where the problem only shows after one. `[]` where the scene can't survive a restart, such as a pretend network.
- [ ] **Step 3: Look at each broken machine** with `linux-ai observe` in the VM; our code comes in on a read-only CD (`VM(cd=…)`), as in `scripts/vm-check.sh`. If the text shows how it was broken, change the recipe. A `systemd-run` line, for example, writes its whole command into the log.
- [ ] **Step 4: Correct the recipes.** A change may not make a test weaker just to pass: if `check` or `keep` changes, the table for Zkaria says why.
- [ ] **Step 5:** `lab try --record` for the 20. Expected: every variant passes twice.
- [ ] **Step 6: STOP. Show a table: recipe, what was wrong, what changed, `restart`; wait for OK.**
- [ ] **Step 7: Commit** `feat(v2): test the first 20 recipes in VMs, and correct them`

---

### Task 8: The desktop image and the two Wi-Fi recipes

**Files:** Modify `lab/images.py`, `lab/images.json`, `v2/tests/test_lab_images.py`, the two `desktop` recipes, `catalog.json`, `tested.json`.

`desktop` is built from the same Debian image as `base` (changed on 2026-12-24, design §5), with `xfce4`, `lightdm`, `network-manager`, `pipewire-audio`, `xserver-xorg`, and `alex` logged in automatically, because the sound programs belong to a user's session. Every VM gets a `virtio-vga` screen that isn't shown, and a pretend sound card.

- [ ] **Step 1: Write the failing test** `test_an_image_does_not_depend_on_the_other`: `wanted("desktop")` stays the same when a `base` recipe brings a new package.
- [ ] **Step 2: Implement, and build it** after telling Zkaria the exact download size. Measure its size, start time and memory, and correct the design's estimate (§15).
- [ ] **Step 3: Check in a closed-off VM:** the login screen and Xfce run, `alex` has a session with sound (`wpctl status`), and the Wi-Fi card is managed by NetworkManager.
- [ ] **Step 4: `wifi-switched-off`:** does `nmcli radio wifi off` also switch off the pretend router? If so, block only the laptop's card with `rfkill`. Correct both recipes as in Task 7, steps 2 to 5.
- [ ] **Step 5: STOP. Show the diff, the measurements and the table; wait for OK.**
- [ ] **Step 6: Commit** `feat(v2): build the desktop image and test the Wi-Fi recipes`

---

### Task 9: What Phase 3 left open

**Files:** Modify `v2/src/linux_ai/domain/read_only/` and its tests and guide, only where a check finds something; `plan/CHECKLIST.md`.

- [ ] **Step 1: The 17 programs** that Debian's image doesn't have: `apache2ctl` `aplay` `crontab` `getfacl` `iw` `lsof` `lsusb` `lvs` `nft` `nginx` `nmcli` `pactl` `pvs` `rfkill` `ufw` `vgs` `wpctl`. In a VM, as root: every command that our tests accept runs without a usage error and changes no file in `/etc`, `/usr`, `/boot`, `/root`, `/home` and `/var/lib`. `nginx -t` may create what the guide says.
- [ ] **Step 2: `wpctl` and `pactl`** with a stopped sound service: does looking start it? If so, take them off the list, as `resolvectl`.
- [ ] **Step 3: A network disk that is gone:** an NFS server in a network namespace inside the VM, whose link is then cut. Measure how long `linux-ai check "cat /mnt/nas/list"` and `linux-ai observe` take. If the check hangs, limit it to the same 10 seconds: a failing test first.
- [ ] **Step 4: STOP. Show what was found, and the diff if there is one; wait for OK.**
- [ ] **Step 5: Commit** `fix(v2): correct the read-only rules after trying them on Debian 13`, only if something changed.

---

### Task 10: The guide, the final review and the first pull request

**Files:** Create `v2/docs/lab.md`; Modify `v2/docs/fault-catalog.md`, `v2/README.md`, `CLAUDE.md` (§0, §5), `plan/CHECKLIST.md`, `plan/2026-12-07-linux-ai-v2-design.md`; Test `v2/tests/test_lab_doc.py`.

- [ ] **Step 1: Write the failing test** `test_guide_shows_every_command`: every subcommand and option of the lab's parser is in the guide, and every command the guide shows is accepted by the parser.
- [ ] **Step 2: Write the guide** for people who write recipes: what the lab needs, building, trying, opening a broken machine, reading a failure, safety, limits.
- [ ] **Step 3: Update the project files.** Run `scripts/check.sh`, `lab selftest` and `lab try --all`. Expected: all pass.
- [ ] **Step 4: Ask Zkaria how the final review is done** (a fresh reviewer agent, or by the author), then fix what it finds, each with a failing test first.
- [ ] **Step 5: STOP. Show the diff and the output; wait for OK.**
- [ ] **Step 6: Commit** `docs(v2): add the guide to the lab`. Push and open the pull request only when Zkaria says so.

---

# Second pull request: the other 78 recipes

Branch `v2-phase-4-recipes`, from `main` after the first merge.

### Task 11 to Task 21: One category each

| Task | Category | New | Task | Category | New |
|---|---|---|---|---|---|
| 11 | services | 9 | 17 | time | 3 |
| 12 | web | 5 | 18 | resources | 5 |
| 13 | access | 9 | 19 | disk | 10 |
| 14 | startup | 5 | 20 | network | 10 |
| 15 | ssh | 3 | 21 | hardware | 10 |
| 16 | packages | 9 | | | |

**Files, each time:** Create the category's files in `v2/data_engine/faults/`; Modify `catalog.json`, `tested.json`.

- [ ] **Step 0, only in Task 11: Look for stage props** in the 22 recipes: open each broken machine and look with the read-only commands for traces that show a staged problem. Write a rule for the guide, correct the recipes it applies to, and prove them again with `--record`. (Zkaria, 2026-12-24)
- [ ] **Step 1: Propose the round:** for each type one line with the scene, how it breaks, the known fix, and what a careless fix would damage (`keep`). Ask open questions as choices. Wait for OK.
- [ ] **Step 2: Write the recipes** by the rules in the guide and the design's §13. Training types have 9 variants. Benchmark types have 3 or 4: the 19 new ones need 6 with 4 and 13 with 3; `CHECKLIST.md` keeps the count.
- [ ] **Step 3: Build the image again** if there are new packages.
- [ ] **Step 4: Run them** and look at each broken machine with `linux-ai observe`, as in Task 7.
- [ ] **Step 5:** `lab try --category <category> --record`. Expected: every variant passes twice.
- [ ] **Step 6: STOP. Show the table of what broke and what surprised; wait for OK.**
- [ ] **Step 7: Commit** `feat(v2): add the <category> recipes, tested in VMs`

### Task 22: All 100, and the wrap-up

**Files:** Modify `v2/docs/fault-catalog.md`, `v2/README.md`, `CLAUDE.md`, `plan/CHECKLIST.md`, `plan/2026-12-07-linux-ai-v2-design.md`, `plan/diagrams/04-roadmap.svg`; Test `v2/tests/test_fault_files.py`.

- [ ] **Step 1: Write the failing test** `test_every_type_is_tested`: all 100 have the status `tested`, and the benchmark has exactly 100 cases.
- [ ] **Step 2: Build both images from nothing,** then `lab try --all`. Expected: every variant of all 100 types passes twice. Rough estimate: 2 to 4 hours, in the background.
- [ ] **Step 3: Update the project files.** `scripts/check.sh` passes.
- [ ] **Step 4: Final review,** done as Zkaria chooses.
- [ ] **Step 5: STOP. Show the diff and the output; wait for OK.**
- [ ] **Step 6: Commit** `docs(plan): mark Phase 4 done`. Push and open the pull request only when Zkaria says so.
