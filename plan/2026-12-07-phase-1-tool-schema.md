# Phase 1: Tool set and reply format — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans, inline (Zkaria's rule: no subagents). Every task STOPS twice for Zkaria's OK: before building, and before committing. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the approved Phase 1 design into code and docs: v2's reply types, the JSON schema for llama-server, a strict two-layer parser, the human doc, and the doc updates for the wider set of model candidates.

**Architecture:** Everything new lives in `v2/src/linux_ai/domain/` (pure, no I/O): `reply.py` (types + `parse_reply`), `reply_schema.py` (`REPLY_SCHEMA`), `tiers.py` (`check_tiers`, the policy arrives as a `classify` port). Tests run without install from `v2/`.

**Tech Stack:** Python ≥3.10 standard library (`json`, `dataclasses`, `enum`, `unicodedata`), `zkzk_shared.domain.command_policy` (`Tier`, `Verdict`), pytest.

**Spec:** [2026-12-07-phase-1-tool-schema-design.md](2026-12-07-phase-1-tool-schema-design.md) (approved). Main design: [2026-12-07-linux-ai-v2-design.md](2026-12-07-linux-ai-v2-design.md).

## Global Constraints

- Runtime: standard library + `zkzk_shared` only (CLAUDE.md §2); `v2/tests/test_v2_architecture.py` must keep passing.
- Python ≥3.10 (CI runs 3.10 and 3.13).
- Steps, exact names: `observe`, `hypothesize`, `probe`, `fix`, `verify`, `rollback`, `ask`, `done`.
- Collectors, exact names and order: `errors`, `failed_units`, `kernel`, `disk`, `memory`, `processes`, `network`.
- Limits (characters): why ≤200, cause ≤150, command ≤300, question ≤200, summary ≤800; `collectors`, `causes`, `cmds`: 1–3 items.
- Field order per step: `step`, `why`, then the payload; `done` is `step`, `fixed`, `summary`.
- Hidden characters: a string is invalid if any character's Unicode category is `Cc`, `Cf` or `Cs` (Zkaria's choice).
- Schema keywords allowed (llama.cpp supports them): `oneOf`, `type`, `properties`, `required`, `additionalProperties`, `const`, `enum`, `items`, `minItems`, `maxItems`, `minLength`, `maxLength`.
- No v1 file changes. Branch `v2-phase-1-tool-schema`. Commits end with `Co-Authored-By: Claude <noreply@anthropic.com>`. Nobody pushes without Zkaria's OK.

## Review Focus

1. **Odd JSON at the top level** (`[]`, `null`, `"hi"`): a `ReplyError`, never a crash. (Task 3)
2. **Wrong types inside lists** (`"cmds": [1]`, `"cmds": "df -h"`): a `ReplyError`, never a `TypeError`. (Task 3)
3. **A lone surrogate** (`"\ud800"`, which `json.loads` accepts): rejected as a hidden character. (Task 3)
4. **Whitespace-only strings** (`"   "` as why or cmd): rejected as empty. (Task 3)
5. **A probe with broken quotes** (`ls 'unterminated`) checked against the real v1 policy: rejected as not read-only, no exception. (Task 5)

---

### Task 1: Plan files and the wider model candidates in the docs

**Files:**
- Add: `plan/2026-12-07-phase-1-tool-schema.md` (this plan)
- Modify: `CLAUDE.md` §2 (the license and language lines), §6 (base model and output-contract lines), §7 (steps 1–2), §11 (model size, tool schema)
- Modify: `plan/2026-12-07-linux-ai-v2-design.md` §7.3 and the §8 rows for Phases 5 and 6
- Modify: `plan/CHECKLIST.md`: tick Phase 1's "Decide first" with pointers to the design; Phase 5 "Generic Qwen3 baseline" → "generic-model baseline"; Phase 6 candidates
- Modify: `plan/diagrams/01-linux-ai-board.svg` (Fine-tune box, the model-size question) and `plan/diagrams/04-roadmap.svg` (Phase 5 and 6 cards)

The candidates, everywhere: **Qwen3.5 2B, Granite 4.2 3B, Gemma 4 E2B, Ministral 3 3B**, with **Qwen3 1.7B** as the baseline. All are Apache-2.0, and the choice is made in Phase 6 by measurement. Fine-tuning is "QLoRA, or 16-bit LoRA where Unsloth advises it (Qwen3.5)". Remove the size figures that only held for Qwen3 ("~1.1 GB for 1.7B", "~2.5 GB for 4B").

- [ ] **Step 1: STOP. Show Zkaria the list of edits; wait for OK.**
- [ ] **Step 2: Make the edits.** Render both SVGs (`rsvg-convert`) and check that the text fits its box. Run the hidden-Unicode grep over the changed files.
- [ ] **Step 3: STOP. Show the diff (CLAUDE.md line by line) and the renders; wait for OK.**
- [ ] **Step 4: Commit** `docs(plan): add the Phase 1 plan; widen the model candidates (Qwen3.5, Granite 4.2, Gemma 4, Ministral 3)`

---

### Task 2: Close the hidden-Unicode gap in CI

The CLAUDE.md §10 range `\x{2060}-\x{2064}` misses the bidi isolates U+2066–2069, and U+061C (verified: a file with U+2066 passes today).

**Files:** Modify `.github/workflows/ci.yml`, `scripts/check.sh`, `CLAUDE.md` §10. In all three, the character class becomes `[\x{061C}\x{200B}-\x{200F}\x{202A}-\x{202E}\x{2060}-\x{206F}\x{FEFF}]`.

- [ ] **Step 1: Watch it fail first.** Plant U+2066 in `plan/_probe_tmp.md`; run `scripts/check.sh`. Expected: "no hidden Unicode" **passes** (the gap). Remove the file.
- [ ] **Step 2: Widen the class in the three files.**
- [ ] **Step 3: Check.** Plant U+2066 and U+061C again. Expected: `FAIL  no hidden Unicode in text files`, naming both files. Remove them. Run `scripts/check.sh` on the clean tree; the YAML still parses.
- [ ] **Step 4: STOP. Show the diff and the output; wait for OK.**
- [ ] **Step 5: Commit** `ci: catch bidi isolates (U+2066-2069) and U+061C in the hidden-Unicode check`

---

### Task 3: Reply types and `parse_reply` (the shape layer)

**Files:**
- Create: `v2/src/linux_ai/domain/reply.py`
- Test: `v2/tests/test_reply_parse.py`

**Interfaces — Produces** (in `linux_ai.domain.reply`):
- `class Step(enum.Enum)`: `OBSERVE = "observe"`, `HYPOTHESIZE = "hypothesize"`, `PROBE = "probe"`, `FIX = "fix"`, `VERIFY = "verify"`, `ROLLBACK = "rollback"`, `ASK = "ask"`, `DONE = "done"`
- `COLLECTORS: tuple[str, ...]` (the Global Constraints order); `WHY_MAX = 200`, `CAUSE_MAX = 150`, `CMD_MAX = 300`, `QUESTION_MAX = 200`, `SUMMARY_MAX = 800`, `LIST_MAX = 3`
- Frozen dataclasses, fields in this order: `Observe(why: str, collectors: tuple[str, ...])`, `Hypothesize(why: str, causes: tuple[str, ...])`, `Probe(why: str, cmds: tuple[str, ...])`, `Fix(why: str, cmd: str)`, `Verify(why: str, cmds: tuple[str, ...])`, `Rollback(why: str)`, `Ask(why: str, question: str)`, `Done(fixed: bool, summary: str)`
- `Decision = Union[Observe, Hypothesize, Probe, Fix, Verify, Rollback, Ask, Done]`; `STEP_TYPES: Mapping[Step, type]` from each step to its dataclass
- `class ReplyError(ValueError)`: its message is the one sentence sent back to the model
- `parse_reply(text: str) -> Decision`

**Rules,** checked in this order:
1. `json.loads` fails, including text before or after the object → `not valid JSON`.
2. Duplicate keys (`object_pairs_hook`) → `duplicate key: <k>`.
3. Not a dict → `the reply must be a JSON object`.
4. Missing `step` → `missing field: step`. Not one of the eight step names → `unknown step: <v>`.
5. Fields: a missing one → `missing field: <f>`; an extra one → `unexpected field: <f>`, checked in field order.
6. Each field, in order:
   - `fixed` must be a bool (`type(v) is bool`) → `fixed must be true or false`.
   - A string field must be a `str` → `<f> must be a string`. After `strip()` it must not be empty → `<f> must not be empty`. Longer than its limit → `<f> is longer than <N> characters`. A character in category Cc, Cf or Cs → `<f> contains a hidden or control character`.
   - A list field must be a `list` → `<f> must be a list`, with 1–3 items → `<f> must have 1 to 3 items`.
   - Each list item follows the string rules, named `<f>[<i>]`. A repeated item → `<f> has a repeated item`.
   - Each collector must be known → `unknown collector: <v>`.
7. Lists become tuples.

- [ ] **Step 1: Write the failing tests**

```python
VALID = [  # (text, expected Decision)
    ('{"step":"observe","why":"Start with the errors.","collectors":["errors","failed_units"]}', Observe("Start with the errors.", ("errors", "failed_units"))),
    ('{"step":"hypothesize","why":"Two causes fit.","causes":["bad config","port in use"]}', Hypothesize("Two causes fit.", ("bad config", "port in use"))),
    ('{"step":"probe","why":"Check nginx.","cmds":["nginx -t"]}', Probe("Check nginx.", ("nginx -t",))),
    ('{"step":"fix","why":"Add the missing semicolon.","cmd":"sed -i \'12s/$/;/\' /etc/nginx/sites-enabled/app"}', Fix("Add the missing semicolon.", "sed -i '12s/$/;/' /etc/nginx/sites-enabled/app")),
    ('{"step":"verify","why":"Is it up?","cmds":["systemctl is-active nginx"]}', Verify("Is it up?", ("systemctl is-active nginx",))),
    ('{"step":"rollback","why":"The fix made it worse."}', Rollback("The fix made it worse.")),
    ('{"step":"ask","why":"A recent change is likely.","question":"Did you edit any nginx file today?"}', Ask("A recent change is likely.", "Did you edit any nginx file today?")),
    ('  {"step":"done","fixed":true,"summary":"Fixed."}\n', Done(True, "Fixed.")),
]
INVALID = [  # (text, message fragment)
    ('nginx -t', "not valid JSON"),
    ('Sure! {"step":"rollback","why":"x"}', "not valid JSON"),
    ('{"step":"rollback","why":"x"} thanks', "not valid JSON"),
    ('[]', "the reply must be a JSON object"),
    ('null', "the reply must be a JSON object"),
    ('"hi"', "the reply must be a JSON object"),
    ('{"step":"rollback","why":"a","why":"b"}', "duplicate key: why"),
    ('{"why":"x"}', "missing field: step"),
    ('{"step":"run","why":"x"}', "unknown step: run"),
    ('{"step":3,"why":"x"}', "unknown step: 3"),
    ('{"step":"fix","why":"x"}', "missing field: cmd"),
    ('{"step":"rollback","why":"x","tier":"read_only"}', "unexpected field: tier"),
    ('{"step":"done","fixed":"yes","summary":"s"}', "fixed must be true or false"),
    ('{"step":"done","fixed":1,"summary":"s"}', "fixed must be true or false"),
    ('{"step":"rollback","why":""}', "why must not be empty"),
    ('{"step":"rollback","why":"   "}', "why must not be empty"),
    ('{"step":"rollback","why":"' + "w" * 201 + '"}', "why is longer than 200 characters"),
    ('{"step":"ask","why":"x","question":5}', "question must be a string"),
    ('{"step":"probe","why":"x","cmds":"df -h"}', "cmds must be a list"),
    ('{"step":"probe","why":"x","cmds":[]}', "cmds must have 1 to 3 items"),
    ('{"step":"probe","why":"x","cmds":["a","b","c","d"]}', "cmds must have 1 to 3 items"),
    ('{"step":"probe","why":"x","cmds":[1]}', "cmds[0] must be a string"),
    ('{"step":"probe","why":"x","cmds":["df -h","df -h"]}', "cmds has a repeated item"),
    ('{"step":"observe","why":"x","collectors":["gpu"]}', "unknown collector: gpu"),
    ('{"step":"fix","why":"x","cmd":""}', "cmd must not be empty"),
    ('{"step":"fix","why":"x","cmd":"' + "c" * 301 + '"}', "cmd is longer than 300 characters"),
    ('{"step":"hypothesize","why":"x","causes":["' + "c" * 151 + '"]}', "causes[0] is longer than 150 characters"),
    ('{"step":"done","fixed":false,"summary":"' + "s" * 801 + '"}', "summary is longer than 800 characters"),
    ('{"step":"fix","why":"x","cmd":"echo hi\\nrm -rf /"}', "cmd contains a hidden or control character"),
    ('{"step":"rollback","why":"x\\u202ey"}', "why contains a hidden or control character"),
    ('{"step":"rollback","why":"x\\u2066y"}', "why contains a hidden or control character"),
    ('{"step":"rollback","why":"x\\ud800y"}', "why contains a hidden or control character"),
]

@pytest.mark.parametrize("text, decision", VALID)
def test_valid_replies_parse(text, decision):
    assert parse_reply(text) == decision

@pytest.mark.parametrize("text, fragment", INVALID)
def test_bad_replies_are_rejected(text, fragment):
    with pytest.raises(ReplyError, match=re.escape(fragment)):
        parse_reply(text)

def test_design_examples_parse():  # the three examples in design §7, verbatim
    for text in DESIGN_EXAMPLES:
        parse_reply(text)
```

- [ ] **Step 2: Run them and watch them fail.** Run `cd v2 && python3 -m pytest tests/test_reply_parse.py -q`. Expected: `ModuleNotFoundError: No module named 'linux_ai.domain.reply'`.
- [ ] **Step 3: Implement `reply.py`** with the interfaces and rules above.
- [ ] **Step 4: Run them and watch them pass.** Run `cd v2 && python3 -m pytest -q`. Expected: `47 passed` (6 earlier + 8 valid + 32 invalid + 1 examples).
- [ ] **Step 5: STOP. Show the diff and the test output; wait for OK.**
- [ ] **Step 6: Commit** `feat(v2): add the reply types and a strict parser for the model's JSON replies`

---

### Task 4: `REPLY_SCHEMA` for llama-server

**Files:**
- Create: `v2/src/linux_ai/domain/reply_schema.py`
- Test: `v2/tests/test_reply_schema.py`

**Interfaces**
- Consumes: `Step`, `COLLECTORS`, the limit constants, `STEP_TYPES` (Task 3).
- Produces: `REPLY_SCHEMA: dict`. It's written out literally (Zkaria's choice): `{"oneOf": [<one object schema per step, in Step order>]}`. Each object schema is `{"type": "object", "properties": {...}, "required": [...], "additionalProperties": False}`, where:
  - `step` is `{"const": "<name>"}`;
  - strings are `{"type": "string", "minLength": 1, "maxLength": <limit>}`;
  - lists are `{"type": "array", "items": <string schema>, "minItems": 1, "maxItems": LIST_MAX}`;
  - collectors use `"items": {"enum": list(COLLECTORS)}`;
  - `fixed` is `{"type": "boolean"}`.
  The limits come from the Task 3 constants, never repeated as numbers.

- [ ] **Step 1: Write the failing tests**
  - `test_schema_fields_match_the_dataclasses`, parametrized over `Step` (8 cases): the step's schema has `required == ["step", *field names]` and `list(properties) == required`, with the field names from `dataclasses.fields(STEP_TYPES[step])`; its `step` property is `{"const": step.value}`.
  - `test_schema_uses_only_supported_keywords`: walking the schema, every key of a schema object is in the Global Constraints allow-list (property names under `properties` are not keywords).
  - `test_schema_limits_match_the_parser`: each `maxLength` and `maxItems` equals the Task 3 constant for its field.
  - `test_schema_collectors_match`: the collectors `enum` equals `list(COLLECTORS)`.
  - `test_schema_is_plain_json`: `json.loads(json.dumps(REPLY_SCHEMA)) == REPLY_SCHEMA`.
- [ ] **Step 2: Run them and watch them fail.** Expected: `ModuleNotFoundError: No module named 'linux_ai.domain.reply_schema'`.
- [ ] **Step 3: Write `REPLY_SCHEMA`.**
- [ ] **Step 4: Run them and watch them pass.** Run `cd v2 && python3 -m pytest -q`. Expected: `59 passed` (47 + 12).
- [ ] **Step 5: STOP. Show the diff and the test output; wait for OK.**
- [ ] **Step 6: Commit** `feat(v2): add the JSON schema that llama-server enforces on replies`

---

### Task 5: `check_tiers` (the policy layer)

**Files:**
- Create: `v2/src/linux_ai/domain/tiers.py`
- Test: `v2/tests/test_reply_tiers.py`

**Interfaces**
- Consumes: `Decision`, `Probe`, `Verify`, `Fix`, `ReplyError` (Task 3); `Tier`, `Verdict` from `zkzk_shared.domain.command_policy`.
- Produces: `check_tiers(decision: Decision, classify: Callable[[str], Verdict]) -> None`. For `Probe` and `Verify`, every command must be `READ_ONLY`, otherwise `ReplyError("cmds[<i>] is not read-only: writes must be alone")`, for the first offending command. For `Fix`, a `READ_ONLY` command raises `ReplyError("the fix command only reads: use probe for that")`. Other steps pass.

- [ ] **Step 1: Write the failing tests.** The fake `classify` is named `fake_classify` so Task 6 can import it. It returns `READ_ONLY` for `READ_ONLY_CMDS = {"df -h", "nginx -t", "systemctl status nginx", "systemctl status nginx --no-pager", "systemctl is-active nginx", "journalctl -u nginx -n 20 --no-pager"}`, `WRITES` for `{"systemctl restart nginx"}`, and `DANGEROUS` for anything else.
  - `test_read_only_batches_pass`, over `Probe` and `Verify` with `("df -h", "nginx -t")`: 2 cases.
  - `test_mixed_batch_is_rejected`, over `Probe` and `Verify` with `("systemctl status nginx", "systemctl restart nginx")`: 2 cases, message `cmds[1] is not read-only: writes must be alone`.
  - `test_fix_that_only_reads_is_rejected`: `Fix("x", "df -h")`.
  - `test_fix_that_writes_passes`, over `"systemctl restart nginx"` (WRITES) and `"rm -rf /tmp/x"` (DANGEROUS): 2 cases.
  - `test_steps_without_commands_pass`, over Observe, Hypothesize, Rollback, Ask and Done: 5 cases.
  - `test_real_policy_fits_the_port`: `classify = functools.partial(V1_POLICY.classify, paths=NO_FILES)`, with a local `FakePaths` and no files. `Probe("x", ("df -h",))` passes.
  - `test_broken_quotes_are_not_read_only` (Review Focus 5): with the same real-policy `classify`, `Probe("x", ("ls 'unterminated",))` raises `cmds[0] is not read-only`.
- [ ] **Step 2: Run them and watch them fail.** Expected: `ModuleNotFoundError: No module named 'linux_ai.domain.tiers'`.
- [ ] **Step 3: Implement `check_tiers`.**
- [ ] **Step 4: Run them and watch them pass.** Run `cd v2 && python3 -m pytest -q`. Expected: `73 passed` (59 + 14).
- [ ] **Step 5: STOP. Show the diff and the test output; wait for OK.**
- [ ] **Step 6: Commit** `feat(v2): reject replies whose commands have the wrong safety tier`

---

### Task 6: `v2/docs/tool-schema.md`, with tested examples

**Files:**
- Create: `v2/docs/tool-schema.md`
- Test: `v2/tests/test_tool_schema_doc.py`

**Content** (design §6–§10, written for people who will read or produce replies: the data engine, the fine-tune, contributors):
- the 8 steps and the runtime's part (baseline observe, snapshots, rollback);
- the field table and limits;
- the collectors;
- the results format;
- the two validation layers and what happens to a bad reply;
- how llama-server receives the schema (`response_format`).

Examples sit in fenced blocks, one reply per line. Exactly **8 valid examples**, one per step, in ` ```json ` blocks, and exactly **4 invalid examples** in ` ```json bad ` blocks (GitHub still highlights them as JSON), each with a line of explanation: a mixed batch, an extra field, a hidden character, and a missing `why`. The mixed batch only fails `check_tiers`, so the test checks both layers with the Task 5 fake.

- [ ] **Step 1: Write the failing tests**
  - `test_valid_examples_parse`, parametrized over each line of each ` ```json ` block (8 cases): `parse_reply` succeeds and `check_tiers` passes with `fake_classify`, imported from `test_reply_tiers`. The doc's valid probe and verify examples use only commands in `READ_ONLY_CMDS`.
  - `test_invalid_examples_fail`, over each line of each ` ```json bad ` block (4 cases): `parse_reply`, then `check_tiers`, raises `ReplyError`.
  - `test_every_step_has_a_valid_example`: the parsed valid examples cover all 8 steps.
  - `test_doc_names_every_collector`: every name in `COLLECTORS` appears in the doc.
- [ ] **Step 2: Run them and watch them fail.** Expected: `FileNotFoundError` for `v2/docs/tool-schema.md`.
- [ ] **Step 3: Write the doc.**
- [ ] **Step 4: Run them and watch them pass.** Run `cd v2 && python3 -m pytest -q`. Expected: `87 passed` (73 + 14).
- [ ] **Step 5: STOP. Show the doc and the test output; wait for OK.**
- [ ] **Step 6: Commit** `docs(v2): add tool-schema.md, the reply format for people, with tested examples`

---

### Task 7: Phase 1 wrap-up

- [ ] **Step 1:** Run `scripts/check.sh`. Expected: everything passes; bandit, semgrep and zizmor are skipped if not installed.
- [ ] **Step 2:** In `plan/CHECKLIST.md`, tick Phase 1's Build items and mark Phase 2 as NEXT. In `v2/README.md`, add a domain line saying it now holds the reply types, the schema and the parser, with a link to `docs/tool-schema.md`.
- [ ] **Step 3:** Final self-review of the branch: the design, the code-reviewer checklist, the Review Focus points 1–5.
- [ ] **Step 4: STOP. Show the summary and the review; wait for OK.**
- [ ] **Step 5: Commit** `docs(plan): mark Phase 1 done`. Then, with Zkaria's OK, push the branch, open a PR, and watch CI. Zkaria merges.
