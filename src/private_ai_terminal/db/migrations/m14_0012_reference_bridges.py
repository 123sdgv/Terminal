"""M14 Reference Bridge authorization and snapshot tables."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
CREATE TABLE reference_bridges (
    id TEXT PRIMARY KEY,
    source_type TEXT NOT NULL CHECK (length(trim(source_type)) > 0),
    source_id TEXT,
    source_locator_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(source_locator_json)),
    target_type TEXT NOT NULL CHECK (length(trim(target_type)) > 0),
    target_id TEXT,
    target_locator_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(target_locator_json)),
    direction TEXT NOT NULL DEFAULT 'source_to_target' CHECK (direction IN ('source_to_target', 'target_to_source', 'bidirectional')),
    granularity TEXT NOT NULL CHECK (
        granularity IN (
            'title_only', 'summary', 'selected_cards', 'selected_messages', 'selected_segments',
            'document_excerpt', 'full_summary', 'profile'
        )
    ),
    snapshot_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(snapshot_json)),
    snapshot_hash TEXT NOT NULL CHECK (length(trim(snapshot_hash)) > 0),
    snapshot_created_at TEXT NOT NULL,
    snapshot_source_version TEXT,
    allowed_core_ai_bindings_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(allowed_core_ai_bindings_json)),
    allowed_model_instance_ids_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(allowed_model_instance_ids_json)),
    lifecycle TEXT NOT NULL CHECK (lifecycle IN ('one_turn', 'session', 'persistent')),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'pending', 'revoked', 'expired', 'archived')),
    auto_update INTEGER NOT NULL DEFAULT 0 CHECK (auto_update IN (0, 1)),
    writeback_policy TEXT NOT NULL DEFAULT 'suggest_only' CHECK (writeback_policy IN ('suggest_only', 'pending_change_only', 'disabled')),
    expires_at TEXT,
    revoked_at TEXT,
    revoked_by_actor_type TEXT,
    revoked_by_actor_id TEXT,
    revoke_reason TEXT NOT NULL DEFAULT '',
    created_by_actor_type TEXT NOT NULL DEFAULT 'user',
    created_by_actor_id TEXT,
    created_by_model_instance_id TEXT,
    created_via_pending_change_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(created_by_model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL,
    FOREIGN KEY(created_via_pending_change_id) REFERENCES pending_changes(id) ON DELETE SET NULL
);

CREATE INDEX reference_bridges_source_idx
ON reference_bridges(source_type, source_id, status);

CREATE INDEX reference_bridges_target_idx
ON reference_bridges(target_type, target_id, status);

CREATE INDEX reference_bridges_lifecycle_idx
ON reference_bridges(lifecycle, status, expires_at);

CREATE INDEX reference_bridges_snapshot_idx
ON reference_bridges(snapshot_hash);

CREATE INDEX reference_bridges_pending_idx
ON reference_bridges(created_via_pending_change_id);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS reference_bridges_pending_idx;
DROP INDEX IF EXISTS reference_bridges_snapshot_idx;
DROP INDEX IF EXISTS reference_bridges_lifecycle_idx;
DROP INDEX IF EXISTS reference_bridges_target_idx;
DROP INDEX IF EXISTS reference_bridges_source_idx;
DROP TABLE IF EXISTS reference_bridges;
"""

MIGRATION = Migration(
    version="20260626_0012_m14_reference_bridges",
    name="M14 Reference Bridge authorization snapshots",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
