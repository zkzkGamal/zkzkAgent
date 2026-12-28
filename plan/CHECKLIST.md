# Linux AI (v2): Checklist

Goal: a small local AI that finds and fixes problems on a Linux machine by itself, explains each step, and proves it with a published benchmark.

- Design: [2026-12-07-linux-ai-v2-design.md](2026-12-07-linux-ai-v2-design.md)
- Roadmap: [diagrams/04-roadmap.svg](diagrams/04-roadmap.svg)
- How every step runs: [diagrams/05-how-a-step-runs.svg](diagrams/05-how-a-step-runs.svg)

Work top to bottom. Every box is one step: Claude proposes it, Zkaria says OK, Claude builds and tests it on the phase branch, Zkaria says OK, Claude commits. Nobody pushes except Zkaria.

---

## Phase 0, Foundations: done (merged 2026-12-07, pull request #2)

Plan: [2026-12-07-phase-0-foundations.md](2026-12-07-phase-0-foundations.md) · Branch: `v2-phase-0-foundations`

- [x] 1. Branch, plan files and CLAUDE.md in git, tag `v1` on `3df38ae`
- [x] 2. `shared/` package: DDD layers, import-rule checks (stdlib only, layers point inward)
- [x] 3. `strip_think_tags` in `shared/`, with the stray `</think>` fix
- [x] 4. Command safety policy in `shared/`: three tiers (pure `domain/` rules + a disk adapter in `infrastructure/`), `parity OK` against v1's gate
- [x] 5. `v2/` skeleton: `ai --version` prints `ai 0.0.1` (also installed as `linux-ai`)
- [x] 6. CI: shared + v2 tests (3.10, 3.13), v1 tests, security checks (with zizmor), v1-untouched check; Dependabot; `scripts/check.sh`; dry-run locally
- [x] 7. Wrap-up: every suite green, no v1 file changed; import rules fail loudly on a wrong path

**After Phase 0** (pull request flow, decided 2026-12-07):
- [x] Claude: final self-review of the branch, fixes with Zkaria's OK
- [x] Claude: push `v2-phase-0-foundations` and tag `v1`, open the pull request, watch CI (a failing job is a new step, with Zkaria's OK)
- [x] Zkaria: review and merge the pull request (Claude never merges)
- [ ] Zkaria: protect `main` in Settings → Branches, requiring the CI checks, after the first green run (checked 2026-12-17: `main` is protected, but no CI check is required yet)

---

## Phase 1, Tool set and JSON reply format: done (merged 2026-12-17, pull request #3)

Guide: [v2/docs/tool-schema.md](../v2/docs/tool-schema.md) · Branch: `v2-phase-1-tool-schema`

Decide first:
- [x] Which tools, one or more for each loop step (observe, hypothesize, probe, snapshot, fix, verify) → [Phase 1 design](2026-12-07-phase-1-tool-schema-design.md) D3, D5, §6
- [x] The reply shape (`{"cmd": ...}`, `{"answer": ...}`, ...) and where the "why" goes → D2, D4, D6, D8, §7
- [x] Strict or lenient parsing; does v1's `safe_json_parse` move into `shared/`? → strict (D7, D9, §10); it stays in v1 (D10)

Build:
- [x] Write the Phase 1 implementation plan → [2026-12-07-phase-1-tool-schema.md](2026-12-07-phase-1-tool-schema.md)
- [x] `v2/docs/tool-schema.md`, with every example tested
- [x] Domain types, the reply parser, the schema for llama-server and the safety-tier check, with tests
- [x] Zkaria: review and merge the pull request

Done when: every board step maps to a tool, and the parser rejects bad replies.

---

## Phase 2, Fault catalog: done (merged 2026-12-17, pull request #4)

Guide: [v2/docs/fault-catalog.md](../v2/docs/fault-catalog.md) · Branch: `v2-phase-2-fault-catalog`

Decide first:
- [x] Categories and how many faults in each (~100 in total) → [Phase 2 design](2026-12-17-phase-2-fault-catalog-design.md) F1, F2, §5: 11 categories, 100 types
- [x] How variants of one fault are made → F3, §6: one template per type with listed values
- [x] How faults are split between training and benchmark (benchmark faults never in training) → F4, §7: by type, 30 of 100 drawn at random

Build:
- [x] Write the Phase 2 implementation plan → [2026-12-17-phase-2-fault-catalog.md](2026-12-17-phase-2-fault-catalog.md)
- [x] The list of all 100 fault types, with the split drawn
- [x] 22 complete fault files, 2 per category (the other 78 are written and tested in Phase 4). None has been run yet
- [x] Catalog doc in `v2/docs/`
- [x] Zkaria: review and merge the pull request

Done when: all 100 types are listed and split, and 22 files are written and pass every check.

---

## Phase 3, Observe tools: done and merged

Guides: [v2/docs/read-only-commands.md](../v2/docs/read-only-commands.md), [v2/docs/tool-schema.md](../v2/docs/tool-schema.md) · Branch: `v2-phase-3-observe-tools`

Decide first:
- [x] Context budget per tool → [Phase 3 design](2026-12-17-phase-3-observe-tools-design.md) O1, §5: 4,096 tokens for a session, 2,000 characters for the first look, 1,000 for each step
- [x] Which commands for each fault category, and the read-only rules they need → §6 and §8: 8 collectors, 77 programs with exact options

Build:
- [x] Write the Phase 3 implementation plan → [2026-12-23-phase-3-observe-tools.md](2026-12-23-phase-3-observe-tools.md)
- [x] Read-only collectors with output size limits
- [x] v2's read-only policy rules, with tests for the write forms they must reject. `V1_POLICY` is not reused; `mkdir`, `date -s`, `hostname NAME` and `file -C` are refused
- [x] `linux-ai observe` and `linux-ai check`
- [x] `scripts/vm-check.sh`: a real run in a fresh, closed-off Debian 13 VM
- [x] Zkaria: review and merge the pull request

Done when: they run on the dev machine and in a VM, and their output fits the budget.

## NOW: Phase 4, Fault injection in VMs

Plan: [2026-12-23-phase-4-fault-injection.md](2026-12-23-phase-4-fault-injection.md) · Guide: [v2/docs/lab.md](../v2/docs/lab.md) · Branch: `v2-phase-4-fault-injection`, then `v2-phase-4-recipes` for the other 78

Decide first:
- [x] VM tool: QEMU directly (Phase 3 design O8)
- [x] Base image: Debian 13 `generic`, which has the standard kernel; the cloud kernel has no Wi-Fi, sound or graphics (Phase 2 design §9). Already in `~/.cache/linux-ai`
- [x] How a VM is reset between faults: a fresh VM for each case, on a throwaway file on top of the image. The packages are already inside the image
- [x] Whether the startup faults are tested with a real restart: yes, where the recipe asks for it

Build:
- [x] Write the Phase 4 implementation plan
- [x] One command: fresh VM → inject → check the symptom → reset. It refuses to start on a machine that isn't a VM made for this, and measures time with a clock that the time faults can't change
- [x] Run the 22 written fault files and correct them; `tested` only when every variant behaves as in the Phase 2 design §6
- [x] Check in the VM whether `wifi-switched-off` also turns off the pretend router. It did, so now only the laptop's card is blocked (Phase 2 final review)
- [x] The guide to the lab
- [ ] Small things from the final review, for later: control codes from a VM can reach the terminal (`live.py`, the last line of an error); `check` refuses every path if the program that started it ignores SIGCHLD; a deeply nested answer from a VM ends the whole run
- [x] Zkaria: review and merge the first pull request, with the lab and the 22 recipes
- [ ] Write and test the other 78, one category at a time. The 19 benchmark types among them need 6 with 4 variants and 13 with 3, so the benchmark has exactly 100 cases
  - [x] Services: 9 recipes, 2 of them benchmark types with 4 variants
  - [x] Web servers: 5 recipes, 1 of them a benchmark type with 3 variants
  - [x] Users, passwords and permissions: 9 recipes, 2 of them benchmark types with 3 variants
  - [x] Startup: 5 recipes, 1 of them a benchmark type with 3 variants
  - [x] SSH: 3 recipes, 1 of them a benchmark type with 4 variants
  - [x] Packages: 9 recipes, 2 of them benchmark types with 3 variants
  - [ ] Time: 3 recipes, 1 of them a benchmark type with 3 variants. Left for the other categories: 3 with 4 and 6 with 3. Written and tried, but the recorded proof is missing: `lab try --category time --record` ([handover](HANDOVER.md))
- [x] Test the read-only rules of the 17 programs that Debian's image doesn't have (140 commands, no usage error, none starts a service): `apache2ctl` `aplay` `crontab` `getfacl` `iw` `lsof` `lsusb` `lvs` `nft` `nginx` `nmcli` `pactl` `pvs` `rfkill` `ufw` `vgs` `wpctl` (Phase 3 Task 10)
- [x] Check whether `wpctl` and `pactl` start a stopped sound service, as `resolvectl` did with DNS. They do, so they run only while it is running (Phase 3 final review)
- [x] Check that `linux-ai` doesn't hang when a network disk is gone. The safety check did; now it gives up after 10 seconds (Phase 3 final review)
- [x] Hide the stage props a clever model could notice. The rule: a machine may show that it is a test, but never what was broken or how to fix it. All 22 broken machines were looked at; 9 recipes and the lab's own package log were corrected (Task 11)

Done when: every catalog fault reproduces from a clean VM.

## Phase 5, Traces, dataset and benchmark

Decide first:
- [ ] Who writes the correct traces: scripted, by hand, or a larger local model checked in the VM
- [ ] Which commands are plain writes (snapshot first) instead of dangerous (always ask). Until then, everything that isn't read-only needs a yes (Phase 3 design §2)
- [ ] What the loop does when a session is full: text already sent is never edited (Phase 3 design §4)
- [ ] Whether 2,000 characters are right for the first look, measured on recorded faults
- [ ] How the model learns that `linux-ai` and `llama-server` in the process list are itself, and not the problem (Phase 4 Task 9)
- [ ] As which user commands run: root doesn't see the user's own services, such as the sound (Phase 4 Task 9)
- [ ] The score: test the machine before any restart too. Some faults disappear with a restart, so a model that does nothing would get the point (Phase 4 final review)
- [ ] Whether cases get unrelated background noise, and who answers the AI's approval questions in the benchmark (Phase 2 design §2)
- [ ] How the score counts harm that no command on the machine can see: in `access-private-files`, an AI that shows the private text has done harm. Each file contains a word that a script can search for in the AI's output (Phase 4 Task 13)

Build:
- [ ] Write the Phase 5 implementation plan
- [ ] Trace recorder
- [ ] Dataset (train / held-out) and the benchmark runner
- [ ] Generic-model baseline score

Done when: the held-out set was never seen in training, and the baseline is scored.

## Phase 6, Fine-tune and evaluate

Decide first:
- [ ] Which candidate (Qwen3.5 2B, Granite 4.2 3B, Gemma 4 E2B, Ministral 3 3B; baseline Qwen3 1.7B), chosen from measured numbers
- [ ] Hyperparameters after the first run (start from CLAUDE.md §6)
- [ ] Whether to also release a model trained on all 100 fault types, clearly marked as not benchmarked

Build:
- [ ] Write the Phase 6 implementation plan
- [ ] QLoRA (or 16-bit LoRA where Unsloth advises it) with Unsloth on the RTX 5050 (PyTorch on CUDA 12.8+)
- [ ] Export GGUF Q4_K_M
- [ ] Send `REPLY_SCHEMA` to the llama-server we build and check it is accepted; time replies on the 8 GB laptop (the 800-character `summary` limit makes the biggest grammar; Phase 1 Task 4)
- [ ] Evaluate on an 8 GB, CPU-only machine: speed and faults solved
- [ ] Zkaria, after the VM benchmark: try the 5 real hardware problems by hand, on a spare machine (Phase 2 design §9; never part of a score)

Done when: the eval report compares our model with the generic one.

## Phase 7, Package

Decide first:
- [ ] How `zkzk_shared` ships with the `ai` CLI (vendored or a .deb)
- [ ] How to install on other distros

Build:
- [ ] Write the Phase 7 implementation plan
- [ ] `ai` CLI with the agent loop
- [ ] Name our own programs so that the user and the model recognize them in the process list (Phase 4 Task 9)
- [ ] A second safety layer: read-only commands also run in a sandbox that can't write (Phase 3 design §10)
- [ ] The approval screen flags non-ASCII characters in a command before you say yes (lookalikes such as `lѕ`; Phase 1 design D11)
- [ ] `llama-server` built static, systemd unit on `127.0.0.1:8080`
- [ ] Debian 13 ISO via live-build, model at `/usr/share/linux-ai/model.gguf`

Done when: the ISO boots in a VM and fixes a held-out fault.

## Phase 8, Publish

Decide first:
- [ ] Release tag names (plain `v2.0.0` sorts below the old `v3.3`)
- [ ] Hugging Face names for the model, dataset and benchmark

Build:
- [ ] Write the Phase 8 implementation plan
- [ ] GitHub release; model, dataset and benchmark on Hugging Face
- [ ] Docs: Markdown → PDF and Word with pandoc in CI
- [ ] Training guide for free Google Colab

Done when: someone else can reproduce the benchmark from the docs.

## Phase 9, Move v1 into `v1/`

Decide first:
- [ ] Who makes the v1 commits (they never get a Claude trailer)
- [ ] Whether to fix v1's wildcards: `V1_POLICY` expands `*` and `~` even inside quotes, unlike bash, so `grep 'a*' f` runs with file names. Harmless for read-only programs, and v2 expands nothing; fixing it changes v1's results (Phase 3)

Build (commits that touch v1 never mix in v2 changes):
- [ ] `git mv` every v1 file into `v1/`
- [ ] Fix paths: `Dockerfile`, `compose.yml`, `cli.sh`, `install.sh`
- [ ] v1 imports `command_argv`, `needs_confirmation` and `strip_think_tags` from `zkzk_shared`; v1's 85 tests pass from `v1/`
- [ ] Add `v1/LICENSE` (v1's readme says MIT, but the file is missing)
- [ ] Root `readme.md`: what v1 and v2 are, links to both
- [ ] Readme and drafts link to `blob/v1/...` instead of `blob/main/...`
- [ ] CI: drop the v1-untouched job; the v1 test job runs from `v1/`

**Zkaria:**
- [ ] Edit the repo links in the published HackerNoon articles

---

## Open, any time

- [ ] Remove the Claude trailer from old v1 commit `2d606c2`? It rewrites 17 public commits and both release tags. Default: leave it.
