# Phase 1: Tool set and reply format (design)

Status: approved by Zkaria · Date: 2026-12-07 · Branch: `v2-phase-1-tool-schema`
Main design: [2026-12-07-linux-ai-v2-design.md](2026-12-07-linux-ai-v2-design.md) · Checklist: [CHECKLIST.md](CHECKLIST.md)

## 1. Intent

CLAUDE.md §11 says to define the tool schema first: "everything else builds on it". The fault traces (Phase 5), the fine-tune (Phase 6), the benchmark and the `ai` CLI (Phase 7) all read and write the replies defined here. Phase 1 fixes the reply format, the tool set, and a strict parser that rejects bad replies.

## 2. Goals, non-goals, anti-goals

**Goals**
- Every step of the agent loop (Observe → Hypothesize → Probe → Snapshot → Fix → Verify, then explain) maps to a reply step or to the runtime.
- One reply format that works with every candidate model (§4), so the model can be chosen in Phase 6 by measurement.
- Every reply carries a short "why" that the user reads before anything runs. The session ends with a plain-language summary.
- A strict parser: a reply is accepted only if it has exactly the right shape, and every command in it has the right safety tier.

**Non-goals (later phases)**
- The exact commands behind each observe collector, and their output budgets (Phase 3).
- v2's own read-only command list (Phase 3). Phase 1 takes the policy as an input.
- The agent loop itself, the retry wiring, the approval prompts (Phase 7). The prompt wording (Phases 5–6).

**Anti-goals**
- Safety that depends on the model: the model never decides a tier and never decides whether to snapshot.
- A format tied to one model family's tool-call syntax.
- Repairing broken replies: a bad reply is rejected, not guessed at.

## 3. Constraints

- Runtime: Python standard library + `zkzk_shared` only (CLAUDE.md §2). The parser cannot use a JSON-schema library.
- Small models (≈2–4B) on an 8 GB CPU-only laptop: replies must be short, and every model call costs seconds.
- llama-server (llama.cpp) is the only model server. Its JSON-schema support (checked in its source, `common/json-schema.cpp`, and [grammars/README.md](https://github.com/ggml-org/llama.cpp/blob/master/grammars/README.md)): `oneOf`, `anyOf`, `const`, `enum`, `required`, `additionalProperties` (false by default), `minItems`/`maxItems`, `minLength`/`maxLength`, anchored `pattern`. Unsupported keywords (`not`, `if`/`then`, `uniqueItems`, …) are **skipped silently**, and the schema is **not** put into the prompt.

## 4. Decisions (Zkaria, 2026-12-07, after the research in the conversation)

| # | Question | Decision |
|---|---|---|
| D1 | Base model | Widen the candidates; choose in Phase 6 by measured speed and faults solved on the 8 GB CPU laptop: **Qwen3.5 2B**, **Granite 4.2 3B**, **Gemma 4 E2B**, **Ministral 3 3B**, with **Qwen3 1.7B** as the baseline. All Apache-2.0. |
| D2 | Reply format | **Our own JSON**, enforced by llama-server's `json_schema` (approach A in §5). |
| D3 | Tool set | **Hybrid**: fixed observe collectors with short summaries + free commands for probes and fixes, tiered by the policy + `rollback`, `ask`, `done`. |
| D4 | The "why" | Required `why` on every step, shown before it runs, plus a final `summary`. |
| D5 | Snapshots | **The runtime** snapshots before every command rated WRITES or DANGEROUS, whatever the model says. Not a model tool. |
| D6 | Thinking | **Off**. The hypothesize step is a JSON reply with ranked causes, shown to the user. Phase 6 may measure thinking-on as an experiment. |
| D7 | A bad reply | Retry once with a short error; a second bad reply stops the session and tells the user. Every failure is logged. |
| D8 | Actions per reply | Up to **3 read-only** commands per probe or verify reply; a fix is always **one** command. |
| D9 | Mixed batch | A probe or verify containing any command not rated READ_ONLY is a bad reply ("writes must be alone"); nothing in it runs. |
| D10 | `safe_json_parse` | Stays in v1. v2 parses strictly; nothing to repair. |
| D11 | Characters in commands | Any visible Unicode is allowed, so file names in Arabic or any other script work; hidden and control characters are rejected (§10). Lookalikes such as `lѕ` (Cyrillic ѕ) can't run automatically, because the policy doesn't know the program, but they could look like `ls`, so Phase 7's approval screen flags non-ASCII characters in a command before the user approves (decided 2026-12-07, Task 3). |

## 5. Approaches considered

**Reply format**

| | Approach | For | Against |
|---|---|---|---|
| **A (picked)** | Our own JSON, enforced by llama-server's schema | Same format for every model; always valid JSON; strict parsing; the fine-tune teaches it | We define and maintain the schema; the prompt must describe it |
| B | The model's native tool calling (`--jinja` + OpenAI `tools`) | The most standard | Every family has its own syntax (Qwen3: JSON in `<tool_call>`; Qwen3.5 and Granite 4.2: XML-style `<function=…>`; Gemma 4 and Ministral: their own), so the data is tied to one family |
| C | JSON in plain text + a lenient parser | Simplest | The least reliable with 1–4B models |

Research: [JSONSchemaBench](https://arxiv.org/abs/2501.10868) found constrained decoding improves results by up to 4% and never hurts.

**Tool set**: hybrid (picked); one `run` tool (flexible, but raw observe output can fill the ~2K context); fully structured tools (safest, but many definitions for a small model and only the problems we foresaw).

## 6. How the loop maps to replies

| Board step | Who | Reply step |
|---|---|---|
| Observe | runtime first, then the model | The runtime runs a **baseline** (all collectors) before the first model call; the model may ask for collectors again with `observe` |
| Hypothesize | model | `hypothesize`: 1–3 ranked likely causes |
| Probe | model | `probe`: 1–3 read-only commands |
| Snapshot | **runtime** | automatic, before any WRITES or DANGEROUS command (D5) |
| Fix | model | `fix`: exactly one command; its tier comes from the policy |
| Verify | model | `verify`: 1–3 read-only commands |
| Not fixed | runtime or model | the runtime rolls back if verify fails; the model may also ask with `rollback` |
| Explain | model | `why` on every step; `done.summary` at the end |
| Ask the user | model | `ask`: one question (e.g. "Did you change anything before this started?") |

```
 user problem
     │
 runtime: baseline observe ──► model ──► JSON reply (schema-enforced)
                                 ▲            │
                                 │      parse (shape) ─── bad ──► retry once, then stop
                                 │            │
                                 │      tiers (policy) ── mixed batch / fix not a write ──► bad
                                 │            │
                                 │      show `why` → [snapshot if WRITES/DANGEROUS] → [ask if needed] → run
                                 │            │
                                 └──── results (labeled, truncated)
```

## 7. The reply format

One JSON object per reply. `step` comes first, then `why`, then the action: the model commits to the kind of step, explains it, then acts. llama-server keeps the properties in this order.

| `step` | Fields (all required, no others allowed) | Limits |
|---|---|---|
| `observe` | `why`, `collectors` | 1–3 names from the collector list (§8) |
| `hypothesize` | `why`, `causes` | 1–3 strings, most likely first, ≤150 chars each |
| `probe` | `why`, `cmds` | 1–3 commands, each ≤300 chars, all READ_ONLY |
| `fix` | `why`, `cmd` | one command ≤300 chars, rated WRITES or DANGEROUS |
| `verify` | `why`, `cmds` | 1–3 commands, each ≤300 chars, all READ_ONLY |
| `rollback` | `why` | |
| `ask` | `why`, `question` | question ≤200 chars |
| `done` | `fixed`, `summary` | `fixed` true/false; summary ≤800 chars (it is the why for the whole session) |

`why` is one sentence, 1–200 characters, English.

Examples:

```json
{"step": "probe", "why": "nginx is in the failed units; its own config test names the broken line.", "cmds": ["systemctl status nginx --no-pager", "nginx -t"]}
{"step": "fix", "why": "Line 12 of /etc/nginx/sites-enabled/app is missing a ';', so nginx refuses to start.", "cmd": "sed -i '12s/$/;/' /etc/nginx/sites-enabled/app"}
{"step": "done", "fixed": true, "summary": "nginx was down because line 12 of its site config lacked a ';'. I added it, nginx -t passed, and the service is running again. To check yourself next time: run `nginx -t` after editing nginx configs."}
```

The JSON schema sent to llama-server is a top-level `oneOf` of one object schema per step, using only the keywords in §3: `step` is a `const`; collectors are an `enum`; the limits are `minItems`/`maxItems`/`minLength`/`maxLength`. It is sent on `/v1/chat/completions` as `response_format: {"type": "json_schema", "json_schema": {"schema": …}}`.

## 8. Observe collectors (names now, commands and budgets in Phase 3)

| Name | Looks at (Phase 3 decides the exact commands) |
|---|---|
| `errors` | errors in this boot's journal (`journalctl -p err -b`) |
| `failed_units` | failed systemd units (`systemctl --failed`) |
| `kernel` | recent kernel warnings and errors (`dmesg`) |
| `disk` | space and inodes per filesystem (`df -h`, `df -i`) |
| `memory` | RAM and swap (`free -m`) |
| `processes` | top processes by CPU and memory (`ps`) |
| `network` | addresses, routes, DNS (`ip`, `/etc/resolv.conf`) |

Collectors take no arguments. Anything specific (one unit's log, one file) is a `probe` command.

## 9. Results back to the model

After a step runs, the runtime sends one message with each command's result:

```
$ nginx -t
exit 1
nginx: [emerg] unexpected "}" in /etc/nginx/sites-enabled/app:13
… (output cut at N characters)
```

Each block: the command, its exit code, its output truncated with a marker. Collectors use their name instead of `$ command`. N is the context budget set in Phase 3. An `ask` gets the user's answer back; a refused approval gets "The user declined: <cmd>".

## 10. Validation: two layers

1. **Shape** (`parse_reply`, pure): exactly one JSON object and nothing else (whitespace allowed); no duplicate keys; `step` known; required fields present; no extra fields; types and limits as in §7; collector names known; no duplicates inside `collectors`, `causes` or `cmds` (llama.cpp cannot enforce `uniqueItems`); no control characters and none of the hidden-Unicode characters from CLAUDE.md §10 in any string, so the text the user reads before approving is the text that runs. llama-server should make these impossible, but the parser checks them anyway: the schema is skipped silently on an unsupported keyword, a model may run without it in tests, and the dataset is checked the same way.
2. **Tiers** (`check_tiers`, policy as input): every probe and verify command must be READ_ONLY (D9); the fix command must not be READ_ONLY ("a fix must change something; use probe"); every command must be non-empty after `strip()`.

Each rejection is a `ReplyError` with one short sentence that the runtime sends back to the model on the retry (D7), e.g. `cmds[1] is not read-only: writes must be alone`.

## 11. Domain types (v2/src/linux_ai/domain/)

- `Step`: an enum of the eight steps.
- One frozen dataclass per step: `Observe(why, collectors)`, `Hypothesize(why, causes)`, `Probe(why, cmds)`, `Fix(why, cmd)`, `Verify(why, cmds)`, `Rollback(why)`, `Ask(why, question)`, `Done(fixed, summary)`; the union is `Decision` (main design §7).
- `COLLECTORS`: the names in §8.
- `REPLY_SCHEMA`: the JSON schema as plain data, defined once.
- `parse_reply(text: str) -> Decision`, raising `ReplyError`.
- `check_tiers(decision: Decision, classify: Callable[[str], Verdict]) -> None`, raising `ReplyError`. `classify` is a port: in the runtime, `zkzk_shared.infrastructure.command_gate.classify` with v2's policy (Phase 3); in tests, a fake. Domain stays free of I/O.

## 12. Testing

- Every step: one valid reply parses to the right dataclass; the examples in §7 parse.
- Rejected: not JSON; text around the JSON; a duplicate key; an unknown `step`; a missing field; an extra field; a wrong type (`fixed: "yes"`); an empty or too-long `why`; 0 or 4 commands; a repeated command or collector; an unknown collector; a newline, a control character or a hidden-Unicode character in any string; a mixed batch; a fix that is READ_ONLY; an empty command.
- The schema and the parser agree: for each step, the schema's required fields equal the dataclass fields.
- The schema uses only the keywords llama.cpp supports (§3): a test walks it against an allow-list.
- The v2 architecture tests still pass (stdlib only, layers inward).

## 13. Calls made by Claude (please check)

1. The runtime runs a baseline observe (all collectors) before the first model call, which saves a model call on CPU.
2. The collector list in §8: 7 names, no arguments.
3. The limits in §7 (why ≤200, cause ≤150, command ≤300, question ≤200, summary ≤800 characters).
4. `done` has no `why`: its `summary` is the explanation.
5. A `fix` with a READ_ONLY command is rejected, which keeps the traces honest.
6. The results format in §9.
7. Validation split into `parse_reply` (shape) and `check_tiers` (policy).
8. No version field in replies: the schema version lives in the docs and the dataset, which saves tokens on CPU.
9. Also rejected: duplicate keys, repeated list items, and control or hidden-Unicode characters in any string (found by reading this design as its builder).

## 14. Deliverables of Phase 1

- `v2/docs/tool-schema.md`: the format for humans (steps, fields, limits, examples, collectors, results format).
- `v2/src/linux_ai/domain/`: the types, `REPLY_SCHEMA`, `parse_reply`, `check_tiers`, with tests.
- Updates: CLAUDE.md §6 and §11 (model candidates; tool schema now defined), the main design (§7.3, §8 rows 1 and 6, §11), the checklist (Phase 1 ticks; Phase 6 candidates).

Done when: every board step maps to a reply step or the runtime (§6), and the parser rejects every bad reply in §12.
