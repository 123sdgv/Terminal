"""M09 Context Builder immutable context records."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
CREATE TABLE context_build_records (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    branch_id TEXT NOT NULL,
    trigger_message_id TEXT,
    model_instance_id TEXT NOT NULL,
    upstream_model_id TEXT NOT NULL,
    user_display_name TEXT NOT NULL,
    system_identity_type TEXT NOT NULL,
    core_ai_binding TEXT,
    runtime_role TEXT NOT NULL,
    space_id TEXT,
    object_id TEXT,
    strategy TEXT NOT NULL DEFAULT 'recent_n' CHECK (strategy IN ('recent_n', 'direct_truncate', 'summary_truncate', 'combined_truncate')),
    max_context_messages INTEGER NOT NULL CHECK (max_context_messages BETWEEN 0 AND 500),
    actual_context_messages INTEGER NOT NULL DEFAULT 0 CHECK (actual_context_messages >= 0),
    input_token_budget INTEGER CHECK (input_token_budget IS NULL OR input_token_budget >= 0),
    estimated_input_tokens INTEGER NOT NULL DEFAULT 0 CHECK (estimated_input_tokens >= 0),
    truncation_strategy TEXT NOT NULL DEFAULT 'recent_n',
    snapshot_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(snapshot_json)),
    snapshot_hash TEXT NOT NULL,
    plan_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(plan_json)),
    plan_hash TEXT NOT NULL,
    resolved_context_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(resolved_context_json)),
    resolved_context_hash TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('completed', 'failed')),
    error_code TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT,
    FOREIGN KEY(branch_id) REFERENCES conversation_branches(id) ON DELETE RESTRICT,
    FOREIGN KEY(trigger_message_id) REFERENCES messages(id) ON DELETE SET NULL,
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE RESTRICT,
    FOREIGN KEY(space_id) REFERENCES spaces(id) ON DELETE SET NULL
);

CREATE INDEX context_build_request_idx ON context_build_records(request_id);
CREATE INDEX context_build_conversation_idx ON context_build_records(conversation_id, branch_id, created_at);
CREATE INDEX context_build_model_idx ON context_build_records(model_instance_id, created_at);
CREATE INDEX context_build_status_idx ON context_build_records(status, created_at);
CREATE INDEX context_build_snapshot_idx ON context_build_records(snapshot_hash);

CREATE TABLE context_build_record_items (
    id TEXT PRIMARY KEY,
    context_build_record_id TEXT NOT NULL,
    item_type TEXT NOT NULL,
    source_type TEXT NOT NULL,
    source_id TEXT,
    source_version_id TEXT,
    role TEXT,
    author_type TEXT,
    author_model_instance_id TEXT,
    content_snapshot TEXT NOT NULL DEFAULT '',
    content_hash TEXT NOT NULL,
    token_estimate INTEGER NOT NULL DEFAULT 0 CHECK (token_estimate >= 0),
    priority INTEGER NOT NULL DEFAULT 100 CHECK (priority >= 0),
    included INTEGER NOT NULL CHECK (included IN (0, 1)),
    excluded_reason TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(context_build_record_id) REFERENCES context_build_records(id) ON DELETE RESTRICT
);

CREATE INDEX context_items_record_idx ON context_build_record_items(context_build_record_id, included, sort_order);
CREATE INDEX context_items_source_idx ON context_build_record_items(source_type, source_id);

CREATE TABLE context_source_status_records (
    id TEXT PRIMARY KEY,
    context_build_record_id TEXT NOT NULL,
    source_type TEXT NOT NULL,
    provider_name TEXT NOT NULL,
    requested INTEGER NOT NULL CHECK (requested IN (0, 1)),
    available INTEGER NOT NULL CHECK (available IN (0, 1)),
    implemented INTEGER NOT NULL CHECK (implemented IN (0, 1)),
    allowed INTEGER NOT NULL CHECK (allowed IN (0, 1)),
    status TEXT NOT NULL CHECK (status IN ('resolved', 'unavailable', 'not_implemented', 'permission_denied', 'skipped', 'failed')),
    reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(context_build_record_id) REFERENCES context_build_records(id) ON DELETE RESTRICT
);

CREATE INDEX context_source_status_record_idx ON context_source_status_records(context_build_record_id, source_type);
CREATE INDEX context_source_status_type_idx ON context_source_status_records(source_type, status);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS context_source_status_type_idx;
DROP INDEX IF EXISTS context_source_status_record_idx;
DROP TABLE IF EXISTS context_source_status_records;
DROP INDEX IF EXISTS context_items_source_idx;
DROP INDEX IF EXISTS context_items_record_idx;
DROP TABLE IF EXISTS context_build_record_items;
DROP INDEX IF EXISTS context_build_snapshot_idx;
DROP INDEX IF EXISTS context_build_status_idx;
DROP INDEX IF EXISTS context_build_model_idx;
DROP INDEX IF EXISTS context_build_conversation_idx;
DROP INDEX IF EXISTS context_build_request_idx;
DROP TABLE IF EXISTS context_build_records;
"""

MIGRATION = Migration(
    version="20260625_0008_m09_context_builder_records",
    name="M09 context builder immutable records",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
