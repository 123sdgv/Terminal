"""Formal SQLite schema migration runner."""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Sequence
from pathlib import Path

from private_ai_terminal.db.connection import close_quietly, connect_sqlite, immediate_transaction
from private_ai_terminal.db.errors import MigrationError
from private_ai_terminal.db.migrations import REGISTERED_MIGRATIONS
from private_ai_terminal.db.common import utc_now
from private_ai_terminal.db.migration_types import Migration


def execute_sql_script(connection: sqlite3.Connection, script: str) -> None:
    statements = [statement.strip() for statement in script.split(";") if statement.strip()]
    for statement in statements:
        connection.execute(statement)


SCHEMA_MIGRATIONS_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    checksum TEXT NOT NULL,
    applied_at TEXT NOT NULL,
    execution_ms INTEGER NOT NULL CHECK (execution_ms >= 0),
    success INTEGER NOT NULL DEFAULT 1 CHECK (success IN (0, 1))
);
"""


class MigrationRunner:
    """Applies ordered migrations with per-migration atomic transactions."""

    def __init__(self, database_path: Path, migrations: Sequence[Migration] | None = None) -> None:
        self._database_path = database_path
        self._migrations = list(migrations or REGISTERED_MIGRATIONS)
        self._known_versions = {migration.version: migration for migration in self._migrations}

    @property
    def latest_version(self) -> str | None:
        if not self._migrations:
            return None
        return self._migrations[-1].version

    def connect(self) -> sqlite3.Connection:
        return connect_sqlite(self._database_path)

    def ensure_metadata_table(self, connection: sqlite3.Connection) -> None:
        connection.executescript(SCHEMA_MIGRATIONS_SQL)

    def applied_versions(self) -> list[str]:
        connection = self.connect()
        try:
            self.ensure_metadata_table(connection)
            rows = connection.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()
            return [str(row["version"]) for row in rows]
        finally:
            close_quietly(connection)

    def status(self) -> dict[str, str | int | bool | None]:
        exists = self._database_path.exists()
        applied = self.applied_versions() if exists else []
        latest = self.latest_version
        current = applied[-1] if applied else None
        return {
            "database_exists": exists,
            "current_version": current,
            "latest_version": latest,
            "applied_count": len(applied),
            "is_latest": bool(latest and current == latest),
        }

    def upgrade(self) -> list[str]:
        connection = self.connect()
        applied_now: list[str] = []
        try:
            self.ensure_metadata_table(connection)
            applied = set(self.applied_versions_from_connection(connection))
            unknown = sorted(applied - set(self._known_versions))
            if unknown:
                raise MigrationError(f"Database contains unknown migration version: {unknown[0]}")
            for migration in self._migrations:
                if migration.version in applied:
                    self.verify_checksum(connection, migration)
                    continue
                self.apply_one(connection, migration)
                applied_now.append(migration.version)
            return applied_now
        finally:
            close_quietly(connection)

    def applied_versions_from_connection(self, connection: sqlite3.Connection) -> list[str]:
        rows = connection.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()
        return [str(row["version"]) for row in rows]

    def verify_checksum(self, connection: sqlite3.Connection, migration: Migration) -> None:
        row = connection.execute(
            "SELECT checksum FROM schema_migrations WHERE version = ?",
            (migration.version,),
        ).fetchone()
        if row and row["checksum"] != migration.checksum:
            raise MigrationError(f"Migration checksum mismatch: {migration.version}")

    def apply_one(self, connection: sqlite3.Connection, migration: Migration) -> None:
        started = time.perf_counter()
        try:
            with immediate_transaction(connection):
                execute_sql_script(connection, migration.upgrade_sql)
                execution_ms = int((time.perf_counter() - started) * 1000)
                connection.execute(
                    """
                    INSERT INTO schema_migrations(version, name, checksum, applied_at, execution_ms, success)
                    VALUES (?, ?, ?, ?, ?, 1)
                    """,
                    (migration.version, migration.name, migration.checksum, utc_now(), execution_ms),
                )
        except sqlite3.Error as exc:
            raise MigrationError(f"Migration failed and was rolled back: {migration.version}") from exc

    def downgrade_latest_for_restore_drill(self) -> str | None:
        """Downgrade only the latest reversible migration; intended for isolated restore drills."""

        connection = self.connect()
        try:
            self.ensure_metadata_table(connection)
            applied = self.applied_versions_from_connection(connection)
            if not applied:
                return None
            version = applied[-1]
            migration = self._known_versions.get(version)
            if migration is None or migration.downgrade_sql is None:
                raise MigrationError(f"Migration is not reversible: {version}")
            with immediate_transaction(connection):
                execute_sql_script(connection, migration.downgrade_sql)
                connection.execute("DELETE FROM schema_migrations WHERE version = ?", (version,))
            return version
        finally:
            close_quietly(connection)
