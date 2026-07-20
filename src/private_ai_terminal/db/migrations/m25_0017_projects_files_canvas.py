"""M25 Project, file registry, and Canvas state backend."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
CREATE TABLE projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived', 'deleted_soft')),
    default_space_id TEXT,
    default_model_instance_id TEXT,
    default_context_limit INTEGER NOT NULL DEFAULT 40 CHECK (default_context_limit >= 0 AND default_context_limit <= 500),
    default_memory_mode INTEGER NOT NULL DEFAULT 1 CHECK (default_memory_mode >= 0 AND default_memory_mode <= 3),
    tool_settings_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(tool_settings_json)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(default_space_id) REFERENCES spaces(id) ON DELETE SET NULL,
    FOREIGN KEY(default_model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL
);

CREATE INDEX projects_status_updated_idx
ON projects(status, updated_at DESC);

CREATE TABLE project_conversation_links (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    conversation_id TEXT NOT NULL UNIQUE,
    link_type TEXT NOT NULL DEFAULT 'project_chat' CHECK (link_type IN ('project_chat', 'imported_chat', 'reference_chat')),
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);

CREATE INDEX project_conversation_links_project_idx
ON project_conversation_links(project_id, created_at DESC);

CREATE TABLE project_files (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    conversation_id TEXT,
    display_name TEXT NOT NULL CHECK (length(trim(display_name)) > 0),
    original_filename TEXT NOT NULL DEFAULT '',
    file_kind TEXT NOT NULL DEFAULT 'document' CHECK (file_kind IN ('image', 'audio', 'document', 'pdf', 'spreadsheet', 'code', 'archive', 'artifact', 'sandbox_output', 'search_report', 'canvas_content', 'other')),
    mime_type TEXT NOT NULL DEFAULT '',
    size_bytes INTEGER NOT NULL DEFAULT 0 CHECK (size_bytes >= 0),
    checksum_sha256 TEXT NOT NULL DEFAULT '',
    storage_ref TEXT NOT NULL DEFAULT '',
    storage_status TEXT NOT NULL DEFAULT 'registered' CHECK (storage_status IN ('registered', 'stored', 'indexed', 'archived', 'failed')),
    content_summary TEXT NOT NULL DEFAULT '',
    text_excerpt TEXT NOT NULL DEFAULT '',
    context_enabled INTEGER NOT NULL DEFAULT 0 CHECK (context_enabled IN (0, 1)),
    indexed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    CHECK (project_id IS NOT NULL OR conversation_id IS NOT NULL),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);

CREATE INDEX project_files_project_idx
ON project_files(project_id, storage_status, updated_at DESC);

CREATE INDEX project_files_conversation_idx
ON project_files(conversation_id, context_enabled, updated_at DESC);

CREATE TABLE canvas_states (
    id TEXT PRIMARY KEY,
    owner_type TEXT NOT NULL CHECK (owner_type IN ('project', 'conversation')),
    owner_id TEXT NOT NULL,
    is_open INTEGER NOT NULL DEFAULT 1 CHECK (is_open IN (0, 1)),
    active_tab_key TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    UNIQUE(owner_type, owner_id)
);

CREATE INDEX canvas_states_owner_idx
ON canvas_states(owner_type, owner_id);

CREATE TABLE canvas_tabs (
    id TEXT PRIMARY KEY,
    canvas_state_id TEXT NOT NULL,
    tab_key TEXT NOT NULL CHECK (length(trim(tab_key)) > 0),
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    tab_kind TEXT NOT NULL DEFAULT 'preview' CHECK (tab_kind IN ('file_preview', 'python_result', 'chart', 'table', 'search_report', 'pending_change', 'log_detail', 'memory_debug', 'worldbook_entry', 'preview', 'other')),
    source_type TEXT NOT NULL DEFAULT '',
    source_id TEXT,
    content_snapshot TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 100,
    is_pinned INTEGER NOT NULL DEFAULT 0 CHECK (is_pinned IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(canvas_state_id) REFERENCES canvas_states(id) ON DELETE CASCADE,
    UNIQUE(canvas_state_id, tab_key)
);

CREATE INDEX canvas_tabs_state_order_idx
ON canvas_tabs(canvas_state_id, sort_order, tab_key);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS canvas_tabs_state_order_idx;
DROP TABLE IF EXISTS canvas_tabs;
DROP INDEX IF EXISTS canvas_states_owner_idx;
DROP TABLE IF EXISTS canvas_states;
DROP INDEX IF EXISTS project_files_conversation_idx;
DROP INDEX IF EXISTS project_files_project_idx;
DROP TABLE IF EXISTS project_files;
DROP INDEX IF EXISTS project_conversation_links_project_idx;
DROP TABLE IF EXISTS project_conversation_links;
DROP INDEX IF EXISTS projects_status_updated_idx;
DROP TABLE IF EXISTS projects;
"""

MIGRATION = Migration(
    version="20260629_0017_m25_projects_files_canvas",
    name="M25 Project file registry and Canvas state",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
