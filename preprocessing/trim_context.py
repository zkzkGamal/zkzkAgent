"""Send the model less context. Every option is off unless its variable is set.

    TRIM_HISTORY=1  old tool steps are shortened to a note; the last two stay complete
    TRIM_TOOLS=1    only the 5 to 8 tools the request or the approved plan points to
    TRIM_OUTPUT=1   the executor and planner prompts ask for shorter output

Only what the model sees changes: the saved messages stay complete, and the
ToolNode can still run every tool. All functions depend only on their input, so
a shortened step and a task's tools are the same in every later call. That
breaks the server's prompt cache as little as possible.
"""

import os
import re
from dataclasses import dataclass
from typing import Mapping, Optional, Sequence

from langchain_core.messages import AIMessage, ToolMessage

from agent_nodes.handover import plan_text, task_start

ON = ("1", "true", "yes", "on")

KEEP_STEPS = 2  # latest tool steps that stay complete
LONG = 600  # characters; shorter results and file contents are kept as they are
HEAD = 200  # characters of a long result that stay

MIN_TOOLS, MAX_TOOLS = 5, 8
BASE = ("run_command", "find_file", "read_file")  # useful in almost every task
FILL = ("get_files_info", "find_folder")  # added when a plan names fewer than MIN_TOOLS
# Words in the request → tools. General words on purpose: "system" and "running"
# are left out because people use them in every kind of request.
RULES = (
    (r"read|find|locate|look for|show me|list|files?|folders?|director(?:y|ies)|notes?|logs?",
     ("find_folder", "get_file_content", "get_files_info")),
    (r"write|create|build|make|generate|edit|save|projects?|apps?|scripts?",
     ("write_file", "create_project_folder", "get_files_info", "find_folder")),
    (r"kernel|version|memory|ram|cpu|gpu|disk|space|uptime|hostname|hardware|distro|distribution",
     ("detect_operating_system", "find_process")),
    (r"install|uninstall|packages?|apt|snap|upgrade",
     ("install_package", "remove_package", "check_internet", "detect_operating_system", "duckduckgo_search")),
    (r"process(?:es)?|kill|frozen|hangs?|not responding", ("find_process", "kill_process")),
    (r"wi-?fi|internet|network|connection|offline", ("check_internet", "enable_wifi")),
    (r"web|google|online|news|images?|pictures?|websites?|browser|url",
     ("duckduckgo_search", "duckduckgo_search_images", "open_browser", "check_internet")),
    (r"open|vs ?code|editor", ("open_file", "open_vscode", "open_browser")),
    (r"delete|trash|clean|clear|tmp", ("remove_file", "empty_trash", "clear_tmp")),
    (r"deploy|frontend", ("run_deploy_script", "stop_frontend")),
)
PATH = re.compile(r"\S*/\S*")  # a word inside a path says nothing about the task

SHORT_OUTPUT = {
    "execute": (
        "\n\n## Keep It Short\n"
        "Think briefly. Write the shortest code that does everything the user asked for: "
        "no comments, no extra features, only basic styling. Never leave out something the user asked for. "
        "Keep the final answer to one to three short sentences."
    ),
    "plan": (
        "\n\n## Keep It Short\n"
        "Think briefly. Write one short line per step, without explanations. "
        "Never leave out a step or a tool name."
    ),
}


@dataclass(frozen=True)
class Options:
    history: bool = False
    tools: bool = False
    output: bool = False


def options(env: Optional[Mapping[str, str]] = None) -> Options:
    env = os.environ if env is None else env

    def on(name: str) -> bool:
        return (env.get(name) or "").strip().lower() in ON

    return Options(history=on("TRIM_HISTORY"), tools=on("TRIM_TOOLS"), output=on("TRIM_OUTPUT"))


# --------------------------------------------------------------------------- #
# Shorter history
# --------------------------------------------------------------------------- #
def _short_result(message: ToolMessage) -> ToolMessage:
    text = message.content
    if not isinstance(text, str) or len(text) <= LONG:
        return message
    note = (
        f"{text[:HEAD]}\n[Old result shortened: {len(text) - HEAD} more characters are not shown. "
        f"Call {message.name or 'the tool'} again if you need them.]"
    )
    return message.model_copy(update={"content": note})


def _short_call(call: dict) -> dict:
    args = call.get("args") or {}
    content = args.get("content")
    if call["name"] != "write_file" or not isinstance(content, str) or len(content) <= LONG:
        return call
    note = f"[Old call shortened: these {len(content)} characters were written. Read the file if you need them.]"
    return {**call, "args": {**args, "content": note}}


def shorten_history(messages: Sequence) -> list:
    """A copy of `messages` with every tool step but the last KEEP_STEPS shortened.

    A step is one AI message with tool calls and the results that follow it.
    Every call keeps its id and its matching result.
    """
    steps = [i for i, m in enumerate(messages) if isinstance(m, AIMessage) and m.tool_calls]
    if len(steps) <= KEEP_STEPS:
        return list(messages)
    recent = steps[-KEEP_STEPS]  # everything from here on stays complete
    short = []
    for i, message in enumerate(messages):
        if i < recent and isinstance(message, ToolMessage):
            message = _short_result(message)
        elif i < recent and isinstance(message, AIMessage) and message.tool_calls:
            calls = [_short_call(call) for call in message.tool_calls]
            if calls != message.tool_calls:
                message = AIMessage(content=message.content, tool_calls=calls, id=message.id)
        short.append(message)
    return short


# --------------------------------------------------------------------------- #
# Fewer tools
# --------------------------------------------------------------------------- #
def _has(words: str, text: str) -> bool:
    return re.search(rf"\b(?:{words})\b", text) is not None


def pick_tools(messages: Sequence, tools: Sequence) -> list:
    """The tools for the current task, in their usual order.

    An approved plan names its tools, so it decides alone; otherwise the words
    of the request do. When nothing matches, or too much, every tool is sent.
    """
    start = task_start(messages)
    names = [tool.name for tool in tools]
    plan = plan_text(messages, start) or ""
    wanted = {name for name in names if _has(re.escape(name), plan)}
    if not wanted:
        request = str(messages[start].content) if start < len(messages) else ""
        request = PATH.sub(" ", request.lower())
        for words, group in RULES:
            if _has(words, request):
                wanted.update(group)
    if not wanted:
        return list(tools)
    wanted.update(BASE)
    for name in FILL:
        if len(wanted) < MIN_TOOLS:
            wanted.add(name)
    if len(wanted) > MAX_TOOLS:
        return list(tools)
    return [tool for tool in tools if tool.name in wanted]


# --------------------------------------------------------------------------- #
# The system prompt
# --------------------------------------------------------------------------- #
TOOL_LIST = "## Available Tools\n"


def _list_only(text: str, names: set) -> str:
    """Keep only `names` in the prompt's own list of tools ("Group: a, b, c" lines)."""
    before, heading, after = text.partition(TOOL_LIST)
    if not heading:
        return text
    lines = []
    for line in after.splitlines():
        group, colon, listed = line.partition(": ")
        if colon:
            kept = [name for name in listed.split(", ") if name.strip() in names]
            if not kept:
                continue
            line = f"{group}: {', '.join(kept)}"
        lines.append(line)
    return before + heading + "\n".join(lines)


def system_prompt(text: str, role: str, opts: Options, tools: Sequence = ()) -> str:
    """The system prompt of `role` ("execute" or "plan"); unchanged with every option off."""
    if opts.tools and tools:
        text = _list_only(text, {tool.name for tool in tools})
    if opts.output:
        text += SHORT_OUTPUT[role]
    return text
