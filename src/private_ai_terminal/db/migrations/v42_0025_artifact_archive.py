"""V42 Artifact Kernel and per-conversation archive foundation."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
CREATE TABLE files (
    id TEXT PRIMARY KEY,
    owner_space_id TEXT NOT NULL,
    owner_project_id TEXT,
    original_filename TEXT NOT NULL DEFAULT '',
    mime_type TEXT NOT NULL DEFAULT 'application/octet-stream',
    size_bytes INTEGER NOT NULL DEFAULT 0 CHECK (size_bytes >= 0),
    checksum_sha256 TEXT NOT NULL DEFAULT '',
    storage_ref TEXT NOT NULL DEFAULT '',
    storage_status TEXT NOT NULL DEFAULT 'registered' CHECK (
        storage_status IN ('registered', 'available', 'missing', 'quarantined', 'purged')
    ),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(owner_space_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    FOREIGN KEY(owner_project_id) REFERENCES projects(id) ON DELETE SET NULL
);

CREATE INDEX files_owner_idx ON files(owner_space_id, owner_project_id, created_at DESC);
CREATE INDEX files_checksum_idx ON files(checksum_sha256) WHERE checksum_sha256 <> '';

CREATE TABLE conversation_artifacts (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    space_id TEXT NOT NULL,
    project_id TEXT,
    artifact_type TEXT NOT NULL CHECK (
        artifact_type IN (
            'document', 'image', 'code', 'code_package', 'archive',
            'reference_bridge_txt', 'sandbox_output', 'search_report',
            'audio', 'other'
        )
    ),
    display_name TEXT NOT NULL CHECK (length(trim(display_name)) > 0),
    origin_type TEXT NOT NULL CHECK (origin_type IN ('user', 'model', 'tool', 'system')),
    created_by_model_instance_id TEXT,
    active_version_id TEXT,
    lifecycle_status TEXT NOT NULL DEFAULT 'active' CHECK (
        lifecycle_status IN ('active', 'expiring', 'purge_pending', 'purged')
    ),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT,
    FOREIGN KEY(space_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL,
    FOREIGN KEY(active_version_id) REFERENCES artifact_versions(id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED
);

CREATE UNIQUE INDEX conversation_artifacts_idempotency_idx
ON conversation_artifacts(idempotency_key);

CREATE INDEX conversation_artifacts_conversation_idx
ON conversation_artifacts(conversation_id, lifecycle_status, created_at DESC);
CREATE INDEX conversation_artifacts_space_idx
ON conversation_artifacts(space_id, project_id, created_at DESC);
CREATE INDEX conversation_artifacts_type_idx
ON conversation_artifacts(artifact_type, lifecycle_status, created_at DESC);

CREATE TABLE artifact_versions (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    artifact_id TEXT NOT NULL,
    version_number INTEGER NOT NULL CHECK (version_number >= 1),
    file_id TEXT,
    original_filename TEXT NOT NULL DEFAULT '',
    mime_type TEXT NOT NULL DEFAULT 'text/plain',
    size_bytes INTEGER NOT NULL DEFAULT 0 CHECK (size_bytes >= 0),
    checksum_sha256 TEXT NOT NULL,
    content_text TEXT NOT NULL DEFAULT '',
    preview_text TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK (
        status IN ('complete', 'partial', 'failed', 'interrupted', 'superseded')
    ),
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(artifact_id) REFERENCES conversation_artifacts(id) ON DELETE RESTRICT,
    FOREIGN KEY(file_id) REFERENCES files(id) ON DELETE SET NULL,
    UNIQUE(artifact_id, version_number)
);

CREATE UNIQUE INDEX artifact_versions_idempotency_idx
ON artifact_versions(idempotency_key);

CREATE INDEX artifact_versions_artifact_idx ON artifact_versions(artifact_id, version_number);
CREATE INDEX artifact_versions_checksum_idx ON artifact_versions(checksum_sha256);
CREATE INDEX artifact_versions_status_idx ON artifact_versions(status, created_at DESC);

CREATE TABLE artifact_sources (
    id TEXT PRIMARY KEY,
    artifact_version_id TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK (
        source_type IN (
            'user_upload', 'model_output', 'tool_output', 'sandbox', 'search',
            'reference_bridge', 'message', 'manual_import', 'copied_artifact'
        )
    ),
    source_id TEXT,
    source_version_id TEXT,
    source_snapshot_hash TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(artifact_version_id) REFERENCES artifact_versions(id) ON DELETE RESTRICT
);

CREATE INDEX artifact_sources_version_idx ON artifact_sources(artifact_version_id, created_at);
CREATE INDEX artifact_sources_origin_idx ON artifact_sources(source_type, source_id, source_version_id);

CREATE TABLE artifact_message_links (
    id TEXT PRIMARY KEY,
    artifact_version_id TEXT NOT NULL,
    message_id TEXT NOT NULL,
    message_version_id TEXT NOT NULL,
    link_type TEXT NOT NULL CHECK (link_type IN ('attached', 'generated', 'referenced', 'copied')),
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(artifact_version_id) REFERENCES artifact_versions(id) ON DELETE RESTRICT,
    FOREIGN KEY(message_id) REFERENCES messages(id) ON DELETE RESTRICT,
    FOREIGN KEY(message_version_id) REFERENCES message_versions(id) ON DELETE RESTRICT,
    UNIQUE(artifact_version_id, message_version_id, link_type)
);

CREATE INDEX artifact_message_links_message_idx
ON artifact_message_links(message_id, message_version_id, created_at DESC);

CREATE TABLE artifact_ctx_links (
    id TEXT PRIMARY KEY,
    artifact_version_id TEXT NOT NULL,
    context_build_record_id TEXT NOT NULL,
    link_type TEXT NOT NULL CHECK (link_type IN ('used', 'generated', 'mentioned')),
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(artifact_version_id) REFERENCES artifact_versions(id) ON DELETE RESTRICT,
    FOREIGN KEY(context_build_record_id) REFERENCES context_build_records(id) ON DELETE RESTRICT,
    UNIQUE(artifact_version_id, context_build_record_id, link_type)
);

CREATE INDEX artifact_ctx_links_context_idx
ON artifact_ctx_links(context_build_record_id, created_at DESC);

CREATE TABLE artifact_retention_state (
    artifact_id TEXT PRIMARY KEY,
    state TEXT NOT NULL DEFAULT 'active' CHECK (
        state IN ('active', 'expiring', 'reviewed', 'purge_pending', 'purged')
    ),
    review_after TEXT,
    reviewed_at TEXT,
    purge_approved_at TEXT,
    purged_at TEXT,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(artifact_id) REFERENCES conversation_artifacts(id) ON DELETE RESTRICT
);

CREATE INDEX artifact_retention_review_idx ON artifact_retention_state(state, review_after);

CREATE TABLE retention_review_jobs (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'prepared' CHECK (
        status IN ('prepared', 'reviewed', 'cancelled', 'purge_pending', 'completed', 'failed')
    ),
    artifact_count INTEGER NOT NULL DEFAULT 0 CHECK (artifact_count >= 0),
    total_size_bytes INTEGER NOT NULL DEFAULT 0 CHECK (total_size_bytes >= 0),
    review_snapshot_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(review_snapshot_json)),
    review_snapshot_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    reviewed_at TEXT,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT
);

CREATE UNIQUE INDEX retention_review_jobs_idempotency_idx
ON retention_review_jobs(idempotency_key);

CREATE INDEX retention_review_jobs_conversation_idx
ON retention_review_jobs(conversation_id, created_at DESC);
CREATE INDEX retention_review_jobs_status_idx
ON retention_review_jobs(status, created_at DESC);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS retention_review_jobs_status_idx;
DROP INDEX IF EXISTS retention_review_jobs_idempotency_idx;
DROP INDEX IF EXISTS retention_review_jobs_conversation_idx;
DROP TABLE IF EXISTS retention_review_jobs;
DROP INDEX IF EXISTS artifact_retention_review_idx;
DROP TABLE IF EXISTS artifact_retention_state;
DROP INDEX IF EXISTS artifact_ctx_links_context_idx;
DROP TABLE IF EXISTS artifact_ctx_links;
DROP INDEX IF EXISTS artifact_message_links_message_idx;
DROP TABLE IF EXISTS artifact_message_links;
DROP INDEX IF EXISTS artifact_sources_origin_idx;
DROP INDEX IF EXISTS artifact_sources_version_idx;
DROP TABLE IF EXISTS artifact_sources;
UPDATE conversation_artifacts SET active_version_id = NULL;
DROP INDEX IF EXISTS artifact_versions_status_idx;
DROP INDEX IF EXISTS artifact_versions_idempotency_idx;
DROP INDEX IF EXISTS artifact_versions_checksum_idx;
DROP INDEX IF EXISTS artifact_versions_artifact_idx;
DROP TABLE IF EXISTS artifact_versions;
DROP INDEX IF EXISTS conversation_artifacts_type_idx;
DROP INDEX IF EXISTS conversation_artifacts_idempotency_idx;
DROP INDEX IF EXISTS conversation_artifacts_space_idx;
DROP INDEX IF EXISTS conversation_artifacts_conversation_idx;
DROP TABLE IF EXISTS conversation_artifacts;
DROP INDEX IF EXISTS files_checksum_idx;
DROP INDEX IF EXISTS files_owner_idx;
DROP TABLE IF EXISTS files;
"""

MIGRATION = Migration(
    version="20260728_0025_v42_artifact_archive",
    name="V42 Artifact Kernel and conversation archive foundation",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
