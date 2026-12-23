"""parse_reply: the shape layer. One strict JSON reply per turn (Phase 1 design §7, §10)."""

import re

import pytest

from linux_ai.domain.reply import (
    Ask,
    Done,
    Fix,
    Hypothesize,
    Observe,
    Probe,
    ReplyError,
    Rollback,
    Verify,
    parse_reply,
)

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
    # From the final review: every bad reply is a ReplyError, and every hidden character in CLAUDE.md §10 is caught.
    ('{"step":"done","fixed":' + "1" * 5000 + ',"summary":"s"}', "not valid JSON"),  # json.loads: a plain ValueError
    ("[" * 100_000, "not valid JSON"),  # json.loads: a RecursionError
    ('{"step":"rollback","why":"x\\u2065y"}', "why contains a hidden or control character"),
    ('{"step":"rollback","why":"x\\udb40\\udc02y"}', "why contains a hidden or control character"),  # U+E0002
]

# The three examples in the design (§7), verbatim.
DESIGN_EXAMPLES = """
{"step": "probe", "why": "nginx is in the failed units; its own config test names the broken line.", "cmds": ["systemctl status nginx --no-pager", "nginx -t"]}
{"step": "fix", "why": "Line 12 of /etc/nginx/sites-enabled/app is missing a ';', so nginx refuses to start.", "cmd": "sed -i '12s/$/;/' /etc/nginx/sites-enabled/app"}
{"step": "done", "fixed": true, "summary": "nginx was down because line 12 of its site config lacked a ';'. I added it, nginx -t passed, and the service is running again. To check yourself next time: run `nginx -t` after editing nginx configs."}
""".strip().splitlines()


@pytest.mark.parametrize("text, decision", VALID)
def test_valid_replies_parse(text, decision):
    assert parse_reply(text) == decision


@pytest.mark.parametrize("text, fragment", INVALID)
def test_bad_replies_are_rejected(text, fragment):
    with pytest.raises(ReplyError, match=re.escape(fragment)):
        parse_reply(text)


def test_design_examples_parse():
    for text in DESIGN_EXAMPLES:
        parse_reply(text)


def test_system_is_a_collector():
    # Phase 3 design O4: the Linux version, the clock and broken packages
    text = '{"step":"observe","why":"Check the clock.","collectors":["system"]}'
    assert parse_reply(text) == Observe("Check the clock.", ("system",))
