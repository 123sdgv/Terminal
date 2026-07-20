"""Repository helper functions shared by persistence adapters."""

from __future__ import annotations

import json
from typing import Any


def infer_json_type(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    return "object"


def ensure_json_serializable(value: Any) -> None:
    json.dumps(value, ensure_ascii=False)
