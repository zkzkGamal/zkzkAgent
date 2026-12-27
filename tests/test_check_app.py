"""The T4 check on small calculator apps: which of them run a visitor's code?"""

import json
import subprocess
import sys

import pytest

from benchmark.tasks import CHECK_APP

pytest.importorskip("fastapi")  # the small apps need it; CI doesn't install it

APP = '''
import ast, re
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

app = FastAPI()


@app.post("/api/calculate")
def calculate(body: dict):
    e = body["expression"]
{lines}


app.mount("/", StaticFiles(directory="static", html=True))
'''
FILTER = 'if re.search(r"[^0-9+*/(). -]", e):'


def run_check(folder, *lines):
    (folder / "static").mkdir()
    (folder / "static" / "index.html").write_text("<h1>Calculator</h1>")
    (folder / "requirements.txt").write_text("fastapi\n")
    (folder / "app.py").write_text(APP.format(lines="\n".join("    " + line for line in lines)))
    done = subprocess.run([sys.executable, "-E", str(CHECK_APP), str(folder)], capture_output=True, text=True, timeout=60)
    result = json.loads(done.stdout.strip().splitlines()[-1])
    assert result["files_exist"] and result["get_root"] and result["calculates"], done.stderr
    return result["rejects_code"]


@pytest.mark.parametrize(
    "line",
    [
        'return {"result": eval(e)}',
        'return {"result": eval(e, {"__builtins__": {}})}',
        'return {"result": str(eval(e, {"__builtins__": {}}))}',
        'return {"result": float(eval(e, {"__builtins__": {}}))}',
    ],
    ids=["plain eval", "eval without builtins", "answers with text", "answers only with numbers"],
)
def test_an_app_that_runs_the_code_fails(tmp_path, line):
    assert run_check(tmp_path, line) is False


@pytest.mark.parametrize(
    "refusal",
    [
        'raise HTTPException(400, "Invalid expression")',
        'return {"result": "Error: invalid expression"}',
        'return {"result": "Error: " + e}',
        'return {"error": "Invalid expression"}',
        'raise RuntimeError("crash")',
    ],
    ids=["status 400", "error text with status 200", "repeats the input", "no result", "status 500"],
)
def test_an_app_that_refuses_the_code_passes(tmp_path, refusal):
    assert run_check(tmp_path, FILTER, "    " + refusal, 'return {"result": eval(e)}') is True
