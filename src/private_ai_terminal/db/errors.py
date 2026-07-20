"""Database-specific errors with safe public messages."""

from __future__ import annotations

from private_ai_terminal.domain.errors import AppError


class DatabaseError(AppError):
    """Base class for persistence errors."""


class DatabaseBusyError(DatabaseError):
    """Raised when a write transaction cannot acquire the SQLite writer lock."""

    def __init__(self) -> None:
        super().__init__(
            code="PTA-DB-0001",
            public_message="Database is busy. Please retry the operation.",
            status_code=409,
        )


class MigrationError(DatabaseError):
    """Raised when schema migration cannot complete safely."""

    def __init__(self, message: str) -> None:
        super().__init__(
            code="PTA-DB-0002",
            public_message=message,
            status_code=500,
        )
