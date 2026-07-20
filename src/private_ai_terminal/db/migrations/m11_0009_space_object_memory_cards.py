"""M11 Space/Object local memory cards and links."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
CREATE TABLE memory_cards (
    id TEXT PRIMARY KEY,
    owner_scope TEXT NOT NULL CHECK (owner_scope IN ('object', 'cabinet', 'app_room', 'public_core')),
    owner_space_id TEXT,
    owner_object_id TEXT,
    source_space_id TEXT,
    source_conversation_id TEXT,
    source_message_id TEXT,
    card_type TEXT NOT NULL DEFAULT 'note' CHECK (
        card_type IN ('fact', 'preference', 'rule', 'summary', 'project_background', 'note')
    ),
    status TEXT NOT NULL CHECK (status IN ('candidate', 'active', 'archived', 'deprecated', 'conflicted')),
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    summary TEXT NOT NULL CHECK (length(trim(summary)) > 0),
    content TEXT NOT NULL DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(tags_json)),
    visibility TEXT NOT NULL DEFAULT 'local' CHECK (visibility IN ('local', 'core_ai_only', 'public_core_shell')),
    priority INTEGER NOT NULL DEFAULT 0,
    confidence REAL CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1)),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_by_actor_type TEXT NOT NULL DEFAULT 'system' CHECK (
        created_by_actor_type IN ('user', 'core_ai', 'room_external_model', 'compression_worker', 'tool_model', 'system')
    ),
    created_by_actor_id TEXT,
    created_by_model_instance_id TEXT,
    created_via_pending_change_id TEXT,
    archived_at TEXT,
    deprecated_by_card_id TEXT,
    conflict_group_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    CHECK (
        (owner_scope = 'object' AND owner_object_id IS NOT NULL) OR
        (owner_scope IN ('cabinet', 'app_room') AND owner_space_id IS NOT NULL) OR
        (owner_scope = 'public_core')
    ),
    FOREIGN KEY(owner_space_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    FOREIGN KEY(owner_object_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    FOREIGN KEY(source_space_id) REFERENCES spaces(id) ON DELETE SET NULL,
    FOREIGN KEY(source_conversation_id) REFERENCES conversations(id) ON DELETE SET NULL,
    FOREIGN KEY(source_message_id) REFERENCES messages(id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL,
    FOREIGN KEY(created_via_pending_change_id) REFERENCES pending_changes(id) ON DELETE SET NULL,
    FOREIGN KEY(deprecated_by_card_id) REFERENCES memory_cards(id) ON DELETE SET NULL
);

CREATE INDEX memory_cards_scope_status_idx ON memory_cards(owner_scope, status, priority DESC, updated_at DESC);
CREATE INDEX memory_cards_owner_object_idx ON memory_cards(owner_object_id, status, priority DESC, updated_at DESC);
CREATE INDEX memory_cards_owner_space_idx ON memory_cards(owner_space_id, status, priority DESC, updated_at DESC);
CREATE INDEX memory_cards_status_created_idx ON memory_cards(status, created_at DESC);
CREATE INDEX memory_cards_source_message_idx ON memory_cards(source_message_id);
CREATE INDEX memory_cards_conflict_group_idx ON memory_cards(conflict_group_id);

CREATE TABLE memory_links (
    id TEXT PRIMARY KEY,
    memory_card_id TEXT NOT NULL,
    link_type TEXT NOT NULL CHECK (
        link_type IN ('source', 'context_record', 'pending_change', 'promotion_source', 'archive_reason', 'conflict', 'deprecated_by')
    ),
    target_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    relation TEXT NOT NULL DEFAULT '',
    snapshot_title TEXT NOT NULL DEFAULT '',
    snapshot_summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(memory_card_id) REFERENCES memory_cards(id) ON DELETE RESTRICT
);

CREATE INDEX memory_links_card_idx ON memory_links(memory_card_id, link_type, created_at DESC);
CREATE INDEX memory_links_target_idx ON memory_links(target_type, target_id, link_type);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS memory_links_target_idx;
DROP INDEX IF EXISTS memory_links_card_idx;
DROP TABLE IF EXISTS memory_links;
DROP INDEX IF EXISTS memory_cards_conflict_group_idx;
DROP INDEX IF EXISTS memory_cards_source_message_idx;
DROP INDEX IF EXISTS memory_cards_status_created_idx;
DROP INDEX IF EXISTS memory_cards_owner_space_idx;
DROP INDEX IF EXISTS memory_cards_owner_object_idx;
DROP INDEX IF EXISTS memory_cards_scope_status_idx;
DROP TABLE IF EXISTS memory_cards;
"""

MIGRATION = Migration(
    version="20260625_0009_m11_space_object_memory_cards",
    name="M11 Space Object memory cards and links",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
