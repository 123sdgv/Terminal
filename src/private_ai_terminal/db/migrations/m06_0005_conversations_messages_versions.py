"""M06 conversations, message versions, token stats, and branch skeleton."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
CREATE TABLE conversations (
    id TEXT PRIMARY KEY,
    space_id TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived', 'deleted_soft')),
    root_branch_id TEXT,
    active_branch_id TEXT,
    context_start_message_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    archived_at TEXT,
    deleted_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(space_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    FOREIGN KEY(root_branch_id) REFERENCES conversation_branches(id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY(active_branch_id) REFERENCES conversation_branches(id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY(context_start_message_id) REFERENCES messages(id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED
);

CREATE TABLE conversation_branches (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    parent_branch_id TEXT,
    forked_from_message_id TEXT,
    forked_from_version_id TEXT,
    branch_title TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT,
    FOREIGN KEY(parent_branch_id) REFERENCES conversation_branches(id) ON DELETE RESTRICT,
    FOREIGN KEY(forked_from_message_id) REFERENCES messages(id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY(forked_from_version_id) REFERENCES message_versions(id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED
);

CREATE INDEX conversation_branches_conversation_idx
ON conversation_branches(conversation_id, created_at);

CREATE TABLE messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    branch_id TEXT NOT NULL,
    parent_message_id TEXT,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system', 'tool', 'summary', 'status')),
    author_type TEXT NOT NULL DEFAULT 'user'
        CHECK (author_type IN ('user', 'core_ai', 'room_external_model', 'compression_worker', 'tool_model', 'system')),
    author_model_instance_id TEXT,
    space_id TEXT NOT NULL,
    active_version_id TEXT,
    token_count INTEGER CHECK (token_count IS NULL OR token_count >= 0),
    char_count INTEGER NOT NULL DEFAULT 0 CHECK (char_count >= 0),
    token_status TEXT NOT NULL DEFAULT 'unknown' CHECK (token_status IN ('known', 'unknown', 'estimated')),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived', 'deleted_soft', 'superseded')),
    is_edited INTEGER NOT NULL DEFAULT 0 CHECK (is_edited IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    archived_at TEXT,
    deleted_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT,
    FOREIGN KEY(branch_id) REFERENCES conversation_branches(id) ON DELETE RESTRICT,
    FOREIGN KEY(parent_message_id) REFERENCES messages(id) ON DELETE RESTRICT,
    FOREIGN KEY(author_model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL,
    FOREIGN KEY(space_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    FOREIGN KEY(active_version_id) REFERENCES message_versions(id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED
);

CREATE INDEX messages_conversation_branch_idx
ON messages(conversation_id, branch_id, created_at);

CREATE INDEX messages_parent_idx ON messages(parent_message_id);
CREATE INDEX messages_space_status_idx ON messages(space_id, status);

CREATE TABLE message_versions (
    id TEXT PRIMARY KEY,
    message_id TEXT NOT NULL,
    version_number INTEGER NOT NULL CHECK (version_number >= 1),
    content TEXT NOT NULL,
    created_by TEXT NOT NULL DEFAULT 'user'
        CHECK (created_by IN ('user', 'assistant', 'system', 'tool')),
    created_at TEXT NOT NULL,
    edit_reason TEXT NOT NULL DEFAULT '',
    token_count INTEGER CHECK (token_count IS NULL OR token_count >= 0),
    char_count INTEGER NOT NULL CHECK (char_count >= 0),
    token_status TEXT NOT NULL DEFAULT 'unknown' CHECK (token_status IN ('known', 'unknown', 'estimated')),
    is_user_edited_assistant_message INTEGER NOT NULL DEFAULT 0 CHECK (is_user_edited_assistant_message IN (0, 1)),
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(message_id) REFERENCES messages(id) ON DELETE RESTRICT,
    UNIQUE(message_id, version_number)
);

CREATE INDEX message_versions_message_idx
ON message_versions(message_id, version_number);

CREATE TABLE message_token_stats (
    id TEXT PRIMARY KEY,
    message_id TEXT NOT NULL,
    message_version_id TEXT NOT NULL,
    token_count INTEGER CHECK (token_count IS NULL OR token_count >= 0),
    char_count INTEGER NOT NULL CHECK (char_count >= 0),
    token_status TEXT NOT NULL DEFAULT 'unknown' CHECK (token_status IN ('known', 'unknown', 'estimated')),
    tokenizer_name TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(message_id) REFERENCES messages(id) ON DELETE RESTRICT,
    FOREIGN KEY(message_version_id) REFERENCES message_versions(id) ON DELETE RESTRICT
);

CREATE INDEX message_token_stats_message_idx
ON message_token_stats(message_id, created_at);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS message_token_stats_message_idx;
DROP TABLE IF EXISTS message_token_stats;
DROP INDEX IF EXISTS message_versions_message_idx;
DROP TABLE IF EXISTS message_versions;
DROP INDEX IF EXISTS messages_space_status_idx;
DROP INDEX IF EXISTS messages_parent_idx;
DROP INDEX IF EXISTS messages_conversation_branch_idx;
DROP TABLE IF EXISTS messages;
DROP INDEX IF EXISTS conversation_branches_conversation_idx;
DROP TABLE IF EXISTS conversation_branches;
DROP TABLE IF EXISTS conversations;
"""

MIGRATION = Migration(
    version="20260625_0005_m06_conversations_messages_versions_branches",
    name="M06 conversations messages versions and branches",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
