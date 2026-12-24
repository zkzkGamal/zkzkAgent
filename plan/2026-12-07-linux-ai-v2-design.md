# Linux AI (v2): design

- Date: 2026-12-07
- Owner: Zkaria (GitHub: zkzkGamal)
- Status: draft, waiting for Zkaria's approval
- Rules for working on it: [CLAUDE.md](../CLAUDE.md)
- Diagrams: [plan/diagrams/](diagrams/)

![Linux AI board](diagrams/01-linux-ai-board.svg)

## 1. Why

zkzkAgent (v1) is a general desktop agent built for the Decentralize AI Hackathon. The hackathon is over and judged. The next project is **Linux AI**: a small local model inside Linux that finds and fixes problems on the user's machine by itself and explains each step, so the user learns Linux while it fixes.

Both live in this repo. v2 reuses what v1 already got right (the command safety gate, local models, LangGraph routing ideas), but v1 stays what it is: Zkaria's own finished work, credited to him alone.

## 2. Goals, non-goals, anti-goals

**Goals**

1. Split the repo into **v1** (zkzkAgent), **v2** (Linux AI) and **shared** (code both use), without breaking v1 or its public links before the final step.
2. A **shared package** laid out by domain-driven design (DDD), standard library only, importable from anywhere in the repo.
3. Build Linux AI as the board describes: agent loop, data engine, fine-tuned model, release.
4. Publish a **self-healing benchmark**: faults solved out of 100, our model against the generic model of the same size.
5. Keep the plan, checklist, test plan and diagrams in git.

**Non-goals**

- New features for v1. v1 gets only what the split needs (see Phase 9).
- AGI, a GUI, a cloud or API backend for v2, Arabic.

**Anti-goals** (a failure even if everything else works)

- Any network call or telemetry in the v2 runtime, except the local model server on `127.0.0.1`.
- A write to the system without a snapshot first, or a dangerous command (`rm`, `dd`, `mkfs`, partition tools) without the user's explicit yes.
- Needing a GPU or more than 8 GB RAM to run v2.
- A destructive test run anywhere but a VM.
- Changing v1's history or authorship. A Claude co-author line on a v1 commit.
- Benchmark faults leaking into the training data (the score would be a lie).
- Flags, APIs or versions that don't exist.

## 3. Constraints

- Everything in [CLAUDE.md](../CLAUDE.md) §2 (principles), §3 (hardware) and §9 (rules).
- The v2 runtime (agent loop and the `ai` CLI) and the shared package use **only the Python standard library**. Tooling that never ships on the user's machine (data engine, training, benchmark) may have dependencies, pinned with hashes.
- Python: `>=3.10`. The dev machine runs 3.10.12; Debian 13 ships 3.13. Test on both.
- **Every step needs Zkaria's OK before it starts and before it is committed** (§9).
- v1 stays at the repo root until Phase 9 (Option B, §4).

## 4. Approaches considered

### 4.1 When v1 moves into `v1/`

Published articles and READMEs link to `blob/main/benchmark/results/...`, `docs/nosana-run-2026-10-25.log`, `docs/images/zkzk-calculator.png` and `graph_2.png`. GitHub does not redirect moved files.

| | Approach | Trade-off |
|---|---|---|
| A | Move now, repoint links to the `v3.3` tag | Clean from day one; published links 404 until the articles are edited |
| **B** | **Build v2 and shared first, move v1 last** | **No broken links while v2 is built; the root is crowded until Phase 9** |
| C | Move now but leave the linked files in place | Nothing breaks; v1 is split across two places for good |

**Picked: B** (Zkaria, 2026-12-07). Judging is finished, so Phase 9 can be pulled forward whenever Zkaria says.

### 4.2 How code is shared

| | Approach | Trade-off |
|---|---|---|
| **i** | **One `shared/` package, installed editable (`pip install -e shared`)** | **One copy, one test suite; v1 and v2 both depend on it** |
| ii | Copy the code into v2 | Nothing to install; the two copies drift apart |
| iii | A separate repo or git submodule | Real versioning; too much ceremony for two small modules |

**Picked: i** (Zkaria asked for a DDD package usable anywhere in the project).

## 5. Repo layout

![Repo layout](diagrams/02-repo-layout.svg)

**Now until Phase 9:**

```
zkzkAgent/
├── CLAUDE.md            rules for Claude, repo-wide
├── plan/                this design, implementation plans, checklist, test plan, diagrams
├── shared/              zkzk_shared: the shared package (DDD, stdlib only)
├── v2/                  Linux AI
└── agent_nodes/ core/ models/ tools_module/ ... main.py readme.md   ← v1, untouched
```

**After Phase 9:**

```
zkzkAgent/
├── CLAUDE.md
├── plan/
├── shared/
├── v1/                  zkzkAgent, moved with `git mv` (history kept)
├── v2/
└── readme.md            short: what v1 and v2 are, links to both
```

Planning files live in `plan/`, not `docs/`: the root `docs/` holds v1 files that published articles link to, and `v2/docs/` is product documentation that gets turned into PDF and Word.

## 6. The shared package: `zkzk_shared`

In DDD terms, v1 and v2 are two separate products (two "bounded contexts"), and `shared/` is the small piece of code both agree on (the "shared kernel").

```
shared/
├── pyproject.toml       name zkzk-shared, setuptools, requires-python >=3.10, no dependencies
├── LICENSE              Apache-2.0
├── README.md            what is in here, the rules below
├── src/zkzk_shared/
│   ├── domain/          pure logic: no I/O, no frameworks
│   ├── application/     use cases that combine domain objects through ports (interfaces)
│   └── infrastructure/  adapters that touch the outside world (subprocess, files)
└── tests/
```

![DDD layers](diagrams/03-ddd-layers.svg)

**Rules** (1 and 2 are checked by tests in `shared/tests/`; 3 is how we work):

1. **Standard library only.** A test parses every module with `ast` and fails on any import that is not in `sys.stdlib_module_names` or `zkzk_shared` itself.
2. **Layers point inward.** `domain` imports nothing from the other two; `application` imports only `domain`; `infrastructure` may import both. Same `ast` test.
3. **Something moves in only when both versions need it**, or v2 needs it and it already exists in v1. Each move is its own step with Zkaria's OK.

**What goes in, and who uses it:**

| Item | Comes from (v1) | Goes to | v2 uses it | v1 uses it |
|---|---|---|---|---|
| Command safety policy: allow-list, safety tier, the exact argv to run without a shell | `tools_module/runCommand.py` (`SAFE_COMMANDS`, `SHELL_OPERATORS`, `EXPANSIONS`, `FIND_READ_ONLY`, `command_argv`, `needs_confirmation`) | `domain/command_policy.py` (the rules, no I/O) and `infrastructure/command_gate.py` (`~` and globs on the real disk; v1's `command_argv` and `needs_confirmation`) | Yes, from Phase 0: the "read-only runs automatically" tier | Yes, from Phase 9, guarded by v1's `test_gate.py` |
| `strip_think_tags` | `preprocessing/strip_think_tags.py` | `domain/text.py` | Yes: the `ai` CLI strips `<think>` blocks | Yes, from Phase 9 |
| Lenient JSON from model output (`safe_json_parse`) | `agent_nodes/classify_node.py` | stays in v1 (decided in Phase 1, D10) | no: v2 parses strictly | yes, its own copy |

**Not shared (v1 only):** Nosana and Ollama config and the model selector, the handover summary, voice, `chat_cli`, the LangGraph nodes, the other tools in `tools_module`, the v1 benchmark harness. v2 runs one local model with no cloud fallback, so the selector and handover don't apply.

**The command policy, in more detail.** v1 has two outcomes: allow-listed (runs) or not (asks). v2 needs the three tiers from CLAUDE.md §4. The shared policy returns a tier (`READ_ONLY`, `WRITES`, `DANGEROUS`) plus the argv for read-only commands. Command lists are data passed in, so v1 keeps its exact current list and v2 adds its own read-only commands (`journalctl`, `systemctl --failed`, `dmesg`, ...) with per-command option rules like `FIND_READ_ONLY`. These rules have to reject the write forms of mixed commands, for example `journalctl --vacuum-size`, `dmesg -C`, `systemctl restart`. v1's behaviour must stay identical: v1's `test_gate.py` cases are copied into `shared/tests/` as fixed expected results. Expanding `~` and globs reads the disk, so `domain/command_policy.py` takes it through a small `Paths` interface (a port) and stays pure; `infrastructure/command_gate.py` gives the real one (decided with Zkaria in Phase 0, Task 4).

**Known bug to fix on the way in:** `strip_think_tags` drops a stray `</think>` but keeps the thinking text before it (v1 checklist, "Deferred"). Qwen3 output can start without the opening tag. The shared version drops everything up to a stray `</think>`. v1 gets the fix when it switches over in Phase 9.

## 7. v2: Linux AI

```
v2/
├── pyproject.toml       name linux-ai, commands `ai` and `linux-ai`, no dependencies (zkzk_shared comes from ../shared, never PyPI)
├── LICENSE              Apache-2.0
├── README.md
├── src/linux_ai/        the runtime: stdlib + zkzk_shared only
│   ├── domain/          Step, Decision (the model's JSON reply), its schema and checks; later Trace
│   ├── application/     the agent loop and its ports: Model, Shell, Snapshot
│   ├── infrastructure/  llama-server client (urllib, 127.0.0.1 only), subprocess shell, btrfs/Timeshift snapshots
│   └── interfaces/cli/  the `ai` command (also installed as `linux-ai`)
├── data_engine/         the fault catalog and the lab, which tests it in VMs (stdlib only); later trace recording (dev only, never installed)
├── training/            QLoRA scripts and the Colab notebook (dev only, has deps)
├── benchmark/           faults solved out of 100 (dev only)
├── packaging/           systemd unit for llama-server, live-build config for the ISO
├── docs/                Markdown; PDF and Word built by pandoc in CI
└── tests/
```

### 7.1 Agent loop (runtime)

Observe → Hypothesize → Probe → Snapshot → Fix → Verify. Not fixed: roll back and retry. Fixed: explain each step. Details in CLAUDE.md §4. The loop is a plain state machine in `application/`; the model, shell and snapshot are ports, so every test runs with fakes and nothing touches the real system.

Safety tiers come from `zkzk_shared.domain.command_policy`:

| Tier | Examples | Rule |
|---|---|---|
| Read-only | `ps`, `df`, `journalctl`, `cat` | Runs automatically |
| Writes to system | editing configs, restarting services, `chmod` | Snapshot first; ask if risky |
| Dangerous | `rm`, `dd`, `mkfs`, partition tools | Never without explicit user approval |

### 7.2 Data engine

Break VMs on purpose, record the correct trace (observe → probe → fix → verify) for each fault. The same traces become the training data and the benchmark. Faults and their variants are split **before** any training: benchmark faults never appear in training data. The catalog's format, its 100 types and the split are in the [Phase 2 design](2026-12-17-phase-2-fault-catalog-design.md).

### 7.3 Model and release

A small open model chosen in Phase 6 by measurement (candidates in CLAUDE.md §6: Qwen3.5 2B, Granite 4.2 3B, Gemma 4 E2B, Ministral 3 3B; baseline Qwen3 1.7B), QLoRA or 16-bit LoRA with Unsloth on the RTX 5050, GGUF Q4_K_M, `llama-server` as a systemd service on `127.0.0.1:8080`, the `ai` CLI, a Debian 13 ISO via live-build, publish on GitHub and Hugging Face. Details in CLAUDE.md §6–7.

## 8. Phases

![Roadmap](diagrams/04-roadmap.svg)

Every phase starts with a short discussion of its open questions and ends with Zkaria's OK. Each phase gets its own implementation plan in `plan/`, written when the phase starts, because later phases depend on what earlier ones decide.

| # | Phase | Output | Done when | Open questions to settle at its start |
|---|---|---|---|---|
| 0 | Foundations | Plan files and CLAUDE.md in git; tag `v1`; `shared/` with the policy and `strip_think_tags`; `v2/` skeleton with `ai --version`; CI | All three test suites green; CI green; no v1 file changed | — (this design) |
| 1 | Tool set and JSON reply format | `v2/docs/tool-schema.md`; domain types and parser with tests | Every board step maps to a tool; parser rejects bad replies | Which tools; reply shape; where the "why" goes; strict or lenient parsing |
| 2 | Fault catalog | The list of 100 fault types with the split drawn; 22 fault files; the catalog doc | 100 types listed and split; 22 files written and checked as text | Categories and counts; how variants are made; train/benchmark split |
| 3 | Observe tools | Eight read-only collectors with output size limits; v2's read-only rules for 77 programs; `linux-ai observe` and `check` | Run on the dev machine and in a VM; output fits the context budget | Context budget per tool; which commands per category |
| 4 | Fault injection in VMs | The [lab](../v2/docs/lab.md): one command that breaks, repairs and tests a fresh VM; the other 78 fault files | Every catalog fault reproducible from a clean VM | ~~VM tool~~ (QEMU directly) and ~~base image~~ (Debian's `generic` image), both decided in Phase 3; ~~reset method~~ (a fresh VM for each case, [Phase 4 design](2026-12-23-phase-4-fault-injection-design.md)) |
| 5 | Traces → dataset + benchmark | Dataset (train/held-out) and benchmark runner | Held-out set never seen in training; generic-model baseline scored | Who writes the traces (scripted, by hand, or a larger local model checked in the VM) |
| 6 | Fine-tune and evaluate | GGUF Q4_K_M models; eval report | Measured on an 8 GB CPU-only machine: speed and faults solved | Which candidate (CLAUDE.md §6, §11); hyperparameters after the first run |
| 7 | Package | `ai` CLI, llama-server systemd unit, Debian 13 ISO, install on existing distros | ISO boots in a VM and fixes a held-out fault | How `zkzk_shared` ships with the CLI (vendored or a .deb); install method on other distros |
| 8 | Publish | GitHub release, Hugging Face model + dataset + benchmark, docs (md, pdf, docx), Colab guide | Someone else can reproduce the benchmark from the docs | Tag naming (see §11); Hugging Face names |
| 9 | Move v1 into `v1/` | `git mv`; v1 imports from `zkzk_shared`; v1 `LICENSE`; root readme; links point to the `v1` tag | v1's 85 tests pass from `v1/`; `cli.sh`, `install.sh`, Docker still work | Whether Zkaria or Claude makes the v1 commits |

## 9. How every step runs

![How a step runs](diagrams/05-how-a-step-runs.svg)

1. Claude proposes the step: what, which files, which tests.
2. Discussion; Zkaria says OK (or changes it).
3. Claude builds it on a branch named `v2-phase-<N>-<name>`, runs the tests and checks, shows the diff.
4. Zkaria says OK; Claude commits. Zkaria merges and pushes (Claude never pushes without being asked).

**Commits:**

- Style follows the repo: `feat(shared): ...`, `feat(v2): ...`, `docs(plan): ...`, `ci: ...`.
- v2, `shared/`, `plan/` and CI commits Claude helped with end with `Co-Authored-By: Claude <noreply@anthropic.com>`. Commits Zkaria writes alone have no trailer.
- **A commit that touches v1 files never has a trailer**, and never mixes v1 and v2 changes.
- v1's history is not rewritten. (One old v1 commit, `2d606c2`, carries a Claude trailer; it stays unless Zkaria decides otherwise, since removing it rewrites 17 public commits and both release tags.)

## 10. Testing

The full test plan is written after this design is approved (`plan/TESTING.md`). The shape:

| Level | What | Where it runs |
|---|---|---|
| Unit: shared | Policy (including v1's gate cases as fixed expected results), `strip_think_tags`, stdlib-only and layer rules | Dev machine, CI |
| Unit: v2 runtime | Domain and loop with fake Model/Shell/Snapshot; CLI argument handling; no real commands | Dev machine, CI |
| v1 regression | v1's 85 offline tests stay green at every step | Dev machine and CI (the packages the tests import, pinned with hashes; no torch) |
| Fault tests | Per fault: fresh VM → inject → symptom present → reference fix → symptom gone → reset | Dev machine with KVM only, never on the host system |
| Benchmark | Held-out faults; generic vs fine-tuned, same prompts | Dev machine, VMs |
| Hardware | Speed and memory on 8 GB RAM, CPU only | An 8 GB CPU-only VM or laptop |
| Security (CI) | Network-code grep, bandit, semgrep, zizmor (the workflow files), hidden-Unicode grep (CLAUDE.md §10) | CI on pushes to `main` and on pull requests; locally with `scripts/check.sh` |
| v1 untouched (CI) | `git diff --name-only v1 HEAD` lists no v1 file | CI on pushes to `main` and on pull requests, until Phase 9 |

The network grep allows exactly one file: the llama-server client in `v2/src/linux_ai/infrastructure/`.

**What counts as a v1 file:** every file tracked at the tag `v1`, except the root `.gitignore`, which is repo-wide and may gain lines for `shared/` and `v2/`. `CLAUDE.md`, `plan/`, `shared/`, `v2/` and `.github/` are new and belong to v2.

**v1 tests in CI** must not need a change to v1 files: the CI job installs the packages the tests import (langchain, langgraph, httpx, python-dotenv, pytest, ...) directly in the workflow, not from v1's `requirements.txt`, which pulls torch, whisper and coqui-tts. If that still takes too long, v1's tests run only on the dev machine and CI says so.

## 11. Decisions Claude made (Zkaria, correct any of these)

- Folder names `v1/`, `v2/`, `shared/`, `plan/`; package names `zkzk_shared` and `linux_ai`; CLI name `ai`, also installed as `linux-ai` (Zkaria's choice in Phase 0: `ai` is generic, though no Debian 13 package ships it today).
- An annotated tag **`v1`** on `3df38ae` (the commit `v3.3` already points to), marking the end of v1. Pushing it needs Zkaria's OK.
- `shared/` and `v2/` are Apache-2.0 (v1's readme says MIT; MIT code may be reused in an Apache-2.0 project, and Zkaria owns it either way).
- `pyproject.toml` with setuptools; `pip-compile --generate-hashes` (pip-tools) for dev and tooling dependencies. The runtime has none.
- pytest for tests (v1 already uses it). Each suite runs from its own folder so the three `tests/` folders don't collide.
- CI (decided with Zkaria in Phase 0, Task 6, after checking the sources): runs on pushes to `main` and on pull requests (no double runs); Actions pinned to full SHAs and bumped by Dependabot monthly with a 7-day cooldown; zizmor `--offline` checks the workflow files; `scripts/check.sh` runs the same checks locally. v1's CI job pins `langgraph-prebuilt==1.0.8` too: the newest one needs a newer langgraph than v1's 1.0.9.
- semgrep runs with an explicit ruleset and metrics off (`--config p/python --metrics=off`) instead of `--config auto`. Claude believes `auto` requires sending metrics to Semgrep, which contradicts the zero-telemetry rule; check [Semgrep's metrics docs](https://semgrep.dev/docs/metrics).
- v2 release tags: undecided until Phase 8. Plain `v2.0.0` would sort below the existing `v3.2`/`v3.3` tags.

## 12. Left to the builder

File names inside each layer, how the policy's option rules are expressed, test file layout, CI job structure, the dev virtualenv setup (`pip install -e shared -e v2` plus pytest), where the Apache-2.0 license text is copied from, and the wording of docs, as long as the rules above hold.

## 13. Open questions for Zkaria

None block Phase 0. Each later phase's questions are in the roadmap (§8) and are settled when that phase starts. Please check the calls in §11.
