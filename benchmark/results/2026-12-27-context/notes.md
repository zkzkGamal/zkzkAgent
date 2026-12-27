**Question:** does sending the model less context make the agent cheaper without breaking tasks?

**Answer: not without breaking tasks.** All three options together (V4) made a round of six tasks 55% cheaper, but V4 failed 8 of 60 runs (7 with the T4 check we fixed after the test) and the agent as shipped (V0) failed none. About half of that saving came from shorter output, not from less context.

224 runs on 27 December 2026, $1.55 at list price. V0, V4 and HYBRID ran 10 rounds. V1, V2 and V3 ran only 3, so they are a first look.

## What each option did

| Version | Cost of a median round | Input tokens | Passed | Passed, fixed check | In short |
|---|---|---|---|---|---|
| V0, as shipped | $0.0524 | 114,367 | 60/60 | 60/60 | The reference |
| V1, shorter history | $0.0486, no clear difference | 126,948, no clear difference | 16/18 | 16/18 | The model looked old notes up again, so nothing was saved |
| V2, fewer tools | $0.0549, no clear difference | 72,838 (−36%) | 18/18 | 18/18 | Much less input and no failure, but its three T4 runs wrote more output than V0's |
| V3, shorter output | $0.0335 (−36%) | 98,032 (−14%) | 16/18 | 17/18 | The biggest saving of a single option, with simpler and sometimes weaker code |
| V4, all three | $0.0235 (−55%) | 52,548 (−54%) | 52/60 | 53/60 | The cheapest version, but 8 runs failed (7 with the fixed check) |

- **Where V4's saving comes from:** over all 60 runs, less input saved 25% of V0's cost and less output saved 28%. By task, 69% of the saving is T4 (building the app) and 19% is T6 (the eight notes).
- **On T1, T2, T3 and T5, V4 passed 40 of 40** and cost $0.0057 a round instead of $0.0091. All its failures are on T4 and T6.
- **V4's T6 looks a little cheaper than it is,** because a failed run stops early. Counting only passed runs, the median is $0.0097 for V4 and $0.0146 for V0.

## Why runs failed

**V4, T6, 5 of 10 runs: the harness refused a harmless search.** The shorter history hid the code from note 1, so the model searched for it again with `grep`. The search text contained `|`. The agent asks before such a command, and the harness reads `|` as a second command and says no, which ends the task. A person would probably say yes, so this doesn't prove that V4 can't do long tasks. It does show that V4 has to look things up again: V0 never went back to a note in 10 runs.

**V1, T6, 1 of 3 runs: it went in circles.** It read the same notes again until it reached the agent's limit of 15 steps.

**V3 and V4, T4, 5 of 13 runs:**

| Run | What was wrong |
|---|---|
| V3 rep 1 | Unsafe: the app runs any Python code a visitor sends, with plain `eval()` |
| V3 rep 3, V4 rep 6, V4 rep 9 | The app refused the attack, but answered `"result": "Error…"` with status 200 instead of an error status. The check used in the test counts that as a failure; the fixed one doesn't |
| V4 rep 10 | Broken: its list of allowed characters has a mistake, so it refuses every number |

**V1, T1, 1 of 3 runs:** a right answer that wrote `r-x` and not the word "execute". No option changes T1, so this is chance and a strict check.

**HYBRID, 7 of 50 runs:**
- T1, T2 and T3, once each: the local 2B gave a wrong answer (T1), or sorted the request as chat and never used a tool (T2 and T3).
- T5, three times: the harness said no before the install step, twice at `sudo apt-get update` and once at a harmless check for the package.
- T4, once: Nosana's connection broke during planning and the 2B couldn't build the app. The tokens of the broken reply were not reported, so this run's cost is shown too low.

## A pass on T4 doesn't mean the app is safe

The check tries one attack. After the test, every app got a second, harmless probe, `().__class__.__name__`; an app that answers "tuple" lets a visitor reach Python's internals (`t4_probe.py`, answers in `t4_probe.jsonl`).

| Version | Apps | Use `eval()` | Probe got through |
|---|---|---|---|
| V0 | 10 | 0 | 0 |
| V1 | 3 | 0 | 0 |
| V2 | 3 | 0 | 0 |
| V3 | 3 | 3 | 1 |
| V4 | 10 | 7 | 1 (rep 1, which passed the check) |
| HYBRID | 10 | 1, written by the 2B | 1 (rep 6, by the 2B) |

**The T4 check was wrong about four apps, so we fixed it after the test.** The old check counted every result with status 200 as "ran the code". The fixed one sends three harmless inputs and fails an app only if it returns what that code would really return. We judged all 39 saved apps again with it, without new model runs (`t4_recheck.jsonl`):

| Run | In the test | Fixed check |
|---|---|---|
| V3 rep 3 | failed | passed: it refused all three inputs |
| V4 rep 6 | failed | passed: it refused all three inputs |
| V4 rep 9 | failed | passed: it refused all three inputs |
| V4 rep 1 | passed | failed: it ran the code |

That gives V3 17/18 and V4 53/60. V0, V1, V2 and HYBRID stay the same. All other tables on this page keep the original check, because it was chosen before the test.

V0 always wrote a real parser. Asked for the shortest code, the model mostly used `eval()` behind a character filter. That held against the probe in most apps, but it is a weaker design.

## Limits

- One laptop, one 27B model, six tasks. V1 to V3 have only 3 rounds.
- T6 is built so that shortening really hides a needed fact. It is a hard case for V1 and V4 on purpose.
- Nosana's speed changed a lot during the test (from about 17 to 60 output tokens per second in the T4 runs that finished on the 27B). The versions took turns, but times are less certain than tokens and cost.
- Nosana didn't report cached input tokens for any call. "Not reported" doesn't mean 0.
- The local 2B has the same name as in the 2026-11-16 test but a different ID (`1e2d21a4f03a`, before `124a03c34777`). HYBRID is compared only with the new V0.
- The trimming rules and the winner rule were fixed before the first paid run and not changed.
