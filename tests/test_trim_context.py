"""The context options change only what the model sees, and are off by default."""

import copy

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from tests.fakes import NOSANA_ROLES, ScriptedChatModel, fresh_state, install, tool_call

LONG = "x" * 300 + " the code is ZK-42 " + "y" * 1500
FLAGS = ("TRIM_HISTORY", "TRIM_TOOLS", "TRIM_OUTPUT")


@pytest.fixture(autouse=True)
def _options_off(monkeypatch):
    for flag in FLAGS:
        monkeypatch.delenv(flag, raising=False)


def _all_tools():
    from core.tools import __all__ as tools

    return tools


def _step(n: int, result: str = LONG, name: str = "read_file", args: dict = None) -> list:
    return [
        tool_call(name, args or {"path": f"/tmp/{n}.txt"}, f"c{n}"),
        ToolMessage(content=result, tool_call_id=f"c{n}", name=name),
    ]


def _history(steps: int) -> list:
    messages = [HumanMessage(content="read the notes")]
    for n in range(1, steps + 1):
        messages += _step(n)
    return messages


def _names(tools) -> list:
    return [t.name for t in tools]


# --- options ---------------------------------------------------------------- #
def test_every_option_is_off_by_default():
    from preprocessing.trim_context import options

    opts = options({})
    assert (opts.history, opts.tools, opts.output) == (False, False, False)


def test_options_turn_on_one_by_one():
    from preprocessing.trim_context import options

    assert options({"TRIM_HISTORY": "1"}).history and not options({"TRIM_HISTORY": "1"}).tools
    assert options({"TRIM_TOOLS": "true"}).tools
    assert options({"TRIM_OUTPUT": "on"}).output
    assert not options({"TRIM_OUTPUT": "0"}).output


# --- V1: shorter history ----------------------------------------------------- #
def test_the_last_two_steps_stay_complete():
    from preprocessing.trim_context import shorten_history

    short = shorten_history(_history(4))
    results = [m.content for m in short if isinstance(m, ToolMessage)]
    assert results[2:] == [LONG, LONG]
    assert all(len(r) < 400 and "ZK-42" not in r for r in results[:2])
    assert "read_file again" in results[0]


def test_two_steps_or_fewer_are_not_touched():
    from preprocessing.trim_context import shorten_history

    assert shorten_history(_history(2)) == _history(2)


def test_a_short_result_is_kept_as_it_is():
    from preprocessing.trim_context import shorten_history

    messages = [HumanMessage(content="hi"), *_step(1, "short"), *_step(2), *_step(3), *_step(4)]
    assert shorten_history(messages)[2].content == "short"


def test_an_old_write_file_keeps_its_path_and_loses_its_content():
    from preprocessing.trim_context import shorten_history

    args = {"working_directory": "/tmp/app", "file_path": "app.py", "content": LONG}
    messages = [HumanMessage(content="build"), *_step(1, "written", "write_file", args), *_step(2), *_step(3)]
    call = shorten_history(messages)[1].tool_calls[0]
    assert call["id"] == "c1" and call["name"] == "write_file"
    assert call["args"]["file_path"] == "app.py" and call["args"]["working_directory"] == "/tmp/app"
    assert len(call["args"]["content"]) < 200 and str(len(LONG)) in call["args"]["content"]


def test_the_saved_messages_are_never_changed():
    from preprocessing.trim_context import shorten_history

    args = {"working_directory": "/tmp/app", "file_path": "app.py", "content": LONG}
    messages = [HumanMessage(content="build"), *_step(1, LONG, "write_file", args), *_step(2), *_step(3), *_step(4)]
    before = copy.deepcopy(messages)
    shorten_history(messages)
    assert messages == before


def test_a_shortened_step_keeps_the_same_text_in_later_calls():
    from preprocessing.trim_context import shorten_history

    earlier, later = shorten_history(_history(4)), shorten_history(_history(7))
    assert later[:5] == earlier[:5]  # request and steps 1 and 2: already shortened, now fixed


def test_every_tool_call_keeps_its_result():
    from langchain_openai.chat_models.base import _convert_message_to_dict

    from preprocessing.trim_context import shorten_history

    two_calls = AIMessage(content="", tool_calls=[
        {"name": "read_file", "args": {"path": "/a"}, "id": "a"},
        {"name": "read_file", "args": {"path": "/b"}, "id": "b"},
    ])
    messages = [HumanMessage(content="read"), two_calls,
                ToolMessage(content=LONG, tool_call_id="a", name="read_file"),
                ToolMessage(content=LONG, tool_call_id="b", name="read_file"), *_step(1), *_step(2)]
    sent = [_convert_message_to_dict(m) for m in shorten_history(messages)]
    asked = [c["id"] for m in sent for c in m.get("tool_calls", [])]
    answered = [m["tool_call_id"] for m in sent if m["role"] == "tool"]
    assert asked == answered == ["a", "b", "c1", "c2"]


# --- V2: fewer tools ---------------------------------------------------------- #
@pytest.mark.parametrize("request_text, needed", [  # none of these is a benchmark prompt
    ("Uninstall gimp please", {"remove_package"}),
    ("is the wifi on?", {"enable_wifi", "check_internet"}),
    ("Firefox is frozen, kill it", {"kill_process", "find_process"}),
    ("How much memory does this laptop have?", {"run_command"}),
    ("Write a bash script that renames my photos", {"write_file"}),
    ("Empty the trash", {"empty_trash"}),
    ("Search the web for the newest Debian release", {"duckduckgo_search"}),
    ("deploy the frontend", {"run_deploy_script"}),
    ("Read my notes folder and list what is in it", {"read_file", "get_files_info"}),
])
def test_the_request_picks_five_to_eight_tools(request_text, needed):
    from preprocessing.trim_context import pick_tools

    names = _names(pick_tools([HumanMessage(content=request_text)], _all_tools()))
    assert needed <= set(names)
    assert 5 <= len(names) <= 8


@pytest.mark.parametrize("request_text", [
    "do the thing we talked about",  # nothing matches
    "Install vlc, delete my old downloads, search the web for codecs and deploy the frontend",  # too much
    "",
])
def test_all_tools_are_sent_when_the_rules_are_not_sure(request_text):
    from preprocessing.trim_context import pick_tools

    assert _names(pick_tools([HumanMessage(content=request_text)], _all_tools())) == _names(_all_tools())


def test_words_inside_a_path_do_not_count():
    from preprocessing.trim_context import pick_tools

    names = _names(pick_tools([HumanMessage(content="Read /srv/install/deploy/wifi.txt")], _all_tools()))
    assert "install_package" not in names and "enable_wifi" not in names
    assert "read_file" in names


def test_an_approved_plan_decides_the_tools():
    from agent_nodes.handover import PLAN_HINT
    from preprocessing.trim_context import pick_tools

    plan = "1. Folder: create_project_folder\n2. Files: write_file\n3. Editor: open_vscode"
    messages = [HumanMessage(content="Install, search the web, deploy"), AIMessage(content=plan + PLAN_HINT),
                HumanMessage(content="ok")]
    names = _names(pick_tools(messages, _all_tools()))
    assert {"create_project_folder", "write_file", "open_vscode"} <= set(names)
    assert "install_package" not in names and 5 <= len(names) <= 8


def test_the_tools_stay_the_same_for_the_whole_task_and_keep_their_order():
    from preprocessing.trim_context import pick_tools

    start = [HumanMessage(content="an older task: empty the trash"), AIMessage(content="done"),
             HumanMessage(content="Read my notes")]
    first = pick_tools(start, _all_tools())
    later = pick_tools([*start, *_step(1, "install wifi deploy"), *_step(2)], _all_tools())
    assert _names(first) == _names(later)
    everything = _names(_all_tools())
    assert _names(first) == sorted(_names(first), key=everything.index)


def test_the_rules_never_look_at_benchmark_tasks():
    import inspect

    from preprocessing import trim_context

    source = inspect.getsource(trim_context).lower()
    for word in ("benchmark", "cowsay", "calc_app", "project_code", "zkzk-bench"):
        assert word not in source


# --- the system prompt --------------------------------------------------------- #
def test_the_prompt_lists_only_the_sent_tools():
    from agent_nodes.execute_node import execution_prompt
    from preprocessing.trim_context import Options, pick_tools, system_prompt

    tools = pick_tools([HumanMessage(content="Read my notes")], _all_tools())
    text = system_prompt(execution_prompt[0].content, "execute", Options(tools=True), tools)
    listed = text.split("## Available Tools", 1)[1]
    assert "read_file" in listed and "empty_trash" not in listed and "Deploy:" not in listed
    assert text.split("## Available Tools")[0] == execution_prompt[0].content.split("## Available Tools")[0]


def test_the_prompt_does_not_change_with_every_option_off():
    from agent_nodes.execute_node import execution_prompt
    from preprocessing.trim_context import Options, system_prompt

    text = execution_prompt[0].content
    assert system_prompt(text, "execute", Options(), _all_tools()) == text
    assert system_prompt("plan it", "plan", Options()) == "plan it"


def test_shorter_output_is_asked_for_without_a_token_cap():
    from preprocessing.trim_context import Options, system_prompt

    for role in ("execute", "plan"):
        text = system_prompt("You are an agent.", role, Options(output=True), [])
        assert text.startswith("You are an agent.") and "short" in text.lower()
        assert "token" not in text.lower()


# --- in the agent ---------------------------------------------------------------- #
def _run(monkeypatch, *flags):
    """One executor turn after four long steps; returns the model and the new state."""
    from agent_nodes.execute_node import execute_node

    for flag in flags:
        monkeypatch.setenv(flag, "1")
    model = ScriptedChatModel(script=[AIMessage(content="done")])
    install(nosana=model, roles=NOSANA_ROLES, fallback=False)
    state = fresh_state(*_history(4))
    before = copy.deepcopy(state["messages"])
    result = execute_node(state)
    assert state["messages"] == before  # the saved state is never changed
    return model, result


def test_the_executor_sends_everything_by_default(monkeypatch):
    from agent_nodes.execute_node import execution_prompt

    model, _ = _run(monkeypatch)
    sent = model.calls[0]
    assert sent[0].content == execution_prompt[0].content
    assert sent[1:] == _history(4)
    assert model.tool_binds == [25]


def test_the_executor_trims_when_asked(monkeypatch):
    model, result = _run(monkeypatch, *FLAGS)
    sent = model.calls[0]
    assert isinstance(sent[0], SystemMessage) and "empty_trash, clear_tmp, remove_file\n" not in sent[0].content.split("## Available Tools")[1]
    assert 5 <= model.tool_binds[0] <= 8
    assert "ZK-42" not in sent[2 + 0].content + sent[3 - 0].content
    assert sent[-1].content == LONG
    assert result["messages"][-1].content == "done"


def test_the_planner_is_asked_for_a_short_plan(monkeypatch):
    from agent_nodes.plan_node import plan_node, planning_prompt

    monkeypatch.setenv("TRIM_OUTPUT", "1")
    model = ScriptedChatModel(script=[AIMessage(content="1. write_file")])
    install(nosana=model, roles=NOSANA_ROLES, fallback=False)
    plan_node(fresh_state(HumanMessage(content="build it")))
    text = model.calls[0][0].content
    assert text.startswith(planning_prompt[0].content) and len(text) > len(planning_prompt[0].content)


def test_a_tool_that_was_not_sent_still_runs():
    """The ToolNode keeps all 25 tools, whatever the model was shown."""
    from core.agent import _tool_node

    assert len(_tool_node.tools_by_name) == 25


def test_the_selector_does_not_reuse_another_tool_list():
    model = ScriptedChatModel()
    sel = install(nosana=model, roles=NOSANA_ROLES, fallback=False)
    tools = _all_tools()
    sel.chat("nosana", tools)
    sel.chat("nosana", tools[:5])
    sel.chat("nosana", tools[:5])
    assert model.tool_binds == [25, 5]
