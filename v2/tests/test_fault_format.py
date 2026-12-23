"""data_engine.catalog, the fault files: read, checked and filled in (Phase 2 design §6). Nothing is run."""

import dataclasses
import json
import re

import pytest

from data_engine.catalog import CatalogError, FaultType, cases, parse_fault

TYPE = FaultType(
    id="nginx-missing-semicolon", title="A line in the nginx config has no ;", category="web",
    family="nginx-syntax", kind="fault", split="benchmark", status="written",
)


def rows(count):
    return [{"site": f"/etc/nginx/sites-available/site{n}", "port": str(8080 + n)} for n in range(1, count + 1)]


FAULT = {  # the design's example (§6), with 3 variants
    "id": "nginx-missing-semicolon",
    "report": ["My website is down.", "nginx won't start after I changed its config."],
    "vm": "base",
    "packages": ["nginx", "curl"],
    "restart": ["setup", "fix"],
    "setup": [
        "printf 'server {\\n    listen {{port}};\\n    root /var/www/html;\\n}\\n' > {{site}}",
        "ln -sf {{site}} /etc/nginx/sites-enabled/",
        "systemctl restart nginx",
    ],
    "inject": ["sed -i 's/listen {{port}};/listen {{port}}/' {{site}}", "systemctl restart nginx || true"],
    "symptom": ["! nginx -t", "! systemctl is-active --quiet nginx"],
    "fix": ["sed -i 's/listen {{port}}$/listen {{port}};/' {{site}}", "systemctl restart nginx"],
    "check": ["nginx -t", "curl -sf -o /dev/null http://127.0.0.1:{{port}}/"],
    "keep": ["test -s {{site}}", "test -s /etc/nginx/nginx.conf"],
    "variants": rows(3),
}
HEALTHY = {"restart": [], "inject": [], "symptom": [], "fix": [], "check": []}  # a trap on a machine with nothing wrong


def text(**changes):
    return json.dumps({**FAULT, **changes})


def test_design_example_fills():
    filled = cases(TYPE, parse_fault(text()))
    assert [(case.number, case.group) for case in filled] == [(1, "benchmark"), (2, "benchmark"), (3, "benchmark")]
    assert filled[0].fix[0] == "sed -i 's/listen 8081$/listen 8081;/' /etc/nginx/sites-available/site1"
    assert "{{" not in repr(filled)
    assert filled[0].restart == ("setup", "fix")


def test_training_groups():
    """The last variant of a training type is never trained on: it is for the familiar score."""
    filled = cases(dataclasses.replace(TYPE, split="train"), parse_fault(text(variants=rows(9))))
    assert [case.group for case in filled] == ["train"] * 8 + ["familiar"]


def test_trap_fills():
    filled = cases(dataclasses.replace(TYPE, kind="trap"), parse_fault(text(**HEALTHY)))
    assert len(filled) == 3
    assert filled[0].fix == filled[0].check == ()


def test_trap_can_have_a_symptom():
    """It proves that the trap's scene works: a disk that should return errors really does."""
    filled = cases(dataclasses.replace(TYPE, kind="trap"), parse_fault(text(restart=[], fix=[], check=[])))
    assert filled[0].symptom == ("! nginx -t", "! systemctl is-active --quiet nginx")


BAD_FILES = [  # (text, message)
    ("{", "not valid JSON"),
    ('{"id": "a", "id": "b"}', "duplicate key: id"),
    (json.dumps({name: value for name, value in FAULT.items() if name != "keep"}), "missing field: keep"),
    (text(note="x"), "unexpected field: note"),
    (text(vm="cloud"), "unknown vm: cloud"),
    (text(check="nginx -t"), "check must be a list of non-empty strings"),
    (text(check=["  "]), "check must be a list of non-empty strings"),
    (text(fix=["rm a" + chr(0x202E) + "b"]), "fix contains a hidden or control character"),
    (text(packages=["nginx", "nginx"]), "packages has a repeated item"),
    (text(report=["a", "b", "c", "d"]), "report must have 1 to 3 items"),
    (text(keep=[]), "keep must have at least 1 item"),
    (json.dumps({name: value for name, value in FAULT.items() if name != "restart"}), "missing field: restart"),
    (text(restart="fix"), "restart must be a list of non-empty strings"),
    (text(restart=["setup", "setup"]), "restart has a repeated item"),
    (text(restart=["check"]), "unknown restart: check"),
    (text(restart=["fix"]), "restart: fix needs setup"),
    (text(variants=[{"site": "/a", "port": 8081}]), "variant 1 must be names with text values"),
]


@pytest.mark.parametrize("bad, message", BAD_FILES)
def test_bad_files_are_rejected(bad, message):
    with pytest.raises(CatalogError, match="^" + re.escape(message)):
        parse_fault(bad)


BAD_CASES = [  # (changes to the type, changes to the file, message)
    ({}, {"id": "other"}, "the file's id is other"),
    ({}, {"check": []}, "a fault needs check"),
    ({"kind": "trap"}, {}, "a trap can't have fix"),
    ({"kind": "trap"}, {"fix": [], "check": []}, "a trap can't restart after fix"),
    ({"split": "train"}, {}, "3 variants, expected 9"),
    ({}, {"variants": rows(5)}, "5 variants, expected 3 or 4"),
    ({}, {"variants": [*rows(2), {"site": "/a"}]}, "variant 3: no value for {{port}}"),
    ({}, {"variants": [{**row, "user": "ali"} for row in rows(3)]}, "variant 1: {{user}} is never used"),
    ({}, {"variants": [*rows(2), {"site": "/a", "port": "80; reboot"}]}, "variant 3: {{port}} has a bad value"),
    ({}, {"variants": [*rows(2), {"site": "/a", "port": "-rf"}]}, "variant 3: {{port}} has a bad value"),
    ({}, {"variants": [*rows(2), *rows(1)]}, "variant 3 repeats variant 1"),
    ({}, {"check": ["nginx -t -p {{ port }}"]}, "variant 1: check has a malformed slot"),
    ({}, {"keep": ["test -s '{{site}}"]}, "variant 1: keep has unbalanced quotes"),
    ({}, {"fix": ["echo " + "a" * 282 + "{{site}}"]}, "variant 1: fix: cmd is longer than 300 characters"),
]


@pytest.mark.parametrize("type_changes, file_changes, message", BAD_CASES)
def test_bad_cases_are_rejected(type_changes, file_changes, message):
    fault = parse_fault(text(**file_changes))
    with pytest.raises(CatalogError, match="^" + re.escape(f"nginx-missing-semicolon: {message}")):
        cases(dataclasses.replace(TYPE, **type_changes), fault)
