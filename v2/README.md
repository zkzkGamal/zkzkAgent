# Linux AI (v2)

A small, local AI that lives inside Linux and finds and fixes problems on your machine by itself, explaining every step so you learn Linux while it works. Fully offline, no telemetry, runs on 8 GB RAM with no GPU. Open source under Apache-2.0.

**Status:** Phases 1 to 3 are done: the model's reply format with its checks, the catalog of 100 faults that the training data and the benchmark will come from, and the tools that look at a machine without changing it. There is no model yet; the agent loop comes in Phase 7.

- Design: [plan/2026-12-07-linux-ai-v2-design.md](../plan/2026-12-07-linux-ai-v2-design.md)
- Checklist: [plan/CHECKLIST.md](../plan/CHECKLIST.md)
- Reply format: [docs/tool-schema.md](docs/tool-schema.md)
- What may run without asking: [docs/read-only-commands.md](docs/read-only-commands.md)
- Fault catalog: [docs/fault-catalog.md](docs/fault-catalog.md)

## Try it

Both commands only read, and nothing needs to be installed:

```bash
cd v2
export PYTHONPATH=src:../shared/src
python3 -m linux_ai observe                      # exactly what the AI would see of this machine
python3 -m linux_ai observe errors disk          # some parts, with more room
python3 -m linux_ai check "systemctl restart ssh"  # may this run without asking? (it is not run)
```

`observe` shows real errors, programs and addresses of your machine: read the text before you share it. To try both in a throwaway Debian 13 machine, run [`scripts/vm-check.sh`](../scripts/vm-check.sh).

## Layout

```
src/linux_ai/        the runtime: standard library + zkzk_shared only
├── domain/          Linux AI's concepts: plain data and pure logic, no I/O
│                    (today: the reply format, the read-only rules, the collectors, the shortening)
├── application/     looking at the machine; later the agent loop. Works through ports (shell, model, snapshot)
├── infrastructure/  adapters that touch the real system (today: running one command)
└── interfaces/cli/  the `ai` command
data_engine/         the fault catalog (dev only, never installed; its commands break machines)
docs/                guides for people
tests/
```

Dependencies point inward: `interfaces` → `infrastructure` → `application` → `domain`. `tests/test_v2_architecture.py` checks it.

## Dev setup

From the repo root:

```bash
python3 -m venv .venv
.venv/bin/pip install -e shared -e v2
.venv/bin/ai --version          # also installed as linux-ai
```

`zkzk_shared` comes from `../shared`, never from PyPI, so it is not listed as a dependency in `pyproject.toml`.

## Tests

No install needed:

```bash
cd v2
python3 -m pytest
```

## License

Apache-2.0. See [LICENSE](LICENSE).
