# Linux AI (v2)

A small, local AI that lives inside Linux and finds and fixes problems on your machine by itself, explaining every step so you learn Linux while it works. Fully offline, no telemetry, runs on 8 GB RAM with no GPU. Open source under Apache-2.0.

**Status:** Phase 0. The `ai` command only shows its version and help; the agent loop comes later.

- Design: [plan/2026-12-07-linux-ai-v2-design.md](../plan/2026-12-07-linux-ai-v2-design.md)
- Checklist: [plan/CHECKLIST.md](../plan/CHECKLIST.md)

## Layout

```
src/linux_ai/        the runtime: standard library + zkzk_shared only
├── domain/          Linux AI's concepts: plain data and pure logic, no I/O
├── application/     the agent loop, working through ports (model, shell, snapshot)
├── infrastructure/  adapters that touch the real system
└── interfaces/cli/  the `ai` command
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
