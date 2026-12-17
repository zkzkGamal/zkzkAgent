# Linux AI (v2)

A small, local AI that lives inside Linux and finds and fixes problems on your machine by itself, explaining every step so you learn Linux while it works. Fully offline, no telemetry, runs on 8 GB RAM with no GPU. Open source under Apache-2.0.

**Status:** Phase 1 is done: the model's reply format, its JSON schema and the checks on every reply. The `ai` command still only shows its version and help; the agent loop comes in Phase 7.

- Design: [plan/2026-12-07-linux-ai-v2-design.md](../plan/2026-12-07-linux-ai-v2-design.md)
- Checklist: [plan/CHECKLIST.md](../plan/CHECKLIST.md)
- Reply format: [docs/tool-schema.md](docs/tool-schema.md)

## Layout

```
src/linux_ai/        the runtime: standard library + zkzk_shared only
├── domain/          Linux AI's concepts: plain data and pure logic, no I/O
│                    (today: the reply types, their JSON schema, the parser, the tier check)
├── application/     the agent loop, working through ports (model, shell, snapshot)
├── infrastructure/  adapters that touch the real system
└── interfaces/cli/  the `ai` command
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
