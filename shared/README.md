# zkzk_shared

Code shared by **zkzkAgent (v1)** and **Linux AI (v2)**. In DDD terms, v1 and v2 are two separate products, and this package is the small piece of code both agree on (the "shared kernel").

Design: [plan/2026-12-07-linux-ai-v2-design.md](../plan/2026-12-07-linux-ai-v2-design.md) §6 · Layers: [plan/diagrams/03-ddd-layers.svg](../plan/diagrams/03-ddd-layers.svg)

## Layout

```
src/zkzk_shared/
├── domain/          pure logic: no I/O, no frameworks
├── application/     use cases that combine domain objects through ports (interfaces)
└── infrastructure/  adapters that touch the outside world (subprocess, files)
```

## Rules

1. **Standard library only.** Every module imports only what is in `sys.stdlib_module_names`, or `zkzk_shared` itself. Checked by `tests/test_shared_architecture.py`.
2. **Layers point inward.** `domain` imports nothing from the other two; `application` imports only `domain`; `infrastructure` may import both. Checked by the same test.
3. **Something moves in only when both versions need it**, or v2 needs it and it already exists in v1. Each move is its own step, agreed first.

## What is in here, and who uses it

| Item | Comes from (v1) | Lives in | v2 uses it | v1 uses it |
|---|---|---|---|---|
| Import rule checks (`stdlib_violations`, `layer_violations`) | new | `infrastructure/import_rules.py` | Yes, in `v2/tests` | No |
| `strip_think_tags` | `preprocessing/strip_think_tags.py` | `domain/text.py` | Yes: the `ai` CLI strips `<think>` blocks | From Phase 9 |
| Command safety policy: allow-list, safety tier, the exact argv to run without a shell | `tools_module/runCommand.py` | `domain/command_policy.py` (the rules, no I/O) and `infrastructure/command_gate.py` (`~` and globs on the real disk; v1's `command_argv`, `needs_confirmation`) | Yes, from Phase 0 | From Phase 9 |
| Lenient JSON from model output (`safe_json_parse`) | `agent_nodes/classify_node.py` | decided in Phase 1 | maybe | maybe |

Not shared (v1 only): the Nosana and Ollama config and model selector, the handover summary, voice, `chat_cli`, the LangGraph nodes, the other tools in `tools_module`, the v1 benchmark harness.

## Tests

No install needed:

```bash
cd shared
python3 -m pytest
```

## License

Apache-2.0. See [LICENSE](LICENSE).
