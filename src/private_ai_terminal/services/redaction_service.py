"""M07 structured redaction helpers for audit snapshots."""

from __future__ import annotations

import re
from typing import Any

SECRET_KEYS = {
    "api_key",
    "api_key_ref",
    "authorization",
    "bearer",
    "secret",
    "secret_value",
    "storage_ref",
    "token",
}
SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9._-]{8,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{8,}", re.IGNORECASE),
    re.compile(r"local_file:v1:[A-Za-z0-9._-]+"),
]


class RedactionService:
    """Applies full, redacted, and index-only audit privacy levels."""

    def redact_snapshot(self, value: dict[str, Any] | None, *, privacy_level: str) -> dict[str, Any]:
        source = value or {}
        if privacy_level == "full_snapshot":
            return self._redact(source)
        if privacy_level == "index_only":
            return {"index_only": True, "keys": sorted(source.keys())}
        return self._redact(source)

    def _redact(self, value: Any) -> Any:
        if isinstance(value, dict):
            result: dict[str, Any] = {}
            for key, nested in value.items():
                if self._is_secret_key(str(key)):
                    result[str(key)] = "[redacted]"
                else:
                    result[str(key)] = self._redact(nested)
            return result
        if isinstance(value, list):
            return [self._redact(item) for item in value]
        if isinstance(value, str):
            sanitized = value
            for pattern in SECRET_PATTERNS:
                sanitized = pattern.sub("[redacted]", sanitized)
            return sanitized
        return value

    def _is_secret_key(self, key: str) -> bool:
        lowered = key.lower()
        return lowered in SECRET_KEYS or lowered.endswith("_secret") or lowered.endswith("_token")
