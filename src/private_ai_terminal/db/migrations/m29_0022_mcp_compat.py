"""M29 MCP compatibility registry and invocation records."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
CREATE TABLE mcp_servers (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    transport_type TEXT NOT NULL CHECK (transport_type IN ('stdio', 'streamable_http', 'sse')),
    command TEXT NOT NULL DEFAULT '',
    args_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(args_json)),
    cwd TEXT NOT NULL DEFAULT '',
    env_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(env_json)),
    url TEXT NOT NULL DEFAULT '',
    headers_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(headers_json)),
    timeout_seconds INTEGER NOT NULL DEFAULT 30 CHECK (timeout_seconds >= 1 AND timeout_seconds <= 600),
    auto_start INTEGER NOT NULL DEFAULT 0 CHECK (auto_start IN (0, 1)),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    connection_status TEXT NOT NULL DEFAULT 'not_checked' CHECK (connection_status IN ('not_checked', 'ok', 'failed', 'degraded')),
    tool_allowlist_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(tool_allowlist_json)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE INDEX mcp_servers_scope_idx
ON mcp_servers(project_id, enabled, transport_type, updated_at DESC);

CREATE TABLE mcp_config_imports (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    source_format TEXT NOT NULL DEFAULT 'mcpServers_json',
    raw_config_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(raw_config_json)),
    imported_server_ids_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(imported_server_ids_json)),
    status TEXT NOT NULL DEFAULT 'succeeded' CHECK (status IN ('succeeded', 'partial', 'failed')),
    warnings_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(warnings_json)),
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE INDEX mcp_config_imports_scope_idx
ON mcp_config_imports(project_id, created_at DESC);

CREATE TABLE mcp_connection_diagnostics (
    id TEXT PRIMARY KEY,
    server_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ok', 'failed', 'degraded')),
    transport_type TEXT NOT NULL CHECK (transport_type IN ('stdio', 'streamable_http', 'sse')),
    checked_steps_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(checked_steps_json)),
    error_message TEXT NOT NULL DEFAULT '',
    stdout_excerpt TEXT NOT NULL DEFAULT '',
    stderr_excerpt TEXT NOT NULL DEFAULT '',
    response_excerpt TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(server_id) REFERENCES mcp_servers(id) ON DELETE CASCADE
);

CREATE INDEX mcp_connection_diagnostics_server_idx
ON mcp_connection_diagnostics(server_id, created_at DESC);

CREATE TABLE mcp_server_tools (
    id TEXT PRIMARY KEY,
    server_id TEXT NOT NULL,
    tool_name TEXT NOT NULL CHECK (length(trim(tool_name)) > 0),
    title TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    input_schema_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(input_schema_json)),
    schema_status TEXT NOT NULL DEFAULT 'ok' CHECK (schema_status IN ('ok', 'degraded', 'invalid')),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    dangerous_hint INTEGER NOT NULL DEFAULT 0 CHECK (dangerous_hint IN (0, 1)),
    discovered_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(server_id) REFERENCES mcp_servers(id) ON DELETE CASCADE,
    UNIQUE(server_id, tool_name)
);

CREATE INDEX mcp_server_tools_server_idx
ON mcp_server_tools(server_id, enabled, schema_status, tool_name);

CREATE TABLE mcp_tool_invocations (
    id TEXT PRIMARY KEY,
    server_id TEXT NOT NULL,
    tool_id TEXT,
    project_id TEXT,
    conversation_id TEXT,
    tool_name TEXT NOT NULL CHECK (length(trim(tool_name)) > 0),
    arguments_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(arguments_json)),
    status TEXT NOT NULL DEFAULT 'pending_confirmation' CHECK (status IN ('pending_confirmation', 'approved', 'succeeded', 'failed', 'rejected')),
    requires_confirmation INTEGER NOT NULL DEFAULT 1 CHECK (requires_confirmation IN (0, 1)),
    confirmed_by_user INTEGER NOT NULL DEFAULT 0 CHECK (confirmed_by_user IN (0, 1)),
    result_text TEXT NOT NULL DEFAULT '',
    result_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(result_json)),
    error_message TEXT NOT NULL DEFAULT '',
    requested_by TEXT NOT NULL DEFAULT 'user',
    confirmed_at TEXT,
    finished_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(server_id) REFERENCES mcp_servers(id) ON DELETE CASCADE,
    FOREIGN KEY(tool_id) REFERENCES mcp_server_tools(id) ON DELETE SET NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);

CREATE INDEX mcp_tool_invocations_scope_idx
ON mcp_tool_invocations(project_id, conversation_id, status, updated_at DESC);
CREATE INDEX mcp_tool_invocations_server_idx
ON mcp_tool_invocations(server_id, tool_name, updated_at DESC);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS mcp_tool_invocations_server_idx;
DROP INDEX IF EXISTS mcp_tool_invocations_scope_idx;
DROP TABLE IF EXISTS mcp_tool_invocations;
DROP INDEX IF EXISTS mcp_server_tools_server_idx;
DROP TABLE IF EXISTS mcp_server_tools;
DROP INDEX IF EXISTS mcp_connection_diagnostics_server_idx;
DROP TABLE IF EXISTS mcp_connection_diagnostics;
DROP INDEX IF EXISTS mcp_config_imports_scope_idx;
DROP TABLE IF EXISTS mcp_config_imports;
DROP INDEX IF EXISTS mcp_servers_scope_idx;
DROP TABLE IF EXISTS mcp_servers;
"""

MIGRATION = Migration(
    version="20260629_0022_m29_mcp_compat",
    name="M29 MCP compatibility registry and invocation records",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
