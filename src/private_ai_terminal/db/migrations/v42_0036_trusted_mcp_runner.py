"""V42 MCP-01 trusted MCP runner execution and context receipts."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = r"""
ALTER TABLE mcp_servers
ADD COLUMN env_key_refs_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(env_key_refs_json));

ALTER TABLE mcp_servers
ADD COLUMN header_key_refs_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(header_key_refs_json));

ALTER TABLE mcp_tool_invocations
ADD COLUMN execution_mode TEXT NOT NULL DEFAULT 'legacy_untrusted'
CHECK (execution_mode IN ('legacy_untrusted', 'trusted_runner'));

ALTER TABLE mcp_tool_invocations ADD COLUMN space_id TEXT REFERENCES spaces(id) ON DELETE SET NULL;
ALTER TABLE mcp_tool_invocations ADD COLUMN turn_id TEXT;
ALTER TABLE mcp_tool_invocations ADD COLUMN model_instance_id TEXT REFERENCES model_instances(id) ON DELETE SET NULL;
ALTER TABLE mcp_tool_invocations ADD COLUMN capability_invocation_id TEXT REFERENCES capability_invocations(id) ON DELETE SET NULL;
ALTER TABLE mcp_tool_invocations ADD COLUMN capability_context_result_id TEXT REFERENCES capability_context_results(id) ON DELETE SET NULL;
ALTER TABLE mcp_tool_invocations ADD COLUMN runner_request_hash TEXT;
ALTER TABLE mcp_tool_invocations ADD COLUMN runner_response_hash TEXT;
ALTER TABLE mcp_tool_invocations ADD COLUMN runner_started_at TEXT;
ALTER TABLE mcp_tool_invocations ADD COLUMN runner_finished_at TEXT;
ALTER TABLE mcp_tool_invocations ADD COLUMN transport_protocol_version TEXT;

CREATE UNIQUE INDEX mcp_tool_invocations_capability_invocation_uidx
ON mcp_tool_invocations(capability_invocation_id)
WHERE capability_invocation_id IS NOT NULL;

CREATE UNIQUE INDEX mcp_tool_invocations_capability_result_uidx
ON mcp_tool_invocations(capability_context_result_id)
WHERE capability_context_result_id IS NOT NULL;

CREATE INDEX mcp_tool_invocations_execution_mode_idx
ON mcp_tool_invocations(execution_mode, status, updated_at DESC);

UPDATE capability_registry
SET lifecycle_state = 'available',
    metadata_json = json_set(
        metadata_json,
        '$.mcp01_trusted_runner', 1,
        '$.trusted_runner_transports', json('["stdio","streamable_http"]'),
        '$.legacy_sse_runner_enabled', 0,
        '$.client_result_body_trusted', 0,
        '$.context_requires_explicit_grant', 1
    ),
    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
WHERE capability_key = 'mcp_tool_results';
"""

DOWNGRADE_SQL = r"""
UPDATE capability_registry
SET lifecycle_state = 'shell',
    metadata_json = json_remove(
        metadata_json,
        '$.mcp01_trusted_runner',
        '$.trusted_runner_transports',
        '$.legacy_sse_runner_enabled',
        '$.client_result_body_trusted',
        '$.context_requires_explicit_grant'
    ),
    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
WHERE capability_key = 'mcp_tool_results';

DROP INDEX IF EXISTS mcp_tool_invocations_execution_mode_idx;
DROP INDEX IF EXISTS mcp_tool_invocations_capability_result_uidx;
DROP INDEX IF EXISTS mcp_tool_invocations_capability_invocation_uidx;
ALTER TABLE mcp_tool_invocations DROP COLUMN transport_protocol_version;
ALTER TABLE mcp_tool_invocations DROP COLUMN runner_finished_at;
ALTER TABLE mcp_tool_invocations DROP COLUMN runner_started_at;
ALTER TABLE mcp_tool_invocations DROP COLUMN runner_response_hash;
ALTER TABLE mcp_tool_invocations DROP COLUMN runner_request_hash;
ALTER TABLE mcp_tool_invocations DROP COLUMN capability_context_result_id;
ALTER TABLE mcp_tool_invocations DROP COLUMN capability_invocation_id;
ALTER TABLE mcp_tool_invocations DROP COLUMN model_instance_id;
ALTER TABLE mcp_tool_invocations DROP COLUMN turn_id;
ALTER TABLE mcp_tool_invocations DROP COLUMN space_id;
ALTER TABLE mcp_tool_invocations DROP COLUMN execution_mode;
ALTER TABLE mcp_servers DROP COLUMN header_key_refs_json;
ALTER TABLE mcp_servers DROP COLUMN env_key_refs_json;
"""

MIGRATION = Migration(
    version="20260731_0036_v42_trusted_mcp_runner",
    name="V42 trusted MCP runner execution and context receipts",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
