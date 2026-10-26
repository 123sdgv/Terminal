"""V42 MEDIA-01 trusted Media Provider execution and context receipts."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = r"""
ALTER TABLE media_tasks
ADD COLUMN execution_mode TEXT NOT NULL DEFAULT 'legacy_untrusted'
CHECK (execution_mode IN ('legacy_untrusted', 'trusted_provider'));

ALTER TABLE media_tasks
ADD COLUMN provider_name TEXT NOT NULL DEFAULT 'manual';

ALTER TABLE media_tasks ADD COLUMN space_id TEXT REFERENCES spaces(id) ON DELETE SET NULL;
ALTER TABLE media_tasks ADD COLUMN turn_id TEXT;
ALTER TABLE media_tasks ADD COLUMN model_instance_id TEXT REFERENCES model_instances(id) ON DELETE SET NULL;
ALTER TABLE media_tasks ADD COLUMN capability_invocation_id TEXT REFERENCES capability_invocations(id) ON DELETE SET NULL;
ALTER TABLE media_tasks ADD COLUMN capability_context_result_id TEXT REFERENCES capability_context_results(id) ON DELETE SET NULL;
ALTER TABLE media_tasks ADD COLUMN provider_request_hash TEXT;
ALTER TABLE media_tasks ADD COLUMN provider_response_hash TEXT;
ALTER TABLE media_tasks ADD COLUMN provider_started_at TEXT;
ALTER TABLE media_tasks ADD COLUMN provider_finished_at TEXT;

CREATE UNIQUE INDEX media_tasks_capability_invocation_uidx
ON media_tasks(capability_invocation_id)
WHERE capability_invocation_id IS NOT NULL;

CREATE UNIQUE INDEX media_tasks_capability_result_uidx
ON media_tasks(capability_context_result_id)
WHERE capability_context_result_id IS NOT NULL;

CREATE INDEX media_tasks_execution_mode_idx
ON media_tasks(execution_mode, provider_name, status, updated_at DESC);

UPDATE capability_registry
SET lifecycle_state = 'available',
    metadata_json = json_set(
        metadata_json,
        '$.media01_trusted_provider_adapter', 1,
        '$.trusted_provider_names', json('["http_json_media"]'),
        '$.client_result_body_trusted', 0,
        '$.binary_stored_in_database', 0,
        '$.context_requires_explicit_grant', 1,
        '$.trusted_result_auto_granted', 0
    ),
    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
WHERE capability_key = 'media_assets';
"""

DOWNGRADE_SQL = r"""
UPDATE capability_registry
SET lifecycle_state = 'shell',
    metadata_json = json_remove(
        metadata_json,
        '$.media01_trusted_provider_adapter',
        '$.trusted_provider_names',
        '$.client_result_body_trusted',
        '$.binary_stored_in_database',
        '$.context_requires_explicit_grant',
        '$.trusted_result_auto_granted'
    ),
    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
WHERE capability_key = 'media_assets';

DROP INDEX IF EXISTS media_tasks_execution_mode_idx;
DROP INDEX IF EXISTS media_tasks_capability_result_uidx;
DROP INDEX IF EXISTS media_tasks_capability_invocation_uidx;
ALTER TABLE media_tasks DROP COLUMN provider_finished_at;
ALTER TABLE media_tasks DROP COLUMN provider_started_at;
ALTER TABLE media_tasks DROP COLUMN provider_response_hash;
ALTER TABLE media_tasks DROP COLUMN provider_request_hash;
ALTER TABLE media_tasks DROP COLUMN capability_context_result_id;
ALTER TABLE media_tasks DROP COLUMN capability_invocation_id;
ALTER TABLE media_tasks DROP COLUMN model_instance_id;
ALTER TABLE media_tasks DROP COLUMN turn_id;
ALTER TABLE media_tasks DROP COLUMN space_id;
ALTER TABLE media_tasks DROP COLUMN provider_name;
ALTER TABLE media_tasks DROP COLUMN execution_mode;
"""

MIGRATION = Migration(
    version="20260731_0037_v42_trusted_media_provider",
    name="V42 trusted Media Provider execution and context receipts",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
