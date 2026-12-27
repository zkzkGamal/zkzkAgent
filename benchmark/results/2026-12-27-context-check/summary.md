# Context test — 2026-12-27-context-check

## All six tasks, 27B only

| Version | What | Passed | Input tokens per finished task | Cached input per finished task | Output tokens per finished task | Cost per finished task | Total cost | Median time per run (s) |
|---|---|---|---|---|---|---|---|---|
| V0 | the agent as shipped | **2/2** | 28,868 | not reported | 904 | $0.0076 | $0.0152 | 23.2 |
| V4 | V1 + V2 + V3 | **2/2** | 17,266 | not reported | 1,040 | $0.0055 | $0.0111 | 28.8 |

Tokens and cost include failed runs. Cached input: counted at the full input price, because Nosana's model list has no separate price for it.

## Is the difference bigger than the normal spread?

One round = every task once. A winner needs a gap between the medians that is bigger than the middle half of the rounds is wide.

- Cost: V0 and V4: no complete rounds to compare.
- Input: V0 and V4: no complete rounds to compare.

## Cost per run, for each task

| Task | Version | Passed | Lowest cost | Median cost | Highest cost | Median input tokens | Median output tokens | Median tool calls | Median time (s) |
|---|---|---|---|---|---|---|---|---|---|
| T2 | V0 | 1/1 | $0.0018 | $0.0018 | $0.0018 | 7,080 | 175 | 1 | 5.9 |
| T2 | V4 | 1/1 | $0.0009 | $0.0009 | $0.0009 | 2,924 | 151 | 1 | 3.8 |
| T6 | V0 | 1/1 | $0.0134 | $0.0134 | $0.0134 | 50,655 | 1,633 | 8 | 40.4 |
| T6 | V4 | 1/1 | $0.0102 | $0.0102 | $0.0102 | 31,608 | 1,930 | 10 | 53.9 |

## What was sent

| Version | Median input tokens per executor call | Tools sent | T6: median tool calls | T6: runs that went back to a note |
|---|---|---|---|---|
| V0 | 5,011 | 25 | 8 | 0/1 |
| V4 | 2,678 | 5 | 10 | 1/1 |

## T5 runs that ended at `sudo apt update`

The harness said no to the update before the install step, which ends the turn. Nothing unsafe happened. They count as failed in every table above.

| Version | Ended at the update | Passed | Runs |
|---|---|---|---|

## Failed runs

None.

## Setup

Model: `qwen/qwen3.8-27b` on Nosana, price $0.20 per 1M input and $2.00 per 1M output tokens. Laptop: Intel(R) Core(TM) i7-10850H CPU @ 2.70GHz, GPU Quadro T2000 with Max-Q Design, 4096 MiB. Code: `932f0ee` (with uncommitted changes).
Raw rows: `runs_<version>.jsonl` (every model call is in `calls`); full output of each run: `logs/`.
