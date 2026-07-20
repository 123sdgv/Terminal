"""M05 API Key references and Provider invocation gateway foundation."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
CREATE TABLE api_key_refs (
    id TEXT PRIMARY KEY,
    provider_name TEXT NOT NULL CHECK (length(trim(provider_name)) > 0),
    key_alias TEXT NOT NULL CHECK (length(trim(key_alias)) > 0),
    storage_ref TEXT NOT NULL CHECK (length(trim(storage_ref)) > 0),
    storage_backend TEXT NOT NULL DEFAULT 'local_file'
        CHECK (storage_backend IN ('local_file', 'environment', 'unavailable')),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    last_verified_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    CHECK (instr(lower(storage_ref), 'sk-') = 0),
    CHECK (instr(lower(storage_ref), 'bearer ') = 0)
);

CREATE UNIQUE INDEX api_key_refs_active_alias_idx
ON api_key_refs(provider_name, key_alias)
WHERE is_active = 1;

CREATE INDEX api_key_refs_provider_active_idx
ON api_key_refs(provider_name, is_active);

CREATE TABLE provider_invocation_records (
    id TEXT PRIMARY KEY,
    model_instance_id TEXT NOT NULL,
    provider_name TEXT NOT NULL,
    api_key_ref_id TEXT,
    upstream_model_id TEXT NOT NULL,
    request_kind TEXT NOT NULL CHECK (request_kind IN ('chat', 'list_models')),
    stream INTEGER NOT NULL DEFAULT 0 CHECK (stream IN (0, 1)),
    timeout_seconds REAL NOT NULL CHECK (timeout_seconds > 0),
    retry_count INTEGER NOT NULL DEFAULT 0 CHECK (retry_count >= 0),
    status TEXT NOT NULL CHECK (status IN ('success', 'failure', 'cancelled', 'timeout')),
    error_code TEXT,
    request_metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(request_metadata_json)),
    response_metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(response_metadata_json)),
    token_usage_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(token_usage_json)),
    started_at TEXT NOT NULL,
    completed_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE RESTRICT,
    FOREIGN KEY(api_key_ref_id) REFERENCES api_key_refs(id) ON DELETE SET NULL
);

CREATE INDEX provider_invocation_records_model_created_idx
ON provider_invocation_records(model_instance_id, started_at);

CREATE INDEX provider_invocation_records_status_idx
ON provider_invocation_records(status, error_code);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS provider_invocation_records_status_idx;
DROP INDEX IF EXISTS provider_invocation_records_model_created_idx;
DROP TABLE IF EXISTS provider_invocation_records;
DROP INDEX IF EXISTS api_key_refs_provider_active_idx;
DROP INDEX IF EXISTS api_key_refs_active_alias_idx;
DROP TABLE IF EXISTS api_key_refs;
"""

MIGRATION = Migration(
    version="20260625_0004_m05_provider_gateway_api_keys",
    name="M05 API Key references and Provider gateway",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
