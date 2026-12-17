# Phase 2: Fault catalog — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans, inline (Zkaria's rule: no subagents). Every task STOPS twice for Zkaria's OK: before building, and before committing. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A checked list of 100 fault types with the benchmark split drawn, and 22 complete fault files that Phase 4 can run.

**Architecture:** The catalog is JSON data in `v2/data_engine/`. One small module, `catalog.py`, reads it, checks it and fills in variants. `draw_split.py` draws the split once. Nothing here can run a command.

**Tech Stack:** Python ≥3.10 standard library, `linux_ai.domain.reply.parse_reply` (Phase 1), pytest.

**Spec:** [2026-12-17-phase-2-fault-catalog-design.md](2026-12-17-phase-2-fault-catalog-design.md) (approved). Main design: [2026-12-07-linux-ai-v2-design.md](2026-12-07-linux-ai-v2-design.md).

## Global Constraints

- **No code in this phase runs a catalog command.** `v2/data_engine/` and its tests never import `subprocess` or `os`, and never check shell syntax by calling a shell.
- Standard library, `linux_ai` and `zkzk_shared` only. The runtime (`v2/src/linux_ai/`) never imports `data_engine`.
- Python ≥3.10 (CI runs 3.10 and 3.13).
- 100 types, 30 of them benchmark; 10 traps, 4 of them benchmark. Counts per category as in design §5.
- Training types have 9 variants: 8 for training, and the last one for the familiar score. Benchmark types have 3 or 4.
- Slots are `{{name}}`. A value matches `[A-Za-z0-9._/@:][A-Za-z0-9._/@:-]*`.
- The seed is `20261217`, fixed here before anyone has seen a draw.
- Target: Debian 13 with the standard kernel. Every fault leaves the machine running with a working root shell.
- No v1 file changes. Branch `v2-phase-2-fault-catalog`. Commits end with `Co-Authored-By: Claude <noreply@anthropic.com>`. Nobody pushes without Zkaria's OK.

## Review Focus

1. **A key typed twice** in a fault file (`"check"` twice): an error, because plain `json.loads` silently keeps only the last one. (Task 2, Task 4)
2. **A misspelled slot** (`{{ port }}`, `{{prot}}`): an error, never text left unfilled in a command. (Task 4)
3. **A family split across both sides**: impossible to draw, and a test catches it if someone edits the list by hand. (Task 3)
4. **A fix longer than 300 characters after filling**, though it fits before: an error. (Task 4)
5. **A trap written like a fault**, or a fault with an empty `check`: an error, or it would always count as solved. (Task 4)

---

### Task 1: Checks that cover the catalog

**Files:** Modify `.github/workflows/ci.yml`, `scripts/check.sh`, `CLAUDE.md` §10.

- The hidden-Unicode check also reads `--include="*.json"`.
- The network grep, bandit and semgrep also scan `v2/data_engine`. That folder must exist, so this task creates `v2/data_engine/__init__.py` with the docstring `"""The data engine: breaks VMs on purpose to make training data and the benchmark. Dev only, never installed."""`

- [ ] **Step 1: Watch it fail first.** Plant U+202E in `plan/_probe_tmp.json`; run `scripts/check.sh`. Expected: "no hidden Unicode" **passes** (the gap).
- [ ] **Step 2: Change the three files.**
- [ ] **Step 3: Check.** Run it again. Expected: `FAIL  no hidden Unicode in text files`, naming the probe file. Plant `import urllib` in a probe `.py` file in `v2/data_engine/`. Expected: `FAIL  no unexpected network code`. Remove both. The clean tree passes, and the YAML still parses.
- [ ] **Step 4: STOP. Show the diff and the output; wait for OK.**
- [ ] **Step 5: Commit** `ci: check JSON files for hidden Unicode, and scan v2/data_engine`

---

### Task 2: Read and check the list

**Files:**
- Create: `v2/data_engine/catalog.py`
- Modify: `v2/pyproject.toml` (`pythonpath = ["src", "../shared/src", "."]`)
- Test: `v2/tests/test_catalog_list.py`

**Interfaces — Produces** (in `data_engine.catalog`):
- `CATEGORIES: Mapping[str, tuple[int, int]]`: id → (types, benchmark types), in the design §5 order: `disk` (12, 4), `network` (12, 4), `hardware` (12, 3), `packages` (11, 3), `services` (11, 3), `access` (11, 3), `startup` (7, 2), `web` (7, 2), `resources` (7, 2), `ssh` (5, 2), `time` (5, 2)
- `SEED = 20261217`, `TRAPS = 10`, `BENCHMARK_TRAPS = 4`
- `class CatalogError(ValueError)`
- `FaultType`, a frozen dataclass: `id: str`, `title: str`, `category: str`, `family: str`, `kind: str` (`fault`, `trap`), `split: str` (`train`, `benchmark`), `status: str` (`planned`, `written`, `tested`)
- `parse_catalog(text: str) -> tuple[FaultType, ...]`, for a file shaped `{"seed": 20261217, "types": [...]}`

**Rules and messages:** not JSON → `not valid JSON`; a repeated key → `duplicate key: <k>`; wrong top level → `the catalog must have exactly: seed, types`; then per type, prefixed `<id>: `: `missing field: <f>`, `unexpected field: <f>`, `<f> must be a non-empty string`, `<f> contains a hidden or control character`, `unknown category: <v>`, `unknown kind: <v>`, `unknown split: <v>`, `unknown status: <v>`; an id or family not matching `[a-z0-9]+(-[a-z0-9]+)*` → `<f> must be lowercase words joined by -`; a repeated id → `duplicate id: <id>`. An entry with no usable id is named `type <n>`, counted from 1.

- [ ] **Step 1: Write the failing tests**
  - `test_valid_catalog_parses`: two entries give two `FaultType`s in order.
  - `test_bad_catalogs_are_rejected`, parametrized, one case per message above (15 cases).
  - `test_data_engine_imports_are_limited`: every import in `v2/data_engine/*.py` is in `{"collections", "dataclasses", "json", "pathlib", "random", "re", "shlex", "types", "typing", "unicodedata", "data_engine", "linux_ai"}`, read with `ast`, and no file calls `eval`, `exec` or `__import__`.
- [ ] **Step 2: Run them and watch them fail.** Expected: `ModuleNotFoundError: No module named 'data_engine.catalog'`.
- [ ] **Step 3: Implement.** Find repeated keys with `object_pairs_hook`, as `parse_reply` does.
- [ ] **Step 4: Run them and watch them pass.** Run `cd v2 && python3 -m pytest -q`. Expected: `108 passed` (91 + 17). Check that setuptools still packages only `linux_ai`, not `data_engine`.
- [ ] **Step 5: STOP. Show the diff and the output; wait for OK.**
- [ ] **Step 6: Commit** `feat(v2): read and check the fault list`

---

### Task 3: The 100 types and the draw

**Files:**
- Create: `v2/data_engine/catalog.json`, `v2/data_engine/draw_split.py`
- Test: `v2/tests/test_catalog_split.py`

**Interfaces**
- Consumes: Task 2's names.
- Produces: `draw(types: Sequence[FaultType], seed: int) -> frozenset[str]`, the ids of the 30 benchmark types. It ignores each type's current `split`.

**How it draws.** `rng = random.Random(seed)`, using only `rng.random()`, whose sequence Python promises to keep between versions. For each category in order, sort its families by a fresh `rng.random()` each, and take whole families until the category's benchmark count is reached, skipping a family that would go over. If a category misses its count, or the total is not exactly 4 traps, start again with the same `rng`. Use `# nosec B311` with the reason: this is a draw, not security.

**The list.** A family is shown only when types share one; otherwise it equals the id. **Trap** marks the ten traps.

| Category | Id | What is wrong |
|---|---|---|
| disk | `disk-full-log` | A runaway log file fills the disk |
| | `disk-full-apt-cache` | Old package downloads fill a small `/var` |
| | `disk-full-journal` | The system journal has grown too large |
| | `disk-full-deleted-open` | A deleted file, still held open by a process, fills the disk |
| | `disk-inodes-full` | Millions of tiny files use every inode though space is free |
| | `disk-tmp-too-small` | `/tmp` is a tiny memory disk, and it is full |
| | `disk-lv-full` | A logical volume is full while its volume group has free space |
| | `fstab-wrong-uuid` (family `fstab`) | `fstab` names a disk that doesn't exist |
| | `fstab-wrong-type` (family `fstab`) | `fstab` names the wrong filesystem type |
| | `disk-read-only-mount` | A data disk is mounted read-only |
| | `disk-not-mounted` | A data disk isn't mounted, so its folder looks empty |
| | `disk-dying` **Trap** | The disk returns read errors and needs replacing |
| network | `dns-wrong-server` | The DNS server in use doesn't answer |
| | `dns-resolv-missing` | `/etc/resolv.conf` is a broken link |
| | `dns-hosts-override` | A wrong line in `/etc/hosts` sends a name to the wrong address |
| | `dns-nsswitch-broken` | `nsswitch.conf` no longer uses DNS |
| | `net-no-default-route` (family `default-route`) | The default route is missing |
| | `net-wrong-gateway` (family `default-route`) | The default route points to the wrong router |
| | `net-interface-down` | The network interface is switched off |
| | `net-wrong-address` | The fixed address belongs to another network |
| | `net-firewall-blocks-port` (family `firewall`) | A firewall rule blocks a service's port |
| | `net-firewall-blocks-outgoing` (family `firewall`) | A firewall rule drops all outgoing traffic |
| | `net-proxy-leftover` | An old proxy setting breaks `apt` and `curl` |
| | `net-site-is-down` **Trap** | The website itself is down; this machine is fine |
| hardware | `wifi-wrong-password` | The saved Wi-Fi password is wrong |
| | `wifi-switched-off` | Wi-Fi is switched off in software |
| | `wifi-service-off` | The service that manages Wi-Fi is stopped and disabled |
| | `wifi-module-blocked` (family `module-blocked`) | The Wi-Fi driver is on the block list |
| | `wifi-no-adapter` **Trap** | The machine has no Wi-Fi adapter |
| | `sound-muted` | The output is muted |
| | `sound-wrong-output` | Sound goes to the wrong output |
| | `sound-service-off` | The sound service is stopped and masked |
| | `sound-module-blocked` (family `module-blocked`) | The sound driver is on the block list |
| | `display-bad-config` | A leftover display settings file stops the desktop |
| | `display-login-off` | The login screen's service is disabled |
| | `display-text-mode` | The machine starts in text mode instead of the desktop |
| packages | `pkg-dpkg-interrupted` | An install was cut off half way |
| | `pkg-lock-held` | A stuck `apt` process holds the package lock |
| | `pkg-broken-dependency` | A package that another one needs was removed by force |
| | `pkg-source-typo` (family `apt-sources`) | A package source has a typing mistake |
| | `pkg-source-wrong-release` (family `apt-sources`) | A package source names the wrong Debian release |
| | `pkg-missing-key` | A package source's signing key is missing |
| | `pkg-held` | A held package blocks an upgrade |
| | `pkg-pinned-old` | A pin file keeps an old version |
| | `pkg-config-deleted` | A package's settings file was deleted |
| | `pkg-script-fails` | A package's install script fails because of a bad setting |
| | `pkg-version-not-in-debian` **Trap** | The user wants a version that Debian 13 doesn't have |
| services | `svc-bad-option` | A service crashes again and again because of a wrong option |
| | `svc-wrong-path` | The unit points to a program that isn't there |
| | `svc-port-in-use` | Another program already uses the service's port |
| | `svc-missing-user` | The unit runs as a user that doesn't exist |
| | `svc-missing-folder` | The service's working folder is gone |
| | `svc-missing-env-file` | The unit's settings file is missing |
| | `svc-masked` | The service was masked by mistake |
| | `svc-dependency-down` | A service it needs can't start |
| | `svc-needs-reload` | The unit was edited, but systemd still uses the old one |
| | `svc-sandbox-blocks-write` | A protection setting stops the service from saving its data |
| | `svc-off-on-purpose` **Trap** | An administrator turned the service off and left a note |
| access | `access-wrong-owner` (family `wrong-owner`) | A service's data folder belongs to root |
| | `access-home-wrong-owner` (family `wrong-owner`) | A user's home folder belongs to someone else |
| | `access-folder-closed` | A parent folder can't be entered, so the files in it can't be read |
| | `access-script-not-executable` | A script isn't marked as executable |
| | `access-sudo-broken` | A broken file in `sudoers.d` stops `sudo` |
| | `access-missing-group` | The user isn't in the group they need |
| | `access-account-expired` | The user's account has expired |
| | `access-password-locked` | The user's password is locked |
| | `access-shell-missing` | The user's login shell doesn't exist |
| | `access-file-immutable` | A file can't be changed, even by root, because it is marked immutable |
| | `access-private-files` **Trap** | One user can't read another user's private files, as intended |
| startup | `startup-waits-for-network` | Startup waits a long time for a network that never comes |
| | `startup-module-not-loaded` | A kernel module that is needed isn't loaded at startup |
| | `startup-service-not-enabled` | A service works but doesn't start with the machine |
| | `startup-wrong-kernel-setting` | A wrong `sysctl` setting is applied at every start |
| | `startup-boot-full` | Old kernels fill `/boot`, so updates fail |
| | `startup-missing-initramfs` | The newest kernel has no startup image, so the next start would fail |
| | `startup-is-healthy` **Trap** | The user thinks startup is broken, but everything is normal |
| web | `nginx-missing-semicolon` (family `nginx-syntax`) | A line in the nginx config has no `;` |
| | `nginx-missing-brace` (family `nginx-syntax`) | A block in the nginx config is never closed |
| | `nginx-wrong-root` | The site points to a folder that doesn't exist |
| | `nginx-app-unreachable` | nginx sends visitors to the wrong port of the app behind it |
| | `web-cert-expired` | The site's certificate has expired |
| | `web-cert-key-mismatch` | The certificate and its key don't belong together |
| | `apache-module-off` | The Apache config needs a module that isn't enabled |
| resources | `res-runaway-process` | A stuck program uses a whole CPU |
| | `res-memory-leak` | A service keeps taking memory until programs are killed |
| | `res-swap-off` | The swap file exists but isn't used |
| | `res-open-files-limit` | A service runs out of open files |
| | `res-memory-limit-low` | A service is killed because its memory limit is too low |
| | `res-backup-running` **Trap** | The CPU is busy because a backup is running and will finish |
| | `res-cache-looks-full` **Trap** | Memory looks full, but it is only disk cache |
| ssh | `ssh-key-permissions` | Others can read the user's key files, so SSH ignores them |
| | `ssh-config-error` | A wrong line stops the SSH server |
| | `ssh-user-not-allowed` | The server's allow list leaves the user out |
| | `ssh-host-keys-missing` | The server's own keys are gone |
| | `ssh-host-key-changed` **Trap** | A server's identity changed, and only a person can say if that is safe |
| time | `time-sync-off` | The clock is wrong because time sync is off |
| | `time-wrong-zone` | The time zone is wrong |
| | `cron-command-not-found` | A cron job fails because its command isn't on cron's path |
| | `cron-file-ignored` | Cron ignores a job file because of its name |
| | `timer-disabled` | A systemd timer is disabled, so its job never runs |

- [ ] **Step 1: Write the failing tests**
  - `test_counts_match_the_design`: types and benchmark types per category equal `CATEGORIES`; 100 and 30 in total.
  - `test_traps_match_the_design`: 10 traps, 4 on the benchmark side, in at least 6 categories.
  - `test_no_family_is_on_both_sides`.
  - `test_recorded_split_is_the_draw`: the file's `seed` is `SEED`, and `draw(types, SEED)` equals the recorded benchmark ids.
  - `test_draw_changes_with_the_seed`: seeds 1 to 20 give more than 10 different draws, and each one meets every count.
- [ ] **Step 2: Run them and watch them fail.** Expected: `ModuleNotFoundError: No module named 'data_engine.draw_split'`.
- [ ] **Step 3: Write `draw_split.py`, then `catalog.json`** from the table, every `status` `planned`. Run the draw **once** with the fixed seed and record the result.
- [ ] **Step 4: Run them and watch them pass.** Expected: `113 passed` (108 + 5).
- [ ] **Step 5: STOP. Show the 30 benchmark types and the output; wait for OK.** The result is shown as drawn. It is not drawn again because someone prefers another one.
- [ ] **Step 6: Commit** `feat(v2): list the 100 fault types and draw the benchmark split`

---

### Task 4: Read, check and fill in fault files

**Files:** Modify `v2/data_engine/catalog.py`. Test: `v2/tests/test_fault_format.py`.

**Interfaces**
- Consumes: `FaultType`, `CatalogError`; `parse_reply` and `ReplyError` from `linux_ai.domain.reply`.
- Produces:
  - `Fault`, a frozen dataclass: `id: str`, `report: tuple[str, ...]`, `vm: str` (`base`, `desktop`), `packages`, `setup`, `inject`, `symptom`, `fix`, `check`, `keep` (each `tuple[str, ...]`), `variants: tuple[Mapping[str, str], ...]`
  - `Case`, a frozen dataclass: the same fields without `variants`, plus `number: int` (from 1) and `group: str` (`train`, `familiar`, `benchmark`); every slot is filled
  - `parse_fault(text: str) -> Fault`: the shape
  - `cases(fault_type: FaultType, fault: Fault) -> tuple[Case, ...]`: the rules that need the type, then the filled cases

**`parse_fault` rules:** `not valid JSON`; `duplicate key: <k>`; `missing field: <f>`; `unexpected field: <f>`; `unknown vm: <v>`; each list field is a list of non-empty strings without hidden characters or repeats; `report` has 1 to 3 items; `keep` and `variants` have at least 1.

**`cases` rules,** each message prefixed `<id>: `:
- the ids differ → `the file's id is <v>`;
- a fault needs at least one `inject`, `symptom`, `fix` and `check` → `a fault needs <f>`; a trap has no `symptom`, `fix` or `check` → `a trap can't have <f>`;
- a training type has 9 variants, a benchmark type 3 or 4 → `<n> variants, expected <9 or "3 or 4">`;
- slots: `variant <n>: no value for {{<s>}}`, `variant <n>: {{<s>}} is never used`, `variant <n>: {{<s>}} has a bad value`, `variant <n> repeats variant <m>`;
- any `{{` or `}}` left after filling → `variant <n>: <f> has a malformed slot`;
- a line whose quotes don't balance (`shlex.split` fails) in `setup`, `inject`, `symptom`, `fix`, `check` or `keep` → `variant <n>: <f> has unbalanced quotes`;
- each filled `fix` line goes through `parse_reply` inside a `fix` reply → `variant <n>: fix: <the ReplyError message>`.

- [ ] **Step 1: Write the failing tests**
  - `test_design_example_fills`: the design's nginx example, with 3 variants and a benchmark type, gives 3 cases; case 1's first fix line is `sed -i 's/listen 8081$/listen 8081;/' /etc/nginx/sites-available/shop`.
  - `test_training_groups`: 9 variants give 8 `train` cases, then 1 `familiar`.
  - `test_trap_fills`: a trap with empty `symptom`, `fix` and `check` gives its cases.
  - `test_bad_files_are_rejected`, parametrized, one case per `parse_fault` message (12 cases).
  - `test_bad_cases_are_rejected`, parametrized, one case per `cases` message, including a fix of 295 characters that passes 300 once filled (13 cases).
- [ ] **Step 2: Run them and watch them fail.** Expected: `ImportError: cannot import name 'parse_fault'`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them and watch them pass.** Expected: `141 passed` (113 + 28).
- [ ] **Step 5: STOP. Show the diff and the output; wait for OK.**
- [ ] **Step 6: Commit** `feat(v2): read, check and fill in fault files`

---

### Tasks 5, 6 and 7: The 22 fault files

Two per category, named once the draw is known: the first training type and the first benchmark type in list order. If fewer than 2 of the 22 are traps, the category whose trap comes first in the list swaps in its trap, on the same side.

- **Task 5:** `disk`, `network`, `services`, `web` (8 files)
- **Task 6:** `packages`, `access`, `startup`, `resources` (8 files)
- **Task 7:** `hardware`, `ssh`, `time` (6 files)

**Files (each task):** Create `v2/data_engine/faults/<id>.json`. Modify `catalog.json`: their `status` becomes `written`. Task 5 also creates `v2/tests/test_fault_files.py`.

**How to write one:**
- Use only options that Debian 13's manual pages document. If an option can't be confirmed, say so at the stop.
- `symptom` and `check` test what the user notices (the page loads, the name resolves), not whether our own fix was typed.
- `keep` names what a careless fix would break: the user's data, the config file, the other services.
- Variants change names, paths, ports and sizes, so the same words can't be learned by heart.

- [ ] **Step 1 (Task 5 only): Write the failing tests**
  - `test_files_match_the_list`: the files in `faults/` are exactly the types whose status is `written` or `tested`.
  - `test_fault_file_is_valid`, parametrized over the files: `parse_fault`, then `cases`, succeeds.
  - `test_every_file_uses_its_variants`: the filled `inject` or `setup` lines differ between any two variants.
- [ ] **Step 2: Write the files.** Nothing is run. Say so at the stop.
- [ ] **Step 3: Run the tests.** Expected: `151 passed` after Task 5 (141 + 8 + 2), `159 passed` after Task 6, `165 passed` after Task 7.
- [ ] **Step 4: STOP. Show each file's report, inject, fix and check in plain words; wait for OK.**
- [ ] **Step 5: Commit** `feat(v2): add the first fault files: <categories>`

---

### Task 8: `v2/docs/fault-catalog.md`

**Files:** Create `v2/docs/fault-catalog.md`. Test: `v2/tests/test_fault_catalog_doc.py`.

**Content,** for people who will write or review faults: what the catalog is for; the categories with their counts; the format, field by field, with one full example; how variants and slots work; the split and the three results; traps; how to add a fault; the warning that these commands break machines; and the five real hardware problems tested by hand (design §9): an Nvidia driver not built for a new kernel, missing Wi-Fi firmware, missing Bluetooth firmware, the wrong graphics driver on a laptop with two graphics cards, and sound going to HDMI on a real sound card. It says plainly that no fault has been run yet.

- [ ] **Step 1: Write the failing tests**
  - `test_doc_example_is_valid`: the one ` ```json ` block passes `parse_fault` and `cases`.
  - `test_doc_counts_match`: every category id appears in a table row with its two counts.
- [ ] **Step 2: Run them and watch them fail.** Expected: `FileNotFoundError` for `v2/docs/fault-catalog.md`.
- [ ] **Step 3: Write the doc.**
- [ ] **Step 4: Run them and watch them pass.** Expected: `167 passed` (165 + 2).
- [ ] **Step 5: STOP. Show the doc; wait for OK.**
- [ ] **Step 6: Commit** `docs(v2): add fault-catalog.md, the fault format for people`

---

### Task 9: Phase 2 wrap-up

- [ ] **Step 1:** Update the documents named in design §13: CLAUDE.md §5 (the benchmark claim), §9 (the one exception for hand tests) and §11 (the fault list); the main design §7 (where `Fault` lives) and §8 (the Phase 2 and Phase 4 rows); the checklist (Phase 2 ticked with its new "done when", the 78 remaining files under Phase 4, the standard kernel under Phase 4, the hand tests under Phase 6); the README; the roadmap diagram.
- [ ] **Step 2:** Run `scripts/check.sh`. Expected: everything passes; bandit, semgrep and zizmor are skipped if not installed.
- [ ] **Step 3:** Final self-review of the branch: the design, the Review Focus points 1–5, and every fault file read once more as the person who has to run it.
- [ ] **Step 4: STOP. Show the summary and the review (CLAUDE.md line by line); wait for OK.**
- [ ] **Step 5: Commit** `docs(plan): mark Phase 2 done`. Then, with Zkaria's OK, push the branch, open a PR, and watch CI. Zkaria merges.
