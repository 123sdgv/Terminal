"""V42 WORLD-01 versioned Room, Project, and Object worldbook contracts."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = r"""
CREATE TABLE worldbook_entries (
    id TEXT PRIMARY KEY,
    owner_type TEXT NOT NULL CHECK (owner_type IN ('room', 'project', 'object')),
    owner_id TEXT NOT NULL CHECK (length(trim(owner_id)) > 0),
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    priority INTEGER NOT NULL DEFAULT 100 CHECK (priority BETWEEN 0 AND 1000),
    token_budget INTEGER NOT NULL DEFAULT 512 CHECK (token_budget BETWEEN 1 AND 8192),
    active_version_id TEXT,
    created_by_actor_type TEXT NOT NULL DEFAULT 'system',
    created_by_actor_id TEXT,
    created_via_pending_change_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    disabled_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(created_via_pending_change_id) REFERENCES pending_changes(id) ON DELETE SET NULL
);
CREATE INDEX worldbook_entries_owner_idx
ON worldbook_entries(owner_type, owner_id, enabled, priority DESC, updated_at DESC);

CREATE TABLE worldbook_versions (
    id TEXT PRIMARY KEY,
    entry_id TEXT NOT NULL,
    version_number INTEGER NOT NULL CHECK (version_number >= 1),
    trigger_keywords_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(trigger_keywords_json)),
    content_text TEXT NOT NULL CHECK (length(trim(content_text)) > 0),
    content_hash TEXT NOT NULL CHECK (length(content_hash) = 64),
    created_by_actor_type TEXT NOT NULL DEFAULT 'system',
    created_by_actor_id TEXT,
    created_via_pending_change_id TEXT,
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(entry_id) REFERENCES worldbook_entries(id) ON DELETE CASCADE,
    FOREIGN KEY(created_via_pending_change_id) REFERENCES pending_changes(id) ON DELETE SET NULL,
    UNIQUE(entry_id, version_number)
);
CREATE INDEX worldbook_versions_entry_idx
ON worldbook_versions(entry_id, version_number DESC);

"""

DOWNGRADE_SQL = r"""
DROP INDEX IF EXISTS worldbook_versions_entry_idx;
DROP TABLE IF EXISTS worldbook_versions;
DROP INDEX IF EXISTS worldbook_entries_owner_idx;
DROP TABLE IF EXISTS worldbook_entries;
"""

MIGRATION = Migration(
    version="20260801_0039_v42_worldbook_contracts",
    name="V42 versioned worldbook entries, deterministic triggers, and CTX provenance",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
