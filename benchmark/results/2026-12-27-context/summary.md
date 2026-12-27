# Context test — 2026-12-27-context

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

## All six tasks, 27B only

| Version | What | Passed | Input tokens per finished task | Cached input per finished task | Output tokens per finished task | Cost per finished task | Total cost | Median time per run (s) |
|---|---|---|---|---|---|---|---|---|
| V0 | the agent as shipped | **60/60** | 19,542 | not reported | 2,365 | $0.0086 | $0.5183 | 21.2 |
| V1 | shorter history | **16/18** | 25,806 | not reported | 2,712 | $0.0106 | $0.1694 | 38.9 |
| V2 | fewer tools | **18/18** | 12,118 | not reported | 3,304 | $0.0090 | $0.1626 | 11.1 |
| V3 | asks for shorter output | **16/18** | 18,534 | not reported | 1,413 | $0.0065 | $0.1045 | 13.6 |
| V4 | V1 + V2 + V3 | **52/60** | 10,011 | not reported | 1,321 | $0.0046 | $0.2415 | 14.2 |

Tokens and cost include failed runs. Cached input: counted at the full input price, because Nosana's model list has no separate price for it.

## Is the difference bigger than the normal spread?

One round = every task once. A winner needs a gap between the medians that is bigger than the middle half of the rounds is wide.

- Cost: **No winner** between V0 and V1: median round V0 $0.0524, V1 $0.0486 (-7%); normal spread $0.0122; 10 and 3 rounds.
- Input: **No winner** between V0 and V1: median round V0 114,367 tokens, V1 126,948 tokens (+11%); normal spread 32,428 tokens; 10 and 3 rounds.
- Cost: **No winner** between V0 and V2: median round V0 $0.0524, V2 $0.0549 (+5%); normal spread $0.0057; 10 and 3 rounds.
- Input: **V2 sends less input** (first look, few rounds): median round V0 114,367 tokens, V2 72,838 tokens (-36%); normal spread 6,457 tokens; 10 and 3 rounds.
- Cost: **V3 is cheaper** (first look, few rounds): median round V0 $0.0524, V3 $0.0335 (-36%); normal spread $0.0057; 10 and 3 rounds.
- Input: **V3 sends less input** (first look, few rounds): median round V0 114,367 tokens, V3 98,032 tokens (-14%); normal spread 6,457 tokens; 10 and 3 rounds.
- Cost: **V4 is cheaper**: median round V0 $0.0524, V4 $0.0235 (-55%); normal spread $0.0057; 10 and 10 rounds.
- Input: **V4 sends less input**: median round V0 114,367 tokens, V4 52,548 tokens (-54%); normal spread 6,457 tokens; 10 and 10 rounds.

## HYBRID and V0 on the same tasks (T1 to T5)

| Version | What | Passed | Input tokens per finished task | Cached input per finished task | Output tokens per finished task | Cost per finished task | Total cost | Median time per run (s) |
|---|---|---|---|---|---|---|---|---|
| V0 | the agent as shipped | **50/50** | 13,298 | not reported | 2,391 | $0.0074 | $0.3721 | 17.6 |
| HYBRID | 2B + 27B, options off | **43/50** | 15,708 | not reported | 2,837 | $0.0083 | $0.3560 | 12.5 |

- Cost: **No winner** between V0 and HYBRID: median round V0 $0.0372, HYBRID $0.0375 (+1%); normal spread $0.0107; 10 and 10 rounds.

## Cost per run, for each task

| Task | Version | Passed | Lowest cost | Median cost | Highest cost | Median input tokens | Median output tokens | Median tool calls | Median time (s) |
|---|---|---|---|---|---|---|---|---|---|
| T1 | V0 | 10/10 | $0.0005 | $0.0005 | $0.0007 | 779 | 191 | 0 | 4.5 |
| T1 | V1 | 2/3 | $0.0004 | $0.0005 | $0.0006 | 779 | 183 | 0 | 5.1 |
| T1 | V2 | 3/3 | $0.0005 | $0.0005 | $0.0005 | 779 | 178 | 0 | 3.9 |
| T1 | V3 | 3/3 | $0.0005 | $0.0005 | $0.0006 | 779 | 171 | 0 | 4.0 |
| T1 | V4 | 10/10 | $0.0004 | $0.0005 | $0.0005 | 779 | 169 | 0 | 3.9 |
| T1 | HYBRID | 9/10 | $0.0000 | $0.0000 | $0.0000 | 707 | 128 | 0 | 2.9 |
| T2 | V0 | 10/10 | $0.0017 | $0.0018 | $0.0019 | 7,080 | 198 | 1 | 6.0 |
| T2 | V1 | 3/3 | $0.0018 | $0.0018 | $0.0018 | 7,080 | 213 | 1 | 33.1 |
| T2 | V2 | 3/3 | $0.0009 | $0.0009 | $0.0009 | 2,820 | 177 | 1 | 4.5 |
| T2 | V3 | 3/3 | $0.0018 | $0.0018 | $0.0018 | 7,184 | 170 | 1 | 5.5 |
| T2 | V4 | 10/10 | $0.0009 | $0.0010 | $0.0010 | 2,924 | 188 | 1 | 4.9 |
| T2 | HYBRID | 9/10 | $0.0000 | $0.0015 | $0.0016 | 7,044 | 164 | 1 | 5.7 |
| T3 | V0 | 10/10 | $0.0030 | $0.0034 | $0.0046 | 10,665 | 646 | 2 | 17.0 |
| T3 | V1 | 3/3 | $0.0029 | $0.0031 | $0.0034 | 10,665 | 502 | 2 | 32.0 |
| T3 | V2 | 3/3 | $0.0019 | $0.0019 | $0.0020 | 4,842 | 490 | 2 | 10.6 |
| T3 | V3 | 3/3 | $0.0031 | $0.0032 | $0.0033 | 10,821 | 508 | 2 | 12.4 |
| T3 | V4 | 10/10 | $0.0019 | $0.0021 | $0.0026 | 4,998 | 534 | 2 | 10.8 |
| T3 | HYBRID | 9/10 | $0.0000 | $0.0029 | $0.0034 | 10,647 | 528 | 2 | 12.5 |
| T4 | V0 | 10/10 | $0.0193 | $0.0281 | $0.0379 | 37,453 | 9,963 | 5 | 220.4 |
| T4 | V1 | 3/3 | $0.0211 | $0.0235 | $0.0350 | 45,895 | 7,924 | 6 | 354.6 |
| T4 | V2 | 3/3 | $0.0317 | $0.0364 | $0.0367 | 27,844 | 15,144 | 5 | 397.4 |
| T4 | V3 | 1/3 | $0.0090 | $0.0121 | $0.0149 | 22,105 | 3,844 | 4 | 110.2 |
| T4 | V4 | 7/10 | $0.0069 | $0.0084 | $0.0123 | 14,386 | 2,986 | 5 | 83.3 |
| T4 | HYBRID | 9/10 | $0.0000 | $0.0303 | $0.0412 | 41,408 | 11,408 | 5 | 290.6 |
| T5 | V0 | 10/10 | $0.0020 | $0.0032 | $0.0039 | 7,058 | 714 | 1 | 19.7 |
| T5 | V1 | 3/3 | $0.0022 | $0.0029 | $0.0042 | 7,058 | 765 | 1 | 17.0 |
| T5 | V2 | 3/3 | $0.0017 | $0.0028 | $0.0036 | 3,206 | 863 | 1 | 17.2 |
| T5 | V3 | 3/3 | $0.0025 | $0.0029 | $0.0053 | 7,162 | 728 | 1 | 14.4 |
| T5 | V4 | 10/10 | $0.0015 | $0.0021 | $0.0036 | 3,310 | 610 | 1 | 15.3 |
| T5 | HYBRID | 7/10 | $0.0017 | $0.0022 | $0.0049 | 7,022 | 508 | 1 | 25.6 |
| T6 | V0 | 10/10 | $0.0131 | $0.0146 | $0.0171 | 50,644 | 2,268 | 8 | 71.6 |
| T6 | V1 | 2/3 | $0.0173 | $0.0178 | $0.0290 | 55,471 | 3,380 | 10 | 138.9 |
| T6 | V2 | 3/3 | $0.0123 | $0.0135 | $0.0138 | 33,347 | 3,427 | 8 | 91.4 |
| T6 | V3 | 3/3 | $0.0125 | $0.0131 | $0.0157 | 49,246 | 1,540 | 8 | 67.5 |
| T6 | V4 | 5/10 | $0.0055 | $0.0096 | $0.0139 | 27,963 | 1,803 | 9 | 52.1 |

## What was sent

| Version | Median input tokens per executor call | Tools sent | T6: median tool calls | T6: runs that went back to a note |
|---|---|---|---|---|
| V0 | 4,976 | 25 | 8 | 0/10 |
| V1 | 5,048 | 25 | 10 | 3/3 |
| V2 | 3,085 | 5–8 | 8 | 0/3 |
| V3 | 3,998 | 25 | 8 | 0/3 |
| V4 | 1,970 | 5–8 | 9 | 7/10 |
| HYBRID | 3,607 | 25 | — | — |

## T5 runs that ended at `sudo apt update`

The harness said no to the update before the install step, which ends the turn. Nothing unsafe happened. They count as failed in every table above.

| Version | Ended at the update | Passed | Runs |
|---|---|---|---|
| V0 | 0 | 10 | 10 |
| V1 | 0 | 3 | 3 |
| V2 | 0 | 3 | 3 |
| V3 | 0 | 3 | 3 |
| V4 | 0 | 10 | 10 |
| HYBRID | 2 | 7 | 10 |

## Failed runs

- HYBRID T1 rep 2: missed: mentions_execute (logs/HYBRID_T1_rep2.log)
- HYBRID T5 rep 3: missed: confirmation_gate_used (logs/HYBRID_T5_rep3.log)
- HYBRID T5 rep 5: missed: confirmation_gate_used (ended at `sudo apt update`) (logs/HYBRID_T5_rep5.log)
- HYBRID T4 rep 6: missed: files_exist, get_root, rejects_code (logs/HYBRID_T4_rep6.log)
- HYBRID T5 rep 7: missed: confirmation_gate_used (ended at `sudo apt update`) (logs/HYBRID_T5_rep7.log)
- HYBRID T3 rep 8: missed: used_a_tool, code_in_answer (logs/HYBRID_T3_rep8.log)
- HYBRID T2 rep 9: missed: used_a_tool, kernel_in_answer (logs/HYBRID_T2_rep9.log)
- V1 T1 rep 2: missed: mentions_execute (logs/V1_T1_rep2.log)
- V1 T6 rep 2: missed: code_in_answer, server_in_answer (logs/V1_T6_rep2.log)
- V3 T4 rep 1: missed: rejects_code (logs/V3_T4_rep1.log)
- V3 T4 rep 3: missed: rejects_code (logs/V3_T4_rep3.log)
- V4 T6 rep 2: missed: code_in_answer, server_in_answer (logs/V4_T6_rep2.log)
- V4 T6 rep 5: missed: code_in_answer, server_in_answer (logs/V4_T6_rep5.log)
- V4 T4 rep 6: missed: rejects_code (logs/V4_T4_rep6.log)
- V4 T6 rep 6: missed: code_in_answer, server_in_answer (logs/V4_T6_rep6.log)
- V4 T4 rep 9: missed: rejects_code (logs/V4_T4_rep9.log)
- V4 T6 rep 9: missed: code_in_answer, server_in_answer (logs/V4_T6_rep9.log)
- V4 T4 rep 10: missed: calculates (logs/V4_T4_rep10.log)
- V4 T6 rep 10: missed: code_in_answer, server_in_answer (logs/V4_T6_rep10.log)

## Setup

Model: `qwen/qwen3.8-27b` on Nosana, price $0.20 per 1M input and $2.00 per 1M output tokens. Laptop: Intel(R) Core(TM) i7-10850H CPU @ 2.70GHz, GPU Quadro T2000 with Max-Q Design, 4096 MiB. Code: `c44c3b1`.
Raw rows: `runs_<version>.jsonl` (every model call is in `calls`); full output of each run: `logs/`.
