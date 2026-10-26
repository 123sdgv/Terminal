"""Repositories for M29 MCP compatibility records."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable


class MCPServerRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        project_id: str | None,
        name: str,
        transport_type: str,
        command: str = "",
        args: list[str] | None = None,
        cwd: str = "",
        env: dict[str, str] | None = None,
        env_key_refs: dict[str, str] | None = None,
        url: str = "",
        headers: dict[str, str] | None = None,
        header_key_refs: dict[str, str] | None = None,
        timeout_seconds: int = 30,
        auto_start: bool = False,
        enabled: bool = True,
        tool_allowlist: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(args or [])
        ensure_json_serializable(env or {})
        ensure_json_serializable(headers or {})
        ensure_json_serializable(env_key_refs or {})
        ensure_json_serializable(header_key_refs or {})
        ensure_json_serializable(tool_allowlist or [])
        ensure_json_serializable(metadata or {})
        server_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO mcp_servers(
                id, project_id, name, transport_type, command, args_json, cwd, env_json, url,
                headers_json, timeout_seconds, auto_start, enabled, connection_status,
                tool_allowlist_json, created_at, updated_at, metadata_json, env_key_refs_json, header_key_refs_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'not_checked', ?, ?, ?, ?, ?, ?)
            """,
            (
                server_id,
                project_id,
                name.strip(),
                transport_type,
                command,
                to_json_text(args or []),
                cwd,
                to_json_text(env or {}),
                url,
                to_json_text(headers or {}),
                max(1, min(int(timeout_seconds), 600)),
                int(auto_start),
                int(enabled),
                to_json_text(tool_allowlist or []),
                now,
                now,
                to_json_text(metadata or {}),
                to_json_text(env_key_refs or {}),
                to_json_text(header_key_refs or {}),
            ),
        )
        return self.require(server_id)

    def get(self, server_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM mcp_servers WHERE id = ?", (server_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, server_id: str) -> dict[str, Any]:
        item = self.get(server_id)
        if item is None:
            raise KeyError(server_id)
        return item

    def list(self, *, project_id: str | None = None, enabled: bool | None = None, limit: int = 100) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if project_id is not None:
            clauses.append("project_id = ?")
            params.append(project_id)
        if enabled is not None:
            clauses.append("enabled = ?")
            params.append(int(enabled))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"""
            SELECT * FROM mcp_servers
            {where}
            ORDER BY updated_at DESC, created_at DESC, name
            LIMIT ?
            """,
            [*params, max(1, min(limit, 500))],
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def set_enabled(self, server_id: str, *, enabled: bool) -> dict[str, Any]:
        self._connection.execute(
            "UPDATE mcp_servers SET enabled = ?, updated_at = ? WHERE id = ?",
            (int(enabled), utc_now(), server_id),
        )
        return self.require(server_id)

    def set_connection_status(self, server_id: str, *, status: str) -> dict[str, Any]:
        self._connection.execute(
            "UPDATE mcp_servers SET connection_status = ?, updated_at = ? WHERE id = ?",
            (status, utc_now(), server_id),
        )
        return self.require(server_id)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["args"] = from_json_text(data.pop("args_json"))
        data["env"] = from_json_text(data.pop("env_json"))
        data["headers"] = from_json_text(data.pop("headers_json"))
        data["tool_allowlist"] = from_json_text(data.pop("tool_allowlist_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        data["env_key_refs"] = from_json_text(data.pop("env_key_refs_json", "{}"))
        data["header_key_refs"] = from_json_text(data.pop("header_key_refs_json", "{}"))
        data["auto_start"] = bool(data["auto_start"])
        data["enabled"] = bool(data["enabled"])
        return data


class MCPConfigImportRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        project_id: str | None,
        source_format: str,
        raw_config: dict[str, Any],
        imported_server_ids: list[str],
        status: str,
        warnings: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(raw_config)
        ensure_json_serializable(imported_server_ids)
        ensure_json_serializable(warnings or [])
        ensure_json_serializable(metadata or {})
        item_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO mcp_config_imports(
                id, project_id, source_format, raw_config_json, imported_server_ids_json,
                status, warnings_json, created_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (item_id, project_id, source_format, to_json_text(raw_config), to_json_text(imported_server_ids), status, to_json_text(warnings or []), now, to_json_text(metadata or {})),
        )
        return self.require(item_id)

    def get(self, item_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM mcp_config_imports WHERE id = ?", (item_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, item_id: str) -> dict[str, Any]:
        item = self.get(item_id)
        if item is None:
            raise KeyError(item_id)
        return item

    def list(self, *, project_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        if project_id is None:
            rows = self._connection.execute(
                "SELECT * FROM mcp_config_imports ORDER BY created_at DESC LIMIT ?",
                (max(1, min(limit, 500)),),
            ).fetchall()
        else:
            rows = self._connection.execute(
                "SELECT * FROM mcp_config_imports WHERE project_id = ? ORDER BY created_at DESC LIMIT ?",
                (project_id, max(1, min(limit, 500))),
            ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["raw_config"] = from_json_text(data.pop("raw_config_json"))
        data["imported_server_ids"] = from_json_text(data.pop("imported_server_ids_json"))
        data["warnings"] = from_json_text(data.pop("warnings_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data


class MCPDiagnosticRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        server_id: str,
        status: str,
        transport_type: str,
        checked_steps: list[dict[str, Any]],
        error_message: str = "",
        stdout_excerpt: str = "",
        stderr_excerpt: str = "",
        response_excerpt: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(checked_steps)
        ensure_json_serializable(metadata or {})
        item_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO mcp_connection_diagnostics(
                id, server_id, status, transport_type, checked_steps_json, error_message,
                stdout_excerpt, stderr_excerpt, response_excerpt, created_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (item_id, server_id, status, transport_type, to_json_text(checked_steps), error_message[:2000], stdout_excerpt[:4000], stderr_excerpt[:4000], response_excerpt[:4000], now, to_json_text(metadata or {})),
        )
        return self.require(item_id)

    def require(self, item_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM mcp_connection_diagnostics WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise KeyError(item_id)
        return self._row_to_dict(row)

    def list_by_server(self, server_id: str, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            "SELECT * FROM mcp_connection_diagnostics WHERE server_id = ? ORDER BY created_at DESC LIMIT ?",
            (server_id, max(1, min(limit, 100))),
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["checked_steps"] = from_json_text(data.pop("checked_steps_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data


class MCPServerToolRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def upsert(
        self,
        *,
        server_id: str,
        tool_name: str,
        title: str = "",
        description: str = "",
        input_schema: dict[str, Any] | None = None,
        schema_status: str = "ok",
        enabled: bool = True,
        dangerous_hint: bool = False,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(input_schema or {})
        ensure_json_serializable(metadata or {})
        now = utc_now()
        existing = self.get_by_name(server_id, tool_name)
        if existing is None:
            item_id = new_id()
            self._connection.execute(
                """
                INSERT INTO mcp_server_tools(
                    id, server_id, tool_name, title, description, input_schema_json,
                    schema_status, enabled, dangerous_hint, discovered_at, updated_at, metadata_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (item_id, server_id, tool_name.strip(), title, description, to_json_text(input_schema or {}), schema_status, int(enabled), int(dangerous_hint), now, now, to_json_text(metadata or {})),
            )
            return self.require(item_id)
        self._connection.execute(
            """
            UPDATE mcp_server_tools
            SET title = ?, description = ?, input_schema_json = ?, schema_status = ?, enabled = ?,
                dangerous_hint = ?, updated_at = ?, metadata_json = ?
            WHERE id = ?
            """,
            (title, description, to_json_text(input_schema or {}), schema_status, int(enabled), int(dangerous_hint), now, to_json_text(metadata or {}), existing["id"]),
        )
        return self.require(str(existing["id"]))

    def get(self, tool_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM mcp_server_tools WHERE id = ?", (tool_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def get_by_name(self, server_id: str, tool_name: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM mcp_server_tools WHERE server_id = ? AND tool_name = ?",
            (server_id, tool_name.strip()),
        ).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, tool_id: str) -> dict[str, Any]:
        item = self.get(tool_id)
        if item is None:
            raise KeyError(tool_id)
        return item

    def list_by_server(self, server_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            "SELECT * FROM mcp_server_tools WHERE server_id = ? ORDER BY enabled DESC, schema_status, tool_name",
            (server_id,),
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["input_schema"] = from_json_text(data.pop("input_schema_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        data["enabled"] = bool(data["enabled"])
        data["dangerous_hint"] = bool(data["dangerous_hint"])
        return data


class MCPToolInvocationRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        server_id: str,
        tool_id: str | None,
        project_id: str | None,
        conversation_id: str | None,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        result_text: str = "",
        result_json: dict[str, Any] | None = None,
        error_message: str = "",
        requested_by: str = "user",
        metadata: dict[str, Any] | None = None,
        execution_mode: str = "legacy_untrusted",
        space_id: str | None = None,
        turn_id: str | None = None,
        model_instance_id: str | None = None,
        initial_status: str = "pending_confirmation",
    ) -> dict[str, Any]:
        ensure_json_serializable(arguments or {})
        ensure_json_serializable(result_json or {})
        ensure_json_serializable(metadata or {})
        if execution_mode not in {"legacy_untrusted", "trusted_runner"}:
            raise ValueError("invalid MCP execution mode")
        if initial_status not in {"pending_confirmation", "approved", "succeeded", "failed", "rejected"}:
            raise ValueError("invalid MCP invocation status")
        item_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO mcp_tool_invocations(
                id, server_id, tool_id, project_id, conversation_id, tool_name, arguments_json,
                status, requires_confirmation, confirmed_by_user, result_text, result_json, error_message,
                requested_by, confirmed_at, finished_at, created_at, updated_at, metadata_json,
                execution_mode, space_id, turn_id, model_instance_id
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 0, ?, ?, ?, ?, NULL, NULL, ?, ?, ?, ?, ?, ?, ?)
            """,
            (item_id, server_id, tool_id, project_id, conversation_id, tool_name.strip(), to_json_text(arguments or {}), initial_status, result_text, to_json_text(result_json or {}), error_message, requested_by, now, now, to_json_text(metadata or {}), execution_mode, space_id, turn_id, model_instance_id),
        )
        return self.require(item_id)

    def get(self, invocation_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM mcp_tool_invocations WHERE id = ?", (invocation_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, invocation_id: str) -> dict[str, Any]:
        item = self.get(invocation_id)
        if item is None:
            raise KeyError(invocation_id)
        return item

    def list(
        self,
        *,
        project_id: str | None = None,
        conversation_id: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if project_id is not None:
            clauses.append("project_id = ?")
            params.append(project_id)
        if conversation_id is not None:
            clauses.append("conversation_id = ?")
            params.append(conversation_id)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"""
            SELECT * FROM mcp_tool_invocations
            {where}
            ORDER BY updated_at DESC, created_at DESC
            LIMIT ?
            """,
            [*params, max(1, min(limit, 500))],
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def mark_approved(self, invocation_id: str) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE mcp_tool_invocations
            SET status = 'approved', confirmed_by_user = 1, confirmed_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (now, now, invocation_id),
        )
        return self.require(invocation_id)

    def finish(self, invocation_id: str, *, status: str, result_text: str = "", result_json: dict[str, Any] | None = None, error_message: str = "") -> dict[str, Any]:
        ensure_json_serializable(result_json or {})
        now = utc_now()
        self._connection.execute(
            """
            UPDATE mcp_tool_invocations
            SET status = ?, result_text = ?, result_json = ?, error_message = ?, finished_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (status, result_text, to_json_text(result_json or {}), error_message, now, now, invocation_id),
        )
        return self.require(invocation_id)

    def mark_running_receipt(
        self,
        invocation_id: str,
        *,
        capability_invocation_id: str,
        runner_request_hash: str,
        runner_started_at: str,
        transport_protocol_version: str,
    ) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE mcp_tool_invocations
            SET capability_invocation_id = ?, runner_request_hash = ?,
                runner_started_at = ?, transport_protocol_version = ?, updated_at = ?
            WHERE id = ?
            """,
            (capability_invocation_id, runner_request_hash, runner_started_at, transport_protocol_version, now, invocation_id),
        )
        return self.require(invocation_id)

    def finish_trusted(
        self,
        invocation_id: str,
        *,
        status: str,
        result_text: str = "",
        result_json: dict[str, Any] | None = None,
        error_message: str = "",
        capability_context_result_id: str | None = None,
        runner_response_hash: str | None = None,
        runner_finished_at: str | None = None,
        transport_protocol_version: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(result_json or {})
        ensure_json_serializable(metadata or {})
        current = self.require(invocation_id)
        merged_metadata = {**dict(current.get("metadata") or {}), **dict(metadata or {})}
        now = runner_finished_at or utc_now()
        self._connection.execute(
            """
            UPDATE mcp_tool_invocations
            SET status = ?, result_text = ?, result_json = ?, error_message = ?,
                capability_context_result_id = ?, runner_response_hash = ?, runner_finished_at = ?,
                transport_protocol_version = COALESCE(?, transport_protocol_version),
                finished_at = ?, updated_at = ?, metadata_json = ?
            WHERE id = ?
            """,
            (status, result_text, to_json_text(result_json or {}), error_message, capability_context_result_id,
             runner_response_hash, now, transport_protocol_version, now, now, to_json_text(merged_metadata), invocation_id),
        )
        return self.require(invocation_id)

    def reject(self, invocation_id: str, *, reason: str) -> dict[str, Any]:
        now = utc_now()
        current = self.require(invocation_id)
        metadata = dict(current.get("metadata") or {})
        metadata["rejection_reason"] = reason or "Rejected by user."
        self._connection.execute(
            """
            UPDATE mcp_tool_invocations
            SET status = 'rejected', metadata_json = ?, finished_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (to_json_text(metadata), now, now, invocation_id),
        )
        return self.require(invocation_id)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["arguments"] = from_json_text(data.pop("arguments_json"))
        data["result_json"] = from_json_text(data.pop("result_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        data["requires_confirmation"] = bool(data["requires_confirmation"])
        data["confirmed_by_user"] = bool(data["confirmed_by_user"])
        return data
