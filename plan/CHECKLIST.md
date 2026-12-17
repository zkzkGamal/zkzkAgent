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

## Phase 2, Fault catalog: done on the branch, merge pending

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
- [ ] Zkaria: review and merge the pull request

Done when: all 100 types are listed and split, and 22 files are written and pass every check.

---

## NEXT: Phase 3, Observe tools

Decide first:
- [ ] Context budget per tool (the model has ~2,048 tokens)
- [ ] Which commands for each fault category; the read-only rules they need in the policy (subcommands like `systemctl status` vs `systemctl restart`, options like `journalctl --vacuum-size`)

Build:
- [ ] Write the Phase 3 implementation plan
- [ ] Read-only collectors with output size limits
- [ ] v2's read-only policy rules, with tests for the write forms they must reject. Never reuse `V1_POLICY`: its READ_ONLY tier runs `mkdir`, `date -s`/`--set`, `hostname NAME` and `file -C` without asking (Phase 0 final review); v2's list leaves `mkdir` out and rejects the others

Done when: they run on the dev machine and in a VM, and their output fits the budget.

## Phase 4, Fault injection in VMs

Decide first:
- [ ] VM tool: QEMU/KVM + libvirt, Vagrant or Incus
- [ ] Base image (Debian 13) and how a VM is reset between faults. It needs the standard kernel: the cloud kernel has no Wi-Fi, sound or graphics (Phase 2 design §9)
- [ ] Whether the startup faults are tested with a real restart (slower, but a better test)

Build:
- [ ] Write the Phase 4 implementation plan
- [ ] One command: fresh VM → inject → check the symptom → reset. It refuses to start on a machine that isn't a VM made for this, and measures time with a clock that the time faults can't change
- [ ] Run the 22 written fault files and correct them; `tested` only when every variant behaves as in the Phase 2 design §6
- [ ] Check in the VM whether `wifi-switched-off` also turns off the pretend router: `nmcli radio wifi off` may block every Wi-Fi card. If so, block only the laptop's card with `rfkill` (Phase 2 final review)
- [ ] Write and test the other 78. The 19 benchmark types among them need 6 with 4 variants and 13 with 3, so the benchmark has exactly 100 cases
- [ ] Hide the stage props a clever model could notice, such as the fake router's settings or the `dmsetup` table of the dying disk

Done when: every catalog fault reproduces from a clean VM.

## Phase 5, Traces, dataset and benchmark

Decide first:
- [ ] Who writes the correct traces: scripted, by hand, or a larger local model checked in the VM
- [ ] Whether cases get unrelated background noise, and who answers the AI's approval questions in the benchmark (Phase 2 design §2)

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
