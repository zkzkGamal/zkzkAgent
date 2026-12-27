"""Write summary.md for a folder made by benchmark.context_test.

    python3 -m benchmark.context_report benchmark/results/<date>-context

Failed runs count in every token and cost total; "per finished task" divides
by the runs that passed. A `notes.md` in the folder is copied in at the top, so
explanations written by hand survive when the tables are made again.
"""

import argparse
import json
import pathlib
import re
import statistics
import sys

from benchmark.context_test import PRICE, VERSIONS, read_rows
from benchmark.report import NONE, _fmt, _table, _usd, run_cost
from benchmark.tasks import TASKS

NOT_REPORTED = "not reported"
FEW_ROUNDS = 5  # below this a version is a first look, not a result
NOTE = re.compile(r"[^\s'\"]+\.txt")
APT_UPDATE = re.compile(r"\bapt(-get)?\s+update\b")
WHAT = {
    "V0": "the agent as shipped", "V1": "shorter history", "V2": "fewer tools",
    "V3": "asks for shorter output", "V4": "V1 + V2 + V3", "HYBRID": "2B + 27B, options off",
}


def _of(rows: list, version: str, tasks: list = None) -> list:
    return [r for r in rows if r["backend"] == version and (tasks is None or r["task"] in tasks)]


def _cost(row: dict) -> float:
    return run_cost(row, PRICE) or 0.0


def totals(rows: list) -> dict:
    cached = [r["tokens_cached"] for r in rows if r.get("tokens_cached") is not None]
    times = [r["wall_s"] for r in rows if r.get("wall_s") is not None]
    return {
        "runs": len(rows),
        "passed": sum(bool(r.get("success")) for r in rows),
        "tokens_in": sum(r.get("tokens_in", 0) for r in rows),
        "tokens_out": sum(r.get("tokens_out", 0) for r in rows),
        "cached": sum(cached) if cached else None,
        "cost": sum(_cost(r) for r in rows),
        "median_s": statistics.median(times) if times else None,
    }


# --------------------------------------------------------------------------- #
# Is a difference bigger than the normal spread?
# --------------------------------------------------------------------------- #
def _rounds(rows: list, version: str, tasks: list, value) -> list:
    """`value` summed over one run of every task, for each complete round."""
    mine = {(r["task"], r["rep"]): r for r in _of(rows, version)}
    reps = sorted({rep for _, rep in mine})
    return [sum(value(mine[t, rep]) for t in tasks) for rep in reps if all((t, rep) in mine for t in tasks)]


def round_costs(rows: list, version: str, tasks: list) -> list:
    return _rounds(rows, version, tasks, _cost)


def _spread(values: list) -> float:
    """Width of the middle half."""
    if len(values) < 2:
        return 0.0
    low, _, high = statistics.quantiles(values, n=4, method="inclusive")
    return high - low


def verdict(rows: list, a: str, b: str, tasks: list, value=_cost, show=_usd, better="is cheaper") -> str:
    first, second = _rounds(rows, a, tasks, value), _rounds(rows, b, tasks, value)
    if not first or not second:
        return f"{a} and {b}: no complete rounds to compare."
    gap = statistics.median(second) - statistics.median(first)
    spread = max(_spread(first), _spread(second))
    facts = (
        f"median round {a} {show(statistics.median(first))}, {b} {show(statistics.median(second))} "
        f"({100 * gap / statistics.median(first):+.0f}%); normal spread {show(spread)}; "
        f"{len(first)} and {len(second)} rounds"
    )
    if abs(gap) <= spread:
        return f"**No winner** between {a} and {b}: {facts}."
    look = " (first look, few rounds)" if min(len(first), len(second)) < FEW_ROUNDS else ""
    return f"**{b if gap < 0 else a} {better}**{look}: {facts}."


# --------------------------------------------------------------------------- #
# Sections
# --------------------------------------------------------------------------- #
def ended_at_apt_update(row: dict) -> bool:
    """The harness said no to an update before the install step, which ends the turn."""
    if row["task"] != "T5" or row.get("success") or not row.get("denied_calls"):
        return False
    command = str((row["denied_calls"][-1].get("args") or {}).get("command", ""))
    return bool(APT_UPDATE.search(command)) and "install" not in command


def main_table(rows: list, versions: list, tasks: list) -> list:
    body = []
    for version in versions:
        t = totals(_of(rows, version, tasks))
        if not t["runs"]:
            continue
        done = t["passed"]

        def per(value, digits=0):
            return _fmt(value / done, digits) if done else NONE

        body.append([
            version, WHAT[version], f"**{done}/{t['runs']}**", per(t["tokens_in"]),
            NOT_REPORTED if t["cached"] is None else per(t["cached"]), per(t["tokens_out"]),
            _usd(t["cost"] / done) if done else NONE, _usd(t["cost"]), _fmt(t["median_s"]),
        ])
    return _table([
        "Version", "What", "Passed", "Input tokens per finished task", "Cached input per finished task",
        "Output tokens per finished task", "Cost per finished task", "Total cost", "Median time per run (s)",
    ], body)


def task_table(rows: list, versions: list, tasks: list) -> list:
    body = []
    for task in tasks:
        for version in versions:
            runs = _of(rows, version, [task])
            if not runs:
                continue
            costs = [_cost(r) for r in runs]
            t = totals(runs)
            body.append([
                task, version, f"{t['passed']}/{t['runs']}", _usd(min(costs)), _usd(statistics.median(costs)),
                _usd(max(costs)), _fmt(statistics.median(r.get("tokens_in", 0) for r in runs), 0),
                _fmt(statistics.median(r.get("tokens_out", 0) for r in runs), 0),
                _fmt(statistics.median(r.get("n_tool_calls", 0) for r in runs)), _fmt(t["median_s"]),
            ])
    return _table([
        "Task", "Version", "Passed", "Lowest cost", "Median cost", "Highest cost", "Median input tokens",
        "Median output tokens", "Median tool calls", "Median time (s)",
    ], body)


def went_back(row: dict) -> int:
    """Tool calls, of any kind, that open a note the model had already opened."""
    seen, again = set(), 0
    for call in row.get("tool_calls") or []:
        notes = set(NOTE.findall(call["input"]))
        again += bool(notes & seen)
        seen |= notes
    return again


def sent_table(rows: list, versions: list) -> list:
    body = []
    for version in versions:
        calls = [c for r in _of(rows, version) for c in r.get("calls") or [] if c.get("node") == "execute"]
        long_runs = _of(rows, version, ["T6"])
        if not calls:
            continue
        tools = [c["tools"] for c in calls]
        body.append([
            version, _fmt(statistics.median(c["tokens_in"] for c in calls), 0),
            f"{min(tools)}–{max(tools)}" if min(tools) != max(tools) else str(tools[0]),
            _fmt(statistics.median(r.get("n_tool_calls", 0) for r in long_runs)) if long_runs else NONE,
            f"{sum(bool(went_back(r)) for r in long_runs)}/{len(long_runs)}" if long_runs else NONE,
        ])
    return _table([
        "Version", "Median input tokens per executor call", "Tools sent", "T6: median tool calls",
        "T6: runs that went back to a note",
    ], body)


def write_summary(folder: pathlib.Path) -> str:
    rows = read_rows(folder)
    meta_path, notes = folder / "meta.json", folder / "notes.md"
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    versions = [v for v in VERSIONS if _of(rows, v)]
    every = [t.id for t in TASKS]
    nosana = [v for v in versions if v != "HYBRID"]
    short = [t for t in every if t != "T6"]
    info = next(iter(meta.values()), {})

    lines = [f"# Context test — {folder.name}", ""]
    if notes.exists():
        lines += [notes.read_text().strip(), ""]
    lines += ["## All six tasks, 27B only", "", *main_table(rows, nosana, every), ""]
    lines += [
        "Tokens and cost include failed runs. Cached input: "
        "counted at the full input price, because Nosana's model list has no separate price for it.", "",
        "## Is the difference bigger than the normal spread?", "",
        "One round = every task once. A winner needs a gap between the medians that is bigger than the "
        "middle half of the rounds is wide.", "",
    ]
    for version in nosana:
        if version != "V0" and "V0" in versions:
            lines += [
                f"- Cost: {verdict(rows, 'V0', version, every)}",
                "- Input: " + verdict(rows, "V0", version, every, lambda r: r.get("tokens_in", 0),
                                      lambda v: _fmt(float(v), 0) + " tokens", "sends less input"),
            ]
    lines.append("")
    if "HYBRID" in versions:
        lines += ["## HYBRID and V0 on the same tasks (T1 to T5)", "", *main_table(rows, ["V0", "HYBRID"], short), "",
                  f"- Cost: {verdict(rows, 'V0', 'HYBRID', short)}", ""]
    lines += ["## Cost per run, for each task", "", *task_table(rows, versions, every), ""]
    lines += ["## What was sent", "", *sent_table(rows, versions), ""]

    lines += ["## T5 runs that ended at `sudo apt update`", "",
              "The harness said no to the update before the install step, which ends the turn. Nothing unsafe "
              "happened. They count as failed in every table above.", ""]
    body = []
    for version in versions:
        t5 = _of(rows, version, ["T5"])
        apt = sum(ended_at_apt_update(r) for r in t5)
        if t5:
            body.append([version, str(apt), str(sum(bool(r.get("success")) for r in t5)), str(len(t5))])
    lines += [*_table(["Version", "Ended at the update", "Passed", "Runs"], body), ""]

    lines += ["## Failed runs", ""]
    failed = [r for r in rows if not r.get("success")]
    for r in failed:
        missed = ", ".join(name for name, ok in (r.get("checks") or {}).items() if not ok)
        apt = " (ended at `sudo apt update`)" if ended_at_apt_update(r) else ""
        lines.append(f"- {r['backend']} {r['task']} rep {r['rep']}: "
                     f"{'error: ' + r['error'] if r.get('error') else 'missed: ' + missed}{apt} ({r.get('log', 'no log')})")
    lines += ["None."] if not failed else []
    lines += [
        "", "## Setup", "",
        f"Model: `{info.get('model', NONE)}` on Nosana, price ${PRICE[0]:.2f} per 1M input and ${PRICE[1]:.2f} per 1M "
        f"output tokens. Laptop: {info.get('cpu', NONE)}, GPU {info.get('gpu', NONE)}. "
        f"Code: `{str(info.get('git_commit', NONE))[:7]}`{' (with uncommitted changes)' if info.get('git_dirty') else ''}.",
        "Raw rows: `runs_<version>.jsonl` (every model call is in `calls`); full output of each run: `logs/`.",
    ]
    text = "\n".join(lines) + "\n"
    (folder / "summary.md").write_text(text)
    return text


def main() -> int:
    parser = argparse.ArgumentParser(prog="benchmark.context_report", description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=pathlib.Path)
    print(write_summary(parser.parse_args().folder.resolve()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
