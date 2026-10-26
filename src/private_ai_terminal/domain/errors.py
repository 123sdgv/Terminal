"""Application error objects used by API and service layers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class AppError(Exception):
    """Safe application error with a stable public code."""

    code: str
    public_message: str
    status_code: int = 400
    details: dict[str, Any] | None = field(default=None)
    recovery: dict[str, Any] | None = field(default=None)

    def __str__(self) -> str:
        return f"{self.code}: {self.public_message}"
