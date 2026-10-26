"""V42 Reference Bridge selection sessions and frozen TXT packages."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
CREATE TABLE reference_bridge_sessions (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    source_conversation_id TEXT,
    target_conversation_id TEXT NOT NULL,
    source_space_id TEXT,
    target_space_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'selecting' CHECK (
        status IN ('selecting', 'confirmed', 'attached', 'cancelled')
    ),
    created_by_actor_type TEXT NOT NULL DEFAULT 'user',
    created_by_actor_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    confirmed_at TEXT,
    attached_at TEXT,
    cancelled_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(source_conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT,
    FOREIGN KEY(target_conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT,
    FOREIGN KEY(source_space_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    FOREIGN KEY(target_space_id) REFERENCES spaces(id) ON DELETE RESTRICT
);

CREATE UNIQUE INDEX reference_bridge_sessions_idempotency_idx
ON reference_bridge_sessions(idempotency_key);
CREATE INDEX reference_bridge_sessions_target_status_idx
ON reference_bridge_sessions(target_conversation_id, status, created_at DESC);
CREATE INDEX reference_bridge_sessions_source_idx
ON reference_bridge_sessions(source_conversation_id, created_at DESC);

CREATE TABLE reference_bridge_selections (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    selection_type TEXT NOT NULL CHECK (selection_type IN ('message_body', 'memory_text')),
    source_id TEXT NOT NULL,
    source_version_id TEXT NOT NULL DEFAULT '',
    source_conversation_id TEXT,
    source_space_id TEXT,
    source_role TEXT NOT NULL DEFAULT '',
    display_order INTEGER NOT NULL CHECK (display_order >= 1),
    snapshot_title TEXT NOT NULL,
    snapshot_text TEXT NOT NULL,
    snapshot_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(session_id) REFERENCES reference_bridge_sessions(id) ON DELETE RESTRICT,
    FOREIGN KEY(source_conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT,
    FOREIGN KEY(source_space_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    UNIQUE(session_id, selection_type, source_id, source_version_id)
);

CREATE INDEX reference_bridge_selections_session_idx
ON reference_bridge_selections(session_id, display_order, id);
CREATE INDEX reference_bridge_selections_source_idx
ON reference_bridge_selections(selection_type, source_id, source_version_id);

CREATE TABLE reference_bridge_packages (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    session_id TEXT NOT NULL UNIQUE,
    target_conversation_id TEXT NOT NULL,
    target_space_id TEXT NOT NULL,
    artifact_id TEXT NOT NULL,
    artifact_version_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'frozen' CHECK (status IN ('frozen', 'attached')),
    txt_hash TEXT NOT NULL,
    item_count INTEGER NOT NULL CHECK (item_count >= 1),
    created_at TEXT NOT NULL,
    attached_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(session_id) REFERENCES reference_bridge_sessions(id) ON DELETE RESTRICT,
    FOREIGN KEY(target_conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT,
    FOREIGN KEY(target_space_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    FOREIGN KEY(artifact_id) REFERENCES conversation_artifacts(id) ON DELETE RESTRICT,
    FOREIGN KEY(artifact_version_id) REFERENCES artifact_versions(id) ON DELETE RESTRICT
);

CREATE UNIQUE INDEX reference_bridge_packages_idempotency_idx
ON reference_bridge_packages(idempotency_key);
CREATE INDEX reference_bridge_packages_target_idx
ON reference_bridge_packages(target_conversation_id, status, created_at DESC);

CREATE TABLE reference_bridge_package_items (
    id TEXT PRIMARY KEY,
    package_id TEXT NOT NULL,
    selection_id TEXT NOT NULL,
    item_order INTEGER NOT NULL CHECK (item_order >= 1),
    selection_type TEXT NOT NULL CHECK (selection_type IN ('message_body', 'memory_text')),
    source_id TEXT NOT NULL,
    source_version_id TEXT NOT NULL DEFAULT '',
    source_conversation_id TEXT,
    source_space_id TEXT,
    snapshot_hash TEXT NOT NULL,
    char_count INTEGER NOT NULL CHECK (char_count >= 0),
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(package_id) REFERENCES reference_bridge_packages(id) ON DELETE RESTRICT,
    FOREIGN KEY(selection_id) REFERENCES reference_bridge_selections(id) ON DELETE RESTRICT,
    FOREIGN KEY(source_conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT,
    FOREIGN KEY(source_space_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    UNIQUE(package_id, item_order),
    UNIQUE(package_id, selection_id)
);

CREATE INDEX reference_bridge_package_items_package_idx
ON reference_bridge_package_items(package_id, item_order);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS reference_bridge_package_items_package_idx;
DROP TABLE IF EXISTS reference_bridge_package_items;
DROP INDEX IF EXISTS reference_bridge_packages_target_idx;
DROP INDEX IF EXISTS reference_bridge_packages_idempotency_idx;
DROP TABLE IF EXISTS reference_bridge_packages;
DROP INDEX IF EXISTS reference_bridge_selections_source_idx;
DROP INDEX IF EXISTS reference_bridge_selections_session_idx;
DROP TABLE IF EXISTS reference_bridge_selections;
DROP INDEX IF EXISTS reference_bridge_sessions_source_idx;
DROP INDEX IF EXISTS reference_bridge_sessions_target_status_idx;
DROP INDEX IF EXISTS reference_bridge_sessions_idempotency_idx;
DROP TABLE IF EXISTS reference_bridge_sessions;
"""

MIGRATION = Migration(
    version="20260728_0026_v42_reference_bridge_packages",
    name="V42 Reference Bridge selection sessions and frozen TXT packages",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
