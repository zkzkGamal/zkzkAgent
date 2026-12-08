"""REPLY_SCHEMA: the JSON schema llama-server enforces on every reply.

Phase 1 design §7. Sent on /v1/chat/completions as
response_format: {"type": "json_schema", "json_schema": {"schema": REPLY_SCHEMA}}.
It uses only keywords llama.cpp supports, because llama.cpp skips an
unsupported keyword silently. parse_reply checks the same rules again,
plus what a schema can't say (design §10).

Written out literally: one object per step, in Step order. The limits come
from reply.py, never repeated as numbers.
"""

from linux_ai.domain.reply import (
    CAUSE_MAX,
    CMD_MAX,
    COLLECTORS,
    LIST_MAX,
    QUESTION_MAX,
    SUMMARY_MAX,
    WHY_MAX,
)

REPLY_SCHEMA: dict = {
    "oneOf": [
        {
            "type": "object",
            "properties": {
                "step": {"const": "observe"},
                "why": {"type": "string", "minLength": 1, "maxLength": WHY_MAX},
                "collectors": {
                    "type": "array",
                    "items": {"enum": list(COLLECTORS)},
                    "minItems": 1,
                    "maxItems": LIST_MAX,
                },
            },
            "required": ["step", "why", "collectors"],
            "additionalProperties": False,
        },
        {
            "type": "object",
            "properties": {
                "step": {"const": "hypothesize"},
                "why": {"type": "string", "minLength": 1, "maxLength": WHY_MAX},
                "causes": {
                    "type": "array",
                    "items": {"type": "string", "minLength": 1, "maxLength": CAUSE_MAX},
                    "minItems": 1,
                    "maxItems": LIST_MAX,
                },
            },
            "required": ["step", "why", "causes"],
            "additionalProperties": False,
        },
        {
            "type": "object",
            "properties": {
                "step": {"const": "probe"},
                "why": {"type": "string", "minLength": 1, "maxLength": WHY_MAX},
                "cmds": {
                    "type": "array",
                    "items": {"type": "string", "minLength": 1, "maxLength": CMD_MAX},
                    "minItems": 1,
                    "maxItems": LIST_MAX,
                },
            },
            "required": ["step", "why", "cmds"],
            "additionalProperties": False,
        },
        {
            "type": "object",
            "properties": {
                "step": {"const": "fix"},
                "why": {"type": "string", "minLength": 1, "maxLength": WHY_MAX},
                "cmd": {"type": "string", "minLength": 1, "maxLength": CMD_MAX},
            },
            "required": ["step", "why", "cmd"],
            "additionalProperties": False,
        },
        {
            "type": "object",
            "properties": {
                "step": {"const": "verify"},
                "why": {"type": "string", "minLength": 1, "maxLength": WHY_MAX},
                "cmds": {
                    "type": "array",
                    "items": {"type": "string", "minLength": 1, "maxLength": CMD_MAX},
                    "minItems": 1,
                    "maxItems": LIST_MAX,
                },
            },
            "required": ["step", "why", "cmds"],
            "additionalProperties": False,
        },
        {
            "type": "object",
            "properties": {
                "step": {"const": "rollback"},
                "why": {"type": "string", "minLength": 1, "maxLength": WHY_MAX},
            },
            "required": ["step", "why"],
            "additionalProperties": False,
        },
        {
            "type": "object",
            "properties": {
                "step": {"const": "ask"},
                "why": {"type": "string", "minLength": 1, "maxLength": WHY_MAX},
                "question": {"type": "string", "minLength": 1, "maxLength": QUESTION_MAX},
            },
            "required": ["step", "why", "question"],
            "additionalProperties": False,
        },
        {
            "type": "object",
            "properties": {
                "step": {"const": "done"},
                "fixed": {"type": "boolean"},
                "summary": {"type": "string", "minLength": 1, "maxLength": SUMMARY_MAX},
            },
            "required": ["step", "fixed", "summary"],
            "additionalProperties": False,
        },
    ]
}
