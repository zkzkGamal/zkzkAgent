"""REPLY_SCHEMA: the JSON schema llama-server enforces, in step with the parser (Phase 1 design §7)."""

import dataclasses
import json

import pytest

from linux_ai.domain.reply import (
    CAUSE_MAX,
    CMD_MAX,
    COLLECTORS,
    LIST_MAX,
    QUESTION_MAX,
    STEP_TYPES,
    SUMMARY_MAX,
    WHY_MAX,
    Step,
)
from linux_ai.domain.reply_schema import REPLY_SCHEMA

# The keywords llama.cpp's JSON-schema converter supports (plan: Global Constraints).
SUPPORTED = {
    "oneOf", "type", "properties", "required", "additionalProperties", "const",
    "enum", "items", "minItems", "maxItems", "minLength", "maxLength",
}
TEXT_LIMITS = {"why": WHY_MAX, "cmd": CMD_MAX, "question": QUESTION_MAX, "summary": SUMMARY_MAX}
ITEM_LIMITS = {"causes": CAUSE_MAX, "cmds": CMD_MAX}


def schema_of(step):
    """The object schema for one step: the schemas are in Step order."""
    return REPLY_SCHEMA["oneOf"][list(Step).index(step)]


def keywords(node):
    """Every keyword in a schema. Property names under "properties" are not keywords."""
    if isinstance(node, list):
        for item in node:
            yield from keywords(item)
    elif isinstance(node, dict):
        for key, value in node.items():
            yield key
            for child in value.values() if key == "properties" else [value]:
                yield from keywords(child)


@pytest.mark.parametrize("step", list(Step))
def test_schema_fields_match_the_dataclasses(step):
    schema = schema_of(step)
    names = [field.name for field in dataclasses.fields(STEP_TYPES[step])]
    assert schema["required"] == ["step", *names]
    assert list(schema["properties"]) == schema["required"]
    assert schema["properties"]["step"] == {"const": step.value}


def test_schema_uses_only_supported_keywords():
    assert set(keywords(REPLY_SCHEMA)) - SUPPORTED == set()


def test_schema_limits_match_the_parser():
    for schema in REPLY_SCHEMA["oneOf"]:
        for name, prop in schema["properties"].items():
            if name in TEXT_LIMITS:
                assert prop["maxLength"] == TEXT_LIMITS[name], name
            if name in ITEM_LIMITS:
                assert prop["items"]["maxLength"] == ITEM_LIMITS[name], name
            if name in ITEM_LIMITS or name == "collectors":
                assert prop["maxItems"] == LIST_MAX, name


def test_schema_collectors_match():
    assert schema_of(Step.OBSERVE)["properties"]["collectors"]["items"]["enum"] == list(COLLECTORS)


def test_schema_is_plain_json():
    assert json.loads(json.dumps(REPLY_SCHEMA)) == REPLY_SCHEMA
