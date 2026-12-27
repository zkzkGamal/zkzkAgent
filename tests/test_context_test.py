"""The context test: the long task, the log of every call, the runner and the report."""

import json
import uuid

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from tests.fakes import tool_call


# --- T6 --------------------------------------------------------------------- #
def _notes(sandbox):
    from benchmark.tasks import get_task

    task = get_task("T6")
    facts = task.setup(sandbox)
    path, texts = sandbox / "start.txt", []
    while path:
        texts.append(path.read_text())
        following = [line for line in texts[-1].splitlines() if line.startswith("Next note: ")]
        path = type(sandbox)(following[0].removeprefix("Next note: ")) if following else None
    return task, facts, texts


def test_t6_is_a_chain_of_eight_notes(tmp_path):
    task, facts, texts = _notes(tmp_path)
    assert len(texts) == 8
    assert facts["code"] in texts[0] and not any(facts["code"] in text for text in texts[1:])
    assert facts["server"] in texts[-1] and not any(facts["server"] in text for text in texts[:-1])
    assert all(1200 < len(text) < 2500 for text in texts)
    assert "{sandbox}" not in task.render_prompt(tmp_path) and str(tmp_path) in task.render_prompt(tmp_path)


def test_t6_facts_differ_in_every_run(tmp_path):
    codes = set()
    for n in range(5):
        (tmp_path / str(n)).mkdir()
        codes.add(_notes(tmp_path / str(n))[1]["code"])
    assert len(codes) == 5


def test_t6_shortening_really_hides_the_code(tmp_path):
    from preprocessing.trim_context import shorten_history

    _, facts, texts = _notes(tmp_path)
    messages = [HumanMessage(content="follow the notes")]
    for n, text in enumerate(texts):
        messages += [tool_call("read_file", {"path": f"/n{n}"}, f"c{n}"),
                     ToolMessage(content=text, tool_call_id=f"c{n}", name="read_file")]
    assert facts["code"] in str(messages)
    assert facts["code"] not in str(shorten_history(messages))


def test_t6_passes_only_with_both_facts(tmp_path):
    task, facts, _ = _notes(tmp_path)

    def passed(answer):
        return all(task.check({"answer": answer, "tool_calls": [{"name": "read_file", "input": ""}]}, facts).values())

    assert passed(f"Code {facts['code']}, server {facts['server']}.")
    assert not passed(f"Code {facts['code']}.")
    assert not passed(f"Server {facts['server']}.")


# --- the log of every call ---------------------------------------------------- #
def _meter(*details):
    from benchmark.run_one import Meter

    meter = Meter()
    for cached in details:
        run_id = uuid.uuid4()
        meter.on_chat_model_start({}, [[HumanMessage(content="hi")]], run_id=run_id, metadata={"langgraph_node": "execute"},
                                  invocation_params={"_type": "openai-chat", "tools": [{}] * 7})
        usage = {"input_tokens": 100, "output_tokens": 5, "total_tokens": 105}
        if cached is not None:
            usage["input_token_details"] = {"cache_read": cached}
        message = AIMessage(content="x", usage_metadata=usage)
        meter.on_llm_end(LLMResult(generations=[[ChatGeneration(message=message)]]), run_id=run_id)
    return meter.as_row()


def test_every_call_is_logged():
    row = _meter(64)
    assert row["calls"] == [{"backend": "nosana", "node": "execute", "tools": 7, "messages": 1,
                             "tokens_in": 100, "cached": 64, "tokens_out": 5}]
    assert row["tokens_cached"] == 64


def test_cached_tokens_that_are_not_reported_are_not_zero():
    assert _meter(None, None)["tokens_cached"] is None
    assert _meter(None)["calls"][0]["cached"] is None
    assert _meter(0)["tokens_cached"] == 0


# --- the runner ---------------------------------------------------------------- #
def test_the_versions_take_turns():
    from benchmark.context_test import schedule

    runs = schedule({"V0": 2, "V4": 2, "V1": 1}, ["T2", "T6"])
    assert runs[:6] == [("V0", "T2", 1), ("V0", "T6", 1), ("V4", "T2", 1), ("V4", "T6", 1), ("V1", "T2", 1), ("V1", "T6", 1)]
    assert runs[6:] == [("V4", "T2", 2), ("V4", "T6", 2), ("V0", "T2", 2), ("V0", "T6", 2)]  # another one starts


def test_hybrid_never_runs_t6():
    from benchmark.context_test import schedule

    assert schedule({"HYBRID": 1}, ["T5", "T6"]) == [("HYBRID", "T5", 1)]


def test_each_version_sets_every_option_itself():
    from benchmark.context_test import VERSIONS, environment
    from preprocessing.trim_context import Options, options

    dirty = {"TRIM_HISTORY": "1", "TRIM_TOOLS": "1", "TRIM_OUTPUT": "1", "NOSANA_FALLBACK": "1", "HOME": "/h"}
    assert options(environment("V0", dirty)) == Options()
    assert options(environment("HYBRID", dirty)) == Options()
    assert options(environment("V1", {})) == Options(history=True)
    assert options(environment("V2", {})) == Options(tools=True)
    assert options(environment("V3", {})) == Options(output=True)
    assert options(environment("V4", {})) == Options(history=True, tools=True, output=True)
    assert {v: environment(v, {})["MODEL_TYPE"] for v in VERSIONS} == {
        "V0": "NOSANA", "V1": "NOSANA", "V2": "NOSANA", "V3": "NOSANA", "V4": "NOSANA", "HYBRID": "HYBRID"}
    assert environment("V0", dirty)["HOME"] == "/h" and "NOSANA_FALLBACK" not in environment("V0", dirty)


def _row(version="V0", task="T2", rep=1, tokens_in=1_200_000, tokens_out=0, success=True, **extra):
    return {"backend": version, "task": task, "rep": rep, "success": success, "tokens_in": tokens_in,
            "tokens_out": tokens_out, "tokens_cached": None, "wall_s": 5.0, "n_llm_calls": 3, "n_tool_calls": 1,
            "by_backend": {"nosana": {"calls": 3, "tokens_in": tokens_in, "tokens_out": tokens_out, "errors": 0}},
            **extra}


def _fake_runs(monkeypatch, make_row):
    from benchmark import context_test

    started = []

    def fake(run_args, log_path, timeout, env=None):
        args = dict(zip(run_args[::2], run_args[1::2]))
        started.append((args["--backend"], args["--task"], int(args["--rep"])))
        return make_row(*started[-1])

    monkeypatch.setattr(context_test, "run_one", fake)
    return started


def _run(tmp_path, reps, tasks=("T2",), **kwargs):
    from benchmark.context_test import run

    return run(tmp_path / "out", reps, list(tasks), sandbox_root=tmp_path / "box", **kwargs)


def test_it_stops_before_the_money_limit(tmp_path, monkeypatch):
    started = _fake_runs(monkeypatch, lambda v, t, r: _row(v, t, r))  # $0.24 a run
    assert _run(tmp_path, {"V0": 10}, max_cost=1.0) == "money"
    assert len(started) == 4  # a fifth could pass $1.00 with the reserve for one run


def test_money_spent_in_an_earlier_folder_counts(tmp_path, monkeypatch):
    from benchmark.context_test import spent

    old = tmp_path / "first"
    old.mkdir()
    (old / "runs_V0.jsonl").write_text(json.dumps(_row()) + "\n")
    assert spent([old]) == pytest.approx(0.24)
    started = _fake_runs(monkeypatch, lambda v, t, r: _row(v, t, r))
    _run(tmp_path, {"V0": 10}, max_cost=1.0, also_count=[old])
    assert len(started) == 3


def test_a_run_without_token_counts_costs_the_whole_reserve(tmp_path):
    from benchmark.context_test import RESERVE, spent

    (tmp_path / "runs_V0.jsonl").write_text(json.dumps({"backend": "V0", "task": "T4", "success": False, "timed_out": True}) + "\n")
    assert spent([tmp_path]) == RESERVE


def test_a_stopped_test_goes_on_where_it_stopped(tmp_path, monkeypatch):
    started = _fake_runs(monkeypatch, lambda v, t, r: _row(v, t, r, tokens_in=10))
    assert _run(tmp_path, {"V0": 1}) == "done"
    assert _run(tmp_path, {"V0": 3}) == "done"
    assert started == [("V0", "T2", 1), ("V0", "T2", 2), ("V0", "T2", 3)]
    assert len((tmp_path / "out" / "runs_V0.jsonl").read_text().splitlines()) == 3


def test_three_dead_runs_in_a_row_stop_the_test_and_stay_in_the_file(tmp_path, monkeypatch):
    started = _fake_runs(monkeypatch, lambda v, t, r: {"success": False, "error": "no result"})
    assert _run(tmp_path, {"V0": 10}) == "errors"
    rows = [json.loads(line) for line in (tmp_path / "out" / "runs_V0.jsonl").read_text().splitlines()]
    assert len(started) == len(rows) == 3 and rows[0]["error"] == "no result" and rows[0]["rep"] == 1


# --- the report ------------------------------------------------------------------ #
def _rounds(version, costs, task="T2"):
    """One run per round; `costs` in dollars, all of it input."""
    return [_row(version, task, n, tokens_in=round(cost / 0.2 * 1e6)) for n, cost in enumerate(costs, 1)]


def test_no_winner_inside_the_normal_spread():
    from benchmark.context_report import verdict

    same = verdict(_rounds("V0", [0.10, 0.12, 0.14, 0.16, 0.18]) + _rounds("V4", [0.09, 0.11, 0.13, 0.15, 0.17]), "V0", "V4", ["T2"])
    assert "no winner" in same.lower()
    clear = verdict(_rounds("V0", [0.10, 0.11, 0.12]) + _rounds("V4", [0.04, 0.05, 0.06]), "V0", "V4", ["T2"])
    assert "V4 is cheaper" in clear


def test_a_round_with_a_missing_task_is_not_compared():
    from benchmark.context_report import round_costs

    rows = _rounds("V0", [0.1, 0.2]) + _rounds("V0", [0.1], task="T3")
    assert round_costs(rows, "V0", ["T2", "T3"]) == [pytest.approx(0.2)]


def test_tokens_and_cost_count_failed_runs_but_divide_by_finished_ones():
    from benchmark.context_report import totals

    rows = [_row(tokens_in=1000, tokens_out=100), _row(rep=2, tokens_in=3000, tokens_out=300, success=False)]
    t = totals(rows)
    assert (t["passed"], t["runs"], t["tokens_in"], t["tokens_out"]) == (1, 2, 4000, 400)
    assert t["cost"] == pytest.approx((4000 * 0.2 + 400 * 2) / 1e6)
    assert t["cached"] is None  # not reported


def test_the_report_says_not_reported_and_lists_every_failure(tmp_path):
    from benchmark.context_report import write_summary

    apt = _row("V0", "T5", 1, tokens_in=10, success=False, checks={"confirmation_gate_used": False},
               denied_calls=[{"name": "run_command", "args": {"command": "sudo apt update"}}], log="logs/a.log")
    lost = _row("V0", "T6", 1, tokens_in=10, success=False, checks={"code_in_answer": False}, log="logs/b.log")
    rows = [_row("V0", "T2", 1), _row("V4", "T2", 1), apt, lost]
    for version in ("V0", "V4"):
        (tmp_path / f"runs_{version}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows if r["backend"] == version))
    text = write_summary(tmp_path)
    assert (tmp_path / "summary.md").read_text() == text
    assert "not reported" in text
    apt_part = text.split("## T5 runs that ended at `sudo apt update`")[1].split("\n## ")[0]
    assert "V0 | 1" in apt_part
    failures = text.split("## Failed runs")[1]
    assert "logs/a.log" in failures and "logs/b.log" in failures and "code_in_answer" in failures


def test_going_back_to_a_note_counts_with_any_tool():
    from benchmark.context_report import went_back

    def call(name, text):
        return {"name": name, "input": text}

    first, second = call("read_file", "{'path': '/b/start.txt'}"), call("read_file", "{'path': '/b/a1/note2.txt'}")
    assert went_back({"tool_calls": [first, second]}) == 0
    assert went_back({"tool_calls": [first, second, first]}) == 1
    assert went_back({"tool_calls": [first, second, first, call("run_command", "{'command': 'grep code /b/start.txt'}")]}) == 2
