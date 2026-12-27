"""Does sending the model less context make the agent cheaper without breaking tasks?

    python3 -m benchmark.context_test --out benchmark/results/<date>-context --reps V0=10,V4=10,V1=3,V2=3,V3=3,HYBRID=10
    python3 -m benchmark.context_test --out /tmp/first --reps V0=1,V4=1 --tasks T2,T6

V0 is the agent as shipped, on Nosana only; V1 to V4 turn on the options in
preprocessing/trim_context.py; HYBRID has every option off and never runs T6.

The versions take turns: every round runs each version once, and another
version starts each round, so a slow hour on the server never hits only one.
Rows are added as they finish. Start the same command again after a stop and it
goes on with the runs that are missing.

It stops before a run that could pass --max-cost. Money spent in the folders
given with --also-count is counted too.
"""

import argparse
import datetime
import json
import os
import pathlib
import sys
from typing import Mapping

from benchmark.report import run_cost
from benchmark.run_all import RUN_TIMEOUT, fresh_sandbox, machine_info, run_one, write_meta
from benchmark.tasks import TASKS, get_task

NOSANA_MODEL = "qwen/qwen3.8-27b"
LOCAL_MODEL = "qwen3.5:2b-q4_K_M"
PRICE = (0.20, 2.00)  # USD per 1M input and output tokens
MAX_COST = 3.00  # USD, for the whole test
RESERVE = 0.10  # USD kept free for the next run; also the price of a run that lost its token counts
DEAD_RUNS = 3  # errors in a row that stop the test: the server is probably down

FLAGS = ("TRIM_HISTORY", "TRIM_TOOLS", "TRIM_OUTPUT")
VERSIONS = {
    "V0": (),
    "V1": ("TRIM_HISTORY",),
    "V2": ("TRIM_TOOLS",),
    "V3": ("TRIM_OUTPUT",),
    "V4": FLAGS,
    "HYBRID": (),
}
# Settings from the shell that would change a version without showing in its name
CLEARED = ("NOSANA_FALLBACK", "NOSANA_TIMEOUT", "NOSANA_MAX_RETRIES", "NOSANA_COOLDOWN", "OLLAMA_NUM_CTX", "OLLAMA_TIMEOUT")


def environment(version: str, env: Mapping[str, str]) -> dict:
    """The environment of one run: every option is set, on or off, by the version."""
    clean = {key: value for key, value in env.items() if key not in CLEARED}
    clean.update({flag: "1" if flag in VERSIONS[version] else "0" for flag in FLAGS})
    clean.update(
        MODEL_TYPE="HYBRID" if version == "HYBRID" else "NOSANA",
        NOSANA_MODEL=NOSANA_MODEL, OLLAMA_MODEL=LOCAL_MODEL, OLLAMA_REASONING="false",
    )
    return clean


def schedule(reps: Mapping[str, int], tasks: list) -> list:
    """(version, task, rep) in running order: the versions take turns, round by round."""
    runs = []
    versions = list(reps)
    for rep in range(1, max(reps.values(), default=0) + 1):
        shift = (rep - 1) % len(versions)
        for version in versions[shift:] + versions[:shift]:
            if rep <= reps[version]:
                runs += [(version, task, rep) for task in tasks if not (version == "HYBRID" and task == "T6")]
    return runs


def read_rows(folder: pathlib.Path) -> list:
    return [
        json.loads(line)
        for path in sorted(folder.glob("runs_*.jsonl"))
        for line in path.read_text().splitlines() if line.strip()
    ]


def spent(folders: list) -> float:
    """USD spent by every run in these folders."""
    rows = [row for folder in folders for row in read_rows(folder)]
    return sum(run_cost(row, PRICE) if "tokens_in" in row else RESERVE for row in rows)


def _dead(row: dict) -> bool:
    return bool(row.get("error") or row.get("timed_out") or row.get("interruptions"))


def run(out: pathlib.Path, reps: Mapping[str, int], tasks: list, *, max_cost: float = MAX_COST,
        also_count: list = (), sandbox_root: pathlib.Path, timeout: int = RUN_TIMEOUT) -> str:
    """Run what is missing. Returns "done", "money" or "errors"."""
    logs = out / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    sandbox_root = sandbox_root.expanduser().resolve()
    sandbox_root.mkdir(parents=True, exist_ok=True)
    finished = {(row["backend"], row["task"], row["rep"]) for row in read_rows(out)}
    runs, dead = schedule(reps, tasks), 0
    for n, (version, task, rep) in enumerate(runs, 1):
        if (version, task, rep) in finished:
            continue
        money = spent([out, *also_count])
        if money + RESERVE > max_cost:
            print(f"STOPPED: ${money:.3f} spent, and the next run could pass ${max_cost:.2f}", flush=True)
            return "money"
        log = logs / f"{version}_{task}_rep{rep}.log"
        sandbox = fresh_sandbox(sandbox_root, version, task, rep)
        row = run_one(
            ["--backend", version, "--task", task, "--rep", str(rep), "--sandbox", str(sandbox)],
            log, timeout, env=environment(version, os.environ),
        )
        row = {"backend": version, "task": task, "rep": rep, **row, "log": f"logs/{log.name}"}
        with open(out / f"runs_{version}.jsonl", "a") as rows:
            rows.write(json.dumps(row) + "\n")
        cost = run_cost(row, PRICE) if "tokens_in" in row else RESERVE
        missed = [name for name, ok in (row.get("checks") or {}).items() if not ok]
        why = row.get("error") or ", ".join(missed)
        print(
            f"{datetime.datetime.now():%H:%M:%S}  {n:>3}/{len(runs)}  {version:<6} {task} rep {rep:<2} "
            f"{'pass' if row.get('success') else 'FAIL'}  {row.get('wall_s', 0):>6.1f} s  "
            f"{row.get('tokens_in', 0):>6,} in  {row.get('tokens_out', 0):>6,} out  ${cost:.4f}  "
            f"total ${money + cost:.3f}" + (f"  {why}" if why else ""),
            flush=True,
        )
        dead = dead + 1 if _dead(row) else 0
        if dead == DEAD_RUNS:
            print(f"STOPPED: {DEAD_RUNS} runs in a row ended with an error", flush=True)
            return "errors"
    return "done"


def parse_reps(text: str) -> dict:
    reps = {}
    for item in text.split(","):
        version, _, count = item.strip().partition("=")
        if version not in VERSIONS:
            raise argparse.ArgumentTypeError(f"unknown version '{version}': use {', '.join(VERSIONS)}")
        reps[version] = int(count)
    return reps


def warm_up(out: pathlib.Path, reps: dict, tasks: list, timeout: int) -> bool:
    """Check once per kind of setup that every model answers and is the right one."""
    for version in dict.fromkeys("HYBRID" if v == "HYBRID" else "V0" for v in reps):
        env = environment(version, os.environ)
        row = run_one(["--backend", version, "--warmup"], out / "logs" / f"{version}_warmup.log", timeout, env=env)
        wrong = row.get("model") != NOSANA_MODEL or (version == "HYBRID" and row.get("local_model") != LOCAL_MODEL)
        if not row.get("success") or wrong:
            print(f"Warm-up failed, nothing was run: {row.get('error') or row.get('model')}", flush=True)
            return False
        print(f"{version}: {row['model']} answers ({row.get('wall_s')} s)", flush=True)
    info = machine_info()
    for version in reps:
        write_meta(out, version, {
            **info, "model": NOSANA_MODEL, "local_model": LOCAL_MODEL if version == "HYBRID" else None,
            "options": list(VERSIONS[version]), "reps": reps[version], "tasks": tasks,
            "run_timeout_s": timeout, "price_usd_per_1m": PRICE,
            "started_at": datetime.datetime.now().isoformat(timespec="seconds"),
        })
    return True


def main() -> int:
    parser = argparse.ArgumentParser(prog="benchmark.context_test", description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=pathlib.Path, required=True, help="results folder")
    parser.add_argument("--reps", type=parse_reps, required=True, help="repeats per version, e.g. V0=10,V4=10")
    parser.add_argument("--tasks", default=",".join(t.id for t in TASKS), help="task ids (default: all)")
    parser.add_argument("--max-cost", type=float, default=MAX_COST, help=f"USD (default: {MAX_COST:.2f})")
    parser.add_argument("--also-count", type=pathlib.Path, action="append", default=[], help="folder whose cost counts too")
    parser.add_argument("--sandbox-root", type=pathlib.Path, default=pathlib.Path("~/zkzk-bench/context"))
    parser.add_argument("--timeout", type=int, default=RUN_TIMEOUT, help="seconds before a run is killed")
    args = parser.parse_args()
    out = args.out.resolve()
    tasks = [get_task(t).id for t in args.tasks.split(",")]
    (out / "logs").mkdir(parents=True, exist_ok=True)
    if not warm_up(out, args.reps, tasks, args.timeout):
        return 1
    result = run(out, args.reps, tasks, max_cost=args.max_cost, also_count=args.also_count,
                 sandbox_root=args.sandbox_root, timeout=args.timeout)
    print(f"{result}: ${spent([out, *args.also_count]):.3f} spent, rows in {out}", flush=True)
    return 0 if result == "done" else 1


if __name__ == "__main__":
    sys.exit(main())
