"""A new user downloads one local model. It has to be the one the agent asks Ollama for."""

import pathlib
import re

from models.LLM import DEFAULT_LOCAL_MODEL

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _find(pattern, name):
    return re.findall(pattern, (ROOT / name).read_text(encoding="utf-8"), re.MULTILINE)


def test_the_default_is_the_small_model_we_benchmarked():
    assert DEFAULT_LOCAL_MODEL == "qwen3.5:2b-q4_K_M"


def test_the_example_settings_use_the_default_model():
    assert _find(r'^OLLAMA_MODEL="(.*)"', ".env.example") == [DEFAULT_LOCAL_MODEL]


def test_the_install_script_downloads_the_default_model():
    assert _find(r"^ollama pull (\S+)", "install.sh") == [DEFAULT_LOCAL_MODEL]


def test_the_readme_downloads_the_default_model():
    pulls = _find(r"^\s*ollama pull (\S+)", "readme.md")
    assert pulls and set(pulls) == {DEFAULT_LOCAL_MODEL}


def test_the_readme_names_the_default_model():
    assert _find(r"\(default `([^`]+)`\)", "readme.md") == [DEFAULT_LOCAL_MODEL]
