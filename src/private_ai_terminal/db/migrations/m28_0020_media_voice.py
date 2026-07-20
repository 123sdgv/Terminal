"""M28 image and voice task registry."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
CREATE TABLE media_tool_configs (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    tool_kind TEXT NOT NULL CHECK (tool_kind IN ('image_understanding', 'ocr', 'image_generation', 'speech_to_text', 'text_to_speech')),
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    provider_name TEXT NOT NULL DEFAULT 'manual',
    api_base_url TEXT NOT NULL DEFAULT '',
    api_key_ref TEXT,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    requires_confirmation INTEGER NOT NULL DEFAULT 1 CHECK (requires_confirmation IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY(api_key_ref) REFERENCES api_key_refs(id) ON DELETE SET NULL
);

CREATE INDEX media_tool_configs_scope_idx
ON media_tool_configs(project_id, tool_kind, enabled);

CREATE TABLE media_assets (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    conversation_id TEXT,
    asset_kind TEXT NOT NULL CHECK (asset_kind IN ('image', 'audio', 'generated_image', 'generated_audio', 'ocr_text', 'transcript')),
    display_name TEXT NOT NULL CHECK (length(trim(display_name)) > 0),
    original_filename TEXT NOT NULL DEFAULT '',
    mime_type TEXT NOT NULL DEFAULT '',
    size_bytes INTEGER NOT NULL DEFAULT 0 CHECK (size_bytes >= 0),
    checksum_sha256 TEXT NOT NULL DEFAULT '',
    storage_ref TEXT NOT NULL DEFAULT '',
    storage_status TEXT NOT NULL DEFAULT 'registered' CHECK (storage_status IN ('registered', 'available', 'missing', 'generated')),
    content_summary TEXT NOT NULL DEFAULT '',
    text_excerpt TEXT NOT NULL DEFAULT '',
    context_enabled INTEGER NOT NULL DEFAULT 0 CHECK (context_enabled IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    CHECK (project_id IS NOT NULL OR conversation_id IS NOT NULL),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);

CREATE INDEX media_assets_owner_idx
ON media_assets(project_id, conversation_id, asset_kind, updated_at DESC);

CREATE TABLE media_tasks (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    conversation_id TEXT,
    task_kind TEXT NOT NULL CHECK (task_kind IN ('image_understanding', 'ocr', 'image_generation', 'speech_to_text', 'text_to_speech')),
    provider_config_id TEXT,
    input_asset_id TEXT,
    output_asset_id TEXT,
    prompt_text TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending_confirmation' CHECK (status IN ('pending_confirmation', 'succeeded', 'failed', 'rejected')),
    requires_confirmation INTEGER NOT NULL DEFAULT 1 CHECK (requires_confirmation IN (0, 1)),
    confirmed_by_user INTEGER NOT NULL DEFAULT 0 CHECK (confirmed_by_user IN (0, 1)),
    result_text TEXT NOT NULL DEFAULT '',
    result_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(result_json)),
    confirmed_at TEXT,
    finished_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    CHECK (project_id IS NOT NULL OR conversation_id IS NOT NULL),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
    FOREIGN KEY(provider_config_id) REFERENCES media_tool_configs(id) ON DELETE SET NULL,
    FOREIGN KEY(input_asset_id) REFERENCES media_assets(id) ON DELETE SET NULL,
    FOREIGN KEY(output_asset_id) REFERENCES media_assets(id) ON DELETE SET NULL
);

CREATE INDEX media_tasks_owner_status_idx
ON media_tasks(project_id, conversation_id, task_kind, status, updated_at DESC);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS media_tasks_owner_status_idx;
DROP TABLE IF EXISTS media_tasks;
DROP INDEX IF EXISTS media_assets_owner_idx;
DROP TABLE IF EXISTS media_assets;
DROP INDEX IF EXISTS media_tool_configs_scope_idx;
DROP TABLE IF EXISTS media_tool_configs;
"""

MIGRATION = Migration(
    version="20260629_0020_m28_media_voice",
    name="M28 image and voice task registry",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
