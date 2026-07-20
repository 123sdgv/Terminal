"""M16 compression worker configs, task records, and safe downgrade audit data."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
PRAGMA writable_schema = ON;

UPDATE sqlite_schema
SET sql = replace(
    sql,
    '''document_summary'',
            ''search_compressor'',',
    '''document_summary'',
            ''chat_short_summary'',
            ''search_compressor'','
)
WHERE type = 'table'
  AND name = 'model_instances'
  AND sql NOT LIKE '%chat_short_summary%';

PRAGMA writable_schema = OFF;
PRAGMA schema_version = 1400;

CREATE TABLE local_compression_configs (
    id TEXT PRIMARY KEY,
    model_instance_id TEXT NOT NULL,
    config_key TEXT NOT NULL UNIQUE CHECK (length(trim(config_key)) > 0),
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    runtime_role TEXT NOT NULL CHECK (
        runtime_role IN (
            'search_compressor',
            'chat_short_summary',
            'title_generator',
            'tag_generator',
            'memory_candidate_generator',
            'system_organizer'
        )
    ),
    task_type TEXT NOT NULL CHECK (
        task_type IN (
            'search_result_compression',
            'chat_short_summary',
            'title_generation',
            'tag_generation',
            'memory_candidate_generation'
        )
    ),
    provider_name TEXT NOT NULL CHECK (length(trim(provider_name)) > 0),
    upstream_model_id TEXT NOT NULL CHECK (length(trim(upstream_model_id)) > 0),
    prompt_template TEXT NOT NULL DEFAULT '',
    output_schema_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(output_schema_json)),
    temperature REAL NOT NULL DEFAULT 0 CHECK (temperature >= 0),
    max_tokens INTEGER NOT NULL DEFAULT 600 CHECK (max_tokens > 0),
    timeout_seconds REAL NOT NULL DEFAULT 25 CHECK (timeout_seconds > 0),
    json_repair_limit INTEGER NOT NULL DEFAULT 1 CHECK (json_repair_limit = 1),
    fallback_strategy TEXT NOT NULL DEFAULT 'skip_compression' CHECK (
        fallback_strategy IN ('use_raw_results', 'switch_cheap_model', 'core_model_raw_compression_failed', 'skip_compression')
    ),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    disabled_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE RESTRICT
);

CREATE INDEX local_compression_configs_model_idx
ON local_compression_configs(model_instance_id, enabled, runtime_role);

CREATE TABLE compression_task_records (
    id TEXT PRIMARY KEY,
    config_id TEXT,
    model_instance_id TEXT NOT NULL,
    runtime_role TEXT NOT NULL,
    task_type TEXT NOT NULL,
    input_hash TEXT NOT NULL,
    input_token_estimate INTEGER NOT NULL DEFAULT 0 CHECK (input_token_estimate >= 0),
    output_token_estimate INTEGER NOT NULL DEFAULT 0 CHECK (output_token_estimate >= 0),
    saved_token_estimate INTEGER NOT NULL DEFAULT 0 CHECK (saved_token_estimate >= 0),
    source_refs_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(source_refs_json)),
    provider_invocation_record_id TEXT,
    status TEXT NOT NULL CHECK (status IN ('started', 'success', 'repaired', 'rejected', 'timeout', 'downgraded', 'skipped')),
    repair_attempts INTEGER NOT NULL DEFAULT 0 CHECK (repair_attempts BETWEEN 0 AND 1),
    downgraded INTEGER NOT NULL DEFAULT 0 CHECK (downgraded IN (0, 1)),
    downgrade_reason TEXT NOT NULL DEFAULT '',
    fallback_strategy TEXT NOT NULL DEFAULT 'skip_compression',
    output_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(output_json)),
    validation_report_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(validation_report_json)),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(config_id) REFERENCES local_compression_configs(id) ON DELETE SET NULL,
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE RESTRICT,
    FOREIGN KEY(provider_invocation_record_id) REFERENCES provider_invocation_records(id) ON DELETE SET NULL
);

CREATE INDEX compression_task_records_config_idx
ON compression_task_records(config_id, started_at);

CREATE INDEX compression_task_records_model_idx
ON compression_task_records(model_instance_id, task_type, started_at);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS compression_task_records_model_idx;
DROP INDEX IF EXISTS compression_task_records_config_idx;
DROP TABLE IF EXISTS compression_task_records;
DROP INDEX IF EXISTS local_compression_configs_model_idx;
DROP TABLE IF EXISTS local_compression_configs;
"""

MIGRATION = Migration(
    version="20260626_0014_m16_compression_workers",
    name="M16 compression workers and safe downgrade records",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
