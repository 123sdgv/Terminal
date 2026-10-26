"""V42 CTX-01 unified capability result receipts and explicit context grants."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = r"""
CREATE TABLE capability_context_results (
    id TEXT PRIMARY KEY,
    capability_invocation_id TEXT NOT NULL UNIQUE,
    capability_id TEXT NOT NULL,
    capability_key TEXT NOT NULL CHECK (length(trim(capability_key)) > 0),
    space_id TEXT NOT NULL,
    turn_id TEXT NOT NULL CHECK (length(trim(turn_id)) > 0),
    model_instance_id TEXT,
    source_type TEXT NOT NULL CHECK (length(trim(source_type)) > 0),
    source_id TEXT NOT NULL CHECK (length(trim(source_id)) > 0),
    source_version_id TEXT,
    context_status TEXT NOT NULL DEFAULT 'available' CHECK (
        context_status IN ('available', 'granted', 'revoked')
    ),
    context_text TEXT NOT NULL DEFAULT '',
    context_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(context_json)),
    context_hash TEXT NOT NULL CHECK (length(context_hash) = 64),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    granted_at TEXT,
    granted_by_actor_type TEXT,
    granted_by_actor_id TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(capability_invocation_id) REFERENCES capability_invocations(id) ON DELETE RESTRICT,
    FOREIGN KEY(capability_id) REFERENCES capability_registry(id) ON DELETE RESTRICT,
    FOREIGN KEY(space_id) REFERENCES spaces(id) ON DELETE CASCADE,
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL,
    UNIQUE(source_type, source_id, capability_invocation_id)
);

CREATE INDEX capability_context_results_scope_idx
ON capability_context_results(space_id, turn_id, context_status, updated_at DESC);

CREATE INDEX capability_context_results_source_idx
ON capability_context_results(source_type, source_id, updated_at DESC);
"""

DOWNGRADE_SQL = r"""
DROP INDEX IF EXISTS capability_context_results_source_idx;
DROP INDEX IF EXISTS capability_context_results_scope_idx;
DROP TABLE IF EXISTS capability_context_results;
"""

MIGRATION = Migration(
    version="20260731_0032_v42_capability_context_results",
    name="V42 unified capability result receipts and explicit context grants",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
