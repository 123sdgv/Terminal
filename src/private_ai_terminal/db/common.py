"""Shared database value helpers for persistence boundaries."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4


def new_id() -> str:
    """Return a stable text ID suitable for SQLite primary keys."""

    return uuid4().hex


def utc_now() -> str:
    """Return an ISO-8601 UTC timestamp with a trailing Z."""

    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def to_json_text(value: Any) -> str:
    """Serialize JSON fields consistently before writing them to SQLite."""

    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def from_json_text(value: str | None) -> Any:
    """Deserialize SQLite JSON text using empty object as the safe fallback for nulls."""

    if value is None:
        return {}
    return json.loads(value)
