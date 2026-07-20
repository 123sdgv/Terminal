"""M02 base persistence schema."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
CREATE TABLE settings (
    id TEXT PRIMARY KEY,
    scope_type TEXT NOT NULL DEFAULT 'global'
        CHECK (scope_type IN ('global', 'system', 'space', 'object')),
    scope_id TEXT,
    key TEXT NOT NULL,
    value_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(value_json)),
    value_type TEXT NOT NULL DEFAULT 'object'
        CHECK (value_type IN ('object', 'array', 'string', 'number', 'boolean', 'null')),
    is_secret INTEGER NOT NULL DEFAULT 0 CHECK (is_secret IN (0, 1)),
    is_archived INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1)),
    archived_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(metadata_json))
);

CREATE UNIQUE INDEX settings_active_key_idx
ON settings(scope_type, COALESCE(scope_id, ''), key)
WHERE is_archived = 0;

CREATE TABLE prompts (
    id TEXT PRIMARY KEY,
    prompt_key TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    current_version_id TEXT,
    is_archived INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1)),
    archived_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(metadata_json)),
    FOREIGN KEY(current_version_id) REFERENCES prompt_versions(id)
        ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED
);

CREATE TABLE prompt_versions (
    id TEXT PRIMARY KEY,
    prompt_id TEXT NOT NULL,
    version_number INTEGER NOT NULL CHECK (version_number >= 1),
    content TEXT NOT NULL,
    content_text_count INTEGER NOT NULL CHECK (content_text_count >= 0),
    change_reason TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL DEFAULT 'system',
    is_current INTEGER NOT NULL DEFAULT 0 CHECK (is_current IN (0, 1)),
    is_archived INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1)),
    archived_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(metadata_json)),
    FOREIGN KEY(prompt_id) REFERENCES prompts(id) ON DELETE RESTRICT
);

CREATE UNIQUE INDEX prompt_versions_number_idx
ON prompt_versions(prompt_id, version_number);

CREATE UNIQUE INDEX prompt_versions_current_idx
ON prompt_versions(prompt_id)
WHERE is_current = 1 AND is_archived = 0;

CREATE TABLE logs (
    id TEXT PRIMARY KEY,
    log_type TEXT NOT NULL,
    scope_space_id TEXT,
    related_space_id TEXT,
    conversation_id TEXT,
    message_id TEXT,
    message_version_id TEXT,
    branch_id TEXT,
    model_type TEXT,
    core_ai_type TEXT,
    external_model_id TEXT,
    local_compression_model_id TEXT,
    provider TEXT,
    actor_type TEXT NOT NULL DEFAULT 'system',
    actor_id TEXT,
    action_type TEXT NOT NULL,
    target_type TEXT,
    target_id TEXT,
    risk_level TEXT NOT NULL DEFAULT 'green'
        CHECK (risk_level IN ('green', 'yellow', 'red', 'unknown')),
    before_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(before_json)),
    after_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(after_json)),
    input_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(input_json)),
    output_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(output_json)),
    reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'success'
        CHECK (status IN ('success', 'failure', 'blocked', 'pending')),
    error_message TEXT,
    user_confirmed INTEGER NOT NULL DEFAULT 0 CHECK (user_confirmed IN (0, 1)),
    confirmed_at TEXT,
    request_id TEXT,
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(metadata_json))
);

CREATE INDEX logs_type_created_idx ON logs(log_type, created_at);
CREATE INDEX logs_target_idx ON logs(target_type, target_id);
CREATE INDEX logs_request_idx ON logs(request_id);

CREATE TABLE backups (
    id TEXT PRIMARY KEY,
    backup_type TEXT NOT NULL DEFAULT 'snapshot'
        CHECK (backup_type IN ('snapshot', 'export', 'restore_drill')),
    source_database_path TEXT NOT NULL,
    backup_path TEXT NOT NULL,
    size_bytes INTEGER NOT NULL DEFAULT 0 CHECK (size_bytes >= 0),
    sha256 TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'created'
        CHECK (status IN ('created', 'verified', 'restored', 'failed')),
    is_archived INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1)),
    archived_at TEXT,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    restored_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(metadata_json))
);

CREATE INDEX backups_status_created_idx ON backups(status, created_at);
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS backups;
DROP TABLE IF EXISTS logs;
DROP INDEX IF EXISTS prompt_versions_current_idx;
DROP INDEX IF EXISTS prompt_versions_number_idx;
DROP TABLE IF EXISTS prompt_versions;
DROP TABLE IF EXISTS prompts;
DROP INDEX IF EXISTS settings_active_key_idx;
DROP TABLE IF EXISTS settings;
"""

MIGRATION = Migration(
    version="20260625_0001_m02_base_persistence",
    name="M02 base persistence tables",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
