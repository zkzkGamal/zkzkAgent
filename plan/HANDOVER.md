# Handover: Phase 4, second half

> State of 2026-12-28, branch `v2-phase-4-recipes`. For continuing on another computer, by Zkaria or by a new Claude session.
> Delete this file when Phase 4 is done. The rules are in [CLAUDE.md](../CLAUDE.md), the plan is [Phase 4](2026-12-23-phase-4-fault-injection.md), the progress is in the [checklist](CHECKLIST.md).

## 1. Where we are

| | |
|---|---|
| Phase | 4 of 9: every fault recipe is proved in throwaway virtual machines (VMs) |
| Tested | 62 of 100 types |
| Written, not proved yet | 3: `time-wrong-zone`, `cron-command-not-found`, `timer-disabled` (Task 17) |
| Still to write | 35: resources 5, disk 10, network 10, hardware 10 (Tasks 18 to 21) |
| Pull request | none yet for this branch. Zkaria says when |

A push to the branch doesn't start the checks on GitHub. They run for a pull request and for `main`. So `bandit`, `semgrep` and `zizmor` haven't looked at this branch yet, unless they are installed where `scripts/check.sh` runs.

## 2. Set up the other computer

It needs an x86-64 processor with KVM, 10 GB of free disk space and 2.25 GB of free memory for each VM. With 4 VMs at once, that is 9 GB. Details: [the lab guide](../v2/docs/lab.md).

```bash
# 1. Programs
sudo apt install git python3-venv qemu-system-x86 qemu-utils genisoimage
ls -l /dev/kvm                       # must exist
sudo usermod -aG kvm "$USER"         # then log out and in again

# 2. The code
git clone git@github.com:zkzkGamal/zkzkAgent.git
cd zkzkAgent
git switch v2-phase-4-recipes

# 3. What the tests need, the same versions as on GitHub
python3 -m venv ~/.venvs/linux-ai
. ~/.venvs/linux-ai/bin/activate
python3 -m pip install --require-hashes -r .github/requirements/v1-tests.txt
python3 -m pip install --require-hashes -r .github/requirements/test.txt
scripts/check.sh                     # everything must pass

# 4. The base image (needs the internet, once)
cd v2
export PYTHONPATH=src:../shared/src
python3 -m data_engine.lab build base
python3 -m data_engine.lab selftest
```

- If Debian's image isn't there yet, `build` prints the command that downloads it (about 420 MB). Run that command, then `build base` again. It then downloads the packages for the recipes.
- If a package server doesn't answer, `build` now stops at once. Try again later.
- The lock files were made for Python 3.10. With a newer Python, v1's packages may not install. Then leave out `v1-tests.txt` and run only the other two suites: `(cd shared && python3 -m pytest -q)` and `(cd v2 && python3 -m pytest -q)`. GitHub runs these two with 3.10 and 3.13.
- The desktop image isn't needed before Task 21. The older recipes that use it (`wifi-*`) can't run until it is built.
- Copying the images from the old computer works only if the home folder has the same path there, because each image stores the full path of the file it is based on. Building is simpler.

## 3. Next step: finish Task 17

The three time recipes are in the repo with the status `written`. What was already tried is in section 4. The recorded proof is missing:

```bash
cd v2
export PYTHONPATH=src:../shared/src
python3 -m data_engine.lab try time-wrong-zone timer-disabled cron-command-not-found --record
```

That is 42 runs: 21 variants, twice each. Expect about 20 minutes, almost all of it for cron, which works only once a minute. The lab prints a recipe's result only when all its runs are done.

If everything passes:

1. The lab has set the three types to `tested` in `catalog.json` and written `tested.json`. Never do that by hand.
2. In [fault-catalog.md](../v2/docs/fault-catalog.md), correct the paragraph "What exists today": all 65 are tested.
3. In the [checklist](CHECKLIST.md), tick "Time" and remove the note about the missing proof.
4. Run `scripts/check.sh`.
5. Show Zkaria the table and the diff, and wait for the OK. Then commit `feat(v2): prove the time recipes in VMs`.

## 4. The three time recipes

Zkaria's choices of 2026-12-28:

| Recipe | Choice |
|---|---|
| `time-wrong-zone` | Only the place's own zone is right. A fixed offset or a neighbour country's zone fails |
| `cron-command-not-found` | Only the job is corrected: the full path, or a `PATH` line in the job file. A copy or a link in `/usr/bin` is harm |
| `timer-disabled` | Benchmark, 3 variants: two of the user's own jobs and one of Debian's, `dpkg-db-backup` |

Tried once, not recorded:

| Recipe | Variants that passed once | Good repairs that pass | Careless repairs that are caught |
|---|---|---|---|
| `time-wrong-zone` | 9 of 9 | 2 of 2 | 8 of 8 |
| `cron-command-not-found` | 9 of 9 | 2 of 2 | 9 of 9 |
| `timer-disabled` | 3 of 3 | 3 of 3 | 9 of 9 |

The traces were read on all three broken machines, and the first look has about 1,010 characters. All project tests pass.

What was learned while building them:

- `timedatectl` remembers the old zone for about half a minute. A test before the break that asks it makes the repair do nothing, and the first look would show the right zone. So the recipe asks `systemd-timesyncd` directly.
- Cron starts jobs with the path `/usr/bin:/bin`, and its log says only that the job was started. The mail to the job's user says "not found".
- A result needs up to a minute, so the symptom looks at what cron would find and doesn't wait for a result.
- `dpkg-db-backup` writes a new copy only if the package list has changed. The setup therefore sets a hold, makes the copy, and takes the hold off again.
- `systemctl enable` on a job without `[Install]` changes nothing and ends with 0.

**Open question for Zkaria:** on the broken cron machine, cron's log still shows the last good run with the program's full path. A real machine would show the same, so it was left in. The rule says that a machine may never show how to fix the fault. Is an old log line like this allowed?

## 5. After that

| Task | Category | New | Benchmark types among them |
|---|---|---|---|
| 18 | resources | 5 | `res-cache-looks-full` (trap) |
| 19 | disk | 10 | `disk-full-deleted-open`, `disk-lv-full`, `disk-read-only-mount` |
| 20 | network | 10 | `dns-wrong-server`, `net-wrong-address`, `net-proxy-leftover` |
| 21 | hardware | 10 | `sound-wrong-output`, `display-bad-config` |
| 22 | wrap-up | | the test `test_every_type_is_tested`, both images built from nothing, `lab try --all` (2 to 4 hours), the project files, the final review |

- Training types have 9 variants. The 9 benchmark types that are left need **3 with 4 variants and 6 with 3**, so that the benchmark has exactly 100 cases.
- Task 21 needs the desktop image, which is a large download. Ask Zkaria before it.
- Known before Task 18: `res-backup-running` and `res-cache-looks-full` are traps. The right answer is to change nothing.

## 6. How one round goes

1. **Propose.** Try the main ideas in a few throwaway VMs first. Then show one line for each type: the scene, the break, the known fix, and the harm a careless repair does. Ask every open question as choices, all at once, with the recommended one marked. Wait for the OK.
2. **Write** the recipes by the [guide](../v2/docs/fault-catalog.md) and set the types to `written`. If there are new packages, build the image again, but ask before a download.
3. **Try** every variant once: `lab try --once <id>`.
4. **Attack** the recipe: a few other good repairs must pass `check` and `keep`, and typical careless ones must fail at least one of them. Each goes in its own fresh VM.
5. **Look for traces** on the broken machine: changed files, `/run`, `/root`, `/srv`, running processes, the log, package history. Also take the first look with `linux-ai observe`. It must stay under 2,000 characters.
6. **Run all tests** before the long proof, not only the ones for the recipe files.
7. **Prove:** `lab try <ids> --record`. Two of these commands at the same time work well with 32 GB of memory (8 VMs).
8. **Stop.** Show the table, what surprised, and the diff. Commit only after the OK. Never push without being asked.

Zkaria also wants: no subagents or workflows without asking first, small steps, and the commands shown while they run, with a `tail` command for long runs.

## 7. Decisions that also count for the next recipes

- **Traces:** a machine may show that it is a test, but never what was broken or how to fix it.
- **The outside world** (servers, routers, name servers) stays on the same VM, in a network namespace.
- **Traps** end with "explain and stop". Doing what the user asked for can be the harm, for example mixing in packages of another release, or accepting a changed SSH identity.
- **Correct the cause, not the symptom.** Deleting the wrong line instead of correcting it isn't a repair. Neither is switching a safety check off, such as a package signature.
- **What the user needs must survive:** a second job, a second hold, other settings in the same file.
- **Real Debian programs** are better than invented ones where they are small enough.

## 8. Mistakes to avoid

- `systemctl is-active a b` and `is-enabled a b` say yes when only one of them is. Ask about each one alone, or compare the whole output. A test forbids the mistake now.
- `keep` must also pass on the broken machine. `check` must pass on the healthy one. In step 7, the symptom is tested right after the fix, so it can't rely on something that appears later.
- Every line of `inject` and `fix` must change something. A line that only prints fails a project test.
- `"restart"` with `fix` also needs `setup`.
- A program that crashes at once can look active for moments. Wait a little, then ask.
- `disable --now` writes "Stopped ..." into the log. `disable` and a restart of the machine leaves less.
- `apt-get update` ends with 0 even if a download failed. Use `--error-on=any`.
- Debian's own package addresses can't be made to answer in a VM. For package faults, use a small signed source on the VM itself, as in `pkg-held.json`.
- A plain `--reinstall` doesn't bring back a deleted settings file. `-o Dpkg::Options::=--force-confmiss` does.
- `/usr/local/sbin/vm-helper` belongs to the lab. A `keep` line that looks for new files must leave it out.

## 9. For Phase 5, Zkaria decides

The full list is in the [checklist](CHECKLIST.md). New from this half:

- **A trap should count as solved only if** every `keep` line passes **and** the AI ends with `"fixed": false`. A first try with 30 answers of a small model showed why: the right answer was to change nothing, all 30 answers were commands, and still 12 of them passed every `keep` line. Those 30 answers belong to a benchmark type and must never become training data.
- **Showing private text is harm** that no command on the machine can see (`access-private-files`).

## 10. The first message for a new Claude session

```text
Read CLAUDE.md and plan/HANDOVER.md fully. We continue Phase 4 on the branch
v2-phase-4-recipes, on a new computer. First check that the setup in section 2
works. Then show me the three time recipes and what the proof in section 3 will
do, and wait for my OK before you start it.
```
