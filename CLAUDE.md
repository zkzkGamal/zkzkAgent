# Linux AI (zkzkAgent)

> Project memory for Claude. Read fully before any work. Owner: Zkaria (GitHub: zkzkGamal).
> Plan board: [plan/diagrams/01-linux-ai-board.svg](plan/diagrams/01-linux-ai-board.svg)
> Full design: [plan/2026-12-07-linux-ai-v2-design.md](plan/2026-12-07-linux-ai-v2-design.md). Working checklist: `plan/CHECKLIST.md`.

## 0. Repo layout: v1, v2, shared

| Folder | What | Status |
|---|---|---|
| repo root (`agent_nodes/`, `core/`, `models/`, `tools_module/`, `main.py`, ...) | **v1: zkzkAgent**, the hackathon desktop agent | Frozen. Moves into `v1/` in the last phase (Phase 9) |
| `v2/` | **v2: Linux AI**, this plan | Being built |
| `shared/` | `zkzk_shared`: code both use. DDD layers (`domain/`, `application/`, `infrastructure/`), standard library only | Grows only when both versions need something |
| `plan/` | Design, implementation plans, checklist, test plan, diagrams | Tracked in git |
| `scripts/`, `.github/` | `scripts/check.sh` runs locally what CI runs; `scripts/vm-check.sh` tries the observe tools in a fresh Debian 13 VM; `.github/` holds the CI workflow, Dependabot and the hash-locked requirements | Not v1: added in Phase 0 |

- Do not change v1 files except in Phase 9 or when Zkaria asks.
- Run each test suite from its own place: `python3 -m pytest tests` (v1, repo root), `python3 -m pytest shared/tests`, `python3 -m pytest v2/tests`. Or run everything CI runs with `scripts/check.sh`.

## 1. What we are building

A small, local AI that lives inside Linux and **traces and fixes problems on the user's machine by itself**, instead of the user asking an external AI. It explains every step so the user **learns Linux while it fixes**.

- Builds on **zkzkAgent** (LangGraph multi-agent routing, local models).
- Delivered as: a fine-tuned small model + `ai` CLI + a Debian-based ISO, and also installable on existing distros.
- **Not AGI.** A focused, small, honest tool.

## 2. Principles (non-negotiable)

- **Open source, free for all.** Not for sale. Code: Apache 2.0 (the same license as every candidate model, §6).
- **Fully offline. Zero telemetry.** No network calls except explicit, user-initiated ones.
- **Runs on weak hardware:** minimum **8 GB RAM, CPU only**. Test on that, not on the dev GPU.
- **Teaches while it fixes:** every action comes with a short "why".
- **Safety first:** never break a user's only machine.
- **Language:** English for data, prompts and docs. Arabic is not a priority.
- **Runtime is standard library only:** the v2 runtime (`v2/src/linux_ai/`) and `shared/` import nothing outside the Python standard library and `zkzk_shared`. Dev tooling (data engine, training, benchmark) may have dependencies.

## 3. Hardware

- Dev/training: RTX 5050, 8 GB VRAM, Blackwell (sm_120) → PyTorch built on **CUDA 12.8+** (`--index-url https://download.pytorch.org/whl/cu128`).
- Target: CPU-only laptop, 8 GB RAM.

## 4. Agent loop (runtime)

```
Observe → Hypothesize → Probe → Snapshot → Fix → Verify
   ↑                                              │
   └────────── not fixed: rollback, retry ────────┘
Fixed → explain each step to the user
```

- **Observe:** eight collectors (`system`, `errors`, `failed_units`, `kernel`, `disk`, `memory`, `processes`, `network`), such as `journalctl -p err -b`, `journalctl -k`, `df -h`. The first look fits in 2,000 characters.
- **Hypothesize:** ranked likely causes.
- **Probe:** **read-only** commands only.
- **Snapshot:** btrfs or Timeshift before any write.
- **Fix:** apply the change.
- **Verify:** confirm fixed; else rollback.

### Safety tiers

| Tier | Examples | Rule |
|---|---|---|
| Read-only | `ps`, `df`, `journalctl`, `cat` | Runs automatically |
| Writes to system | editing configs, restarting services, chmod | Snapshot first; ask if risky |
| Dangerous | `rm`, `dd`, `mkfs`, partition tools | Never without explicit user approval |

The tier of a command comes from `zkzk_shared.domain.command_policy`, never from the model. v2's read-only list is `v2/src/linux_ai/domain/read_only/`, explained in [v2/docs/read-only-commands.md](v2/docs/read-only-commands.md).

## 5. Data engine (the heart of the project)

- Spin up VMs and **break things on purpose (fault injection):** full disk, broken nginx config, DNS down, crash-looping service, wrong permissions, etc.
- **The lab** (`v2/data_engine/lab/`, guide: [v2/docs/lab.md](v2/docs/lab.md)) proves each recipe in fresh, closed-off VMs. Never run a recipe line on the host, and never set a type to `tested` by hand: only `lab try --record` does that.
- Record the **correct trace** for each fault: observe → probe → fix → verify.
- One effort, two outputs:
  - **Training data:** English, thousands of clean examples (quality over quantity).
  - **Benchmark:** faults solved out of 100, our model vs a generic model. Published.
- Benchmark faults are split off **before** training and never appear in training data.
- The benchmark is the project's main differentiator. We know of no published benchmark that breaks and repairs a whole everyday Linux machine with a small offline model. The closest are FieldMedic (37 recorded data-center incidents) and EnvFaultBench (348 Docker cases for developers); sources in the [Phase 2 design](plan/2026-12-17-phase-2-fault-catalog-design.md) §4.

## 6. Model

- Base: a **small open model, chosen in Phase 6 by measurement** (speed and faults solved on an 8 GB CPU-only laptop). Candidates, all Apache-2.0: **Qwen3.5 2B**, **Granite 4.2 3B**, **Gemma 4 E2B**, **Ministral 3 3B**; baseline **Qwen3 1.7B** (Phase 1 design D1).
- Method: **QLoRA via Unsloth** on the RTX 5050, or 16-bit LoRA where Unsloth advises it (Qwen3.5). Starting knobs: `r=16`, `max_seq_length=4096` (one whole repair session, [Phase 3 design](plan/2026-12-17-phase-3-observe-tools-design.md) §5), batch 2, grad accum 4, lr 2e-4, 2 epochs, `adamw_8bit`. On OOM: batch 1, `r=8` or `max_seq_length=2048`.
- **Do not modify the model architecture** (breaks pretrained weights). Tune only: size, quantization, context length, chat template.
- Output contract: one strict JSON reply per turn (`step`, `why`, then the action), enforced by llama-server's JSON schema. Defined in Phase 1: `v2/docs/tool-schema.md`.
- Export: **GGUF Q4_K_M**.

## 7. Release pipeline

1. Fine-tune the chosen model (QLoRA or 16-bit LoRA, RTX 5050)
2. Export GGUF Q4_K_M
3. `llama-server` (llama.cpp, built static: `-DBUILD_SHARED_LIBS=OFF`) as a **systemd service** on `127.0.0.1:8080` + `ai` CLI, also installed as `linux-ai` (Python stdlib only, asks before running any command, strips `<think>` blocks)
4. **Debian 13 ISO via live-build** (model at `/usr/share/linux-ai/model.gguf`, service enabled by hook)
5. Publish: code on **GitHub**; model, dataset and benchmark on **Hugging Face**; docs

## 8. Docs

- Single source: **Markdown** in `v2/docs/`.
- PDF and Word generated automatically with **pandoc** in a GitHub Action on every push to `v2/docs/`.
- Include a guide for training the model on **free Google Colab**, so people without a GPU can learn and modify it.
- Planning (design, implementation plans, checklist, test plan, diagrams) lives in `plan/`, not in `v2/docs/`.

## 9. Rules for Claude (how we work)

- **Follow the plan.** Never change direction, scope or architecture without asking Zkaria first. Raise concerns honestly, then let him decide.
- **Every step: ask first.** Propose the step (what, which files, which tests), discuss, wait for Zkaria's OK, build it on a branch, show the diff and test results, wait for OK again, then commit. Never push without being asked.
- **Small steps.** Build one part, test it, then move on. No 500-line dumps.
- **Everything runs in a VM first.** Never suggest testing destructive things on a real machine. The one exception is about 5 real driver and firmware problems ([Phase 2 design](plan/2026-12-17-phase-2-fault-catalog-design.md) §9): only Zkaria tries them, by hand, on a spare machine with nothing to lose, after the AI has passed the VM benchmark.
- **No invention.** If you mention a flag, API, library version or harness, it must exist. Give the official docs link; if you can't, say you're not sure.
- **No hidden behavior.** No network calls, telemetry, obfuscated code or unexplained dependencies.
- **Say when you're unsure or wrong.** Mistakes are expected; hiding them is not.
- **Copy-paste-ready outputs**, concise and direct.
- **Commit attribution depends on the version:**
  - **v1 (zkzkAgent): no co-author, ever.** Zkaria built v1 alone. A commit that touches v1 files has no Claude trailer, and never mixes v1 and v2 changes. v1's history is never rewritten without Zkaria's explicit OK.
  - **v2, `shared/`, `plan/`, CI:** commits Claude helped with end with
    `Co-Authored-By: Claude <noreply@anthropic.com>`
    Commits Zkaria writes alone have no trailer.
- Branches: `v2-phase-<N>-<name>`. Commit style: `feat(v2): ...`, `feat(shared): ...`, `docs(plan): ...`, `ci: ...`.

## 10. Security checks (mandatory in CI)

```bash
# No unexpected network code (the llama-server client is the one allowed file)
grep -rnE "https?://|socket\.|requests\.|urllib" shared/src v2/src v2/data_engine --include=*.py | grep -v "127.0.0.1"

# Static security scan (explicit ruleset, metrics off: see design §11)
pip install bandit semgrep zizmor   # CI: pinned with hashes in .github/requirements/security.txt
bandit -r shared/src v2/src v2/data_engine && semgrep scan --config p/python --metrics=off shared/src v2/src v2/data_engine

# The workflow files themselves (offline: no GitHub API calls)
zizmor --offline .github/workflows/ .github/dependabot.yml

# Hidden Unicode in rules, docs, code and config (Rules File Backdoor, Trojan Source, invisible tag characters) — must return nothing
grep -rnP "[\x{061C}\x{200B}-\x{200F}\x{202A}-\x{202E}\x{2060}-\x{206F}\x{FEFF}\x{E0000}-\x{E007F}]" --include="*.md" --include="*.py" --include="*.sh" --include="*.yml" --include="*.toml" --include="*.json" .
```

- Pin dependencies with hashes: `pip-compile --generate-hashes`. GitHub Actions are pinned to full commit SHAs; Dependabot bumps them monthly, 7 days after a release.
- `scripts/check.sh` runs all of the above plus the three test suites locally (bandit, semgrep, zizmor only if installed).
- Review `CLAUDE.md` and any rules file line by line on every change.

## 11. Open questions

- **Model:** which candidate (§6)? → Measure each on an 8 GB CPU-only laptop in Phase 6; pick by response speed and faults solved.
- **Base distro:** default Debian 13 via live-build (not final).
- **Tool schema:** defined in Phase 1: [plan/2026-12-07-phase-1-tool-schema-design.md](plan/2026-12-07-phase-1-tool-schema-design.md).
- **Fault list:** decided in Phase 2: 100 types, 30 of them only for the benchmark. See [v2/docs/fault-catalog.md](v2/docs/fault-catalog.md).

## 12. Next steps (in order)

Phase numbers match the design's roadmap ([plan/diagrams/04-roadmap.svg](plan/diagrams/04-roadmap.svg)).

0. Foundations: plan in git, tag `v1`, `shared/` package, `v2/` skeleton, CI.
1. Define the tool set + JSON output format.
2. Write the fault catalog.
3. Build the observe tools.
4. Build the fault-injection scripts (one command, reproducible).
5. Generate traces → dataset + benchmark.
6. Fine-tune → evaluate against the generic model.
7. Package (CLI, service, ISO).
8. Publish.
9. Move v1 into `v1/`.
