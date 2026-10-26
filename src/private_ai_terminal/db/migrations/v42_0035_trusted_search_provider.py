"""V42 SEARCH-01 trusted Search Provider execution and receipt links."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = r"""
ALTER TABLE search_runs
ADD COLUMN execution_mode TEXT NOT NULL DEFAULT 'legacy_untrusted'
CHECK (execution_mode IN ('legacy_untrusted', 'trusted_provider'));

ALTER TABLE search_runs
ADD COLUMN provider_name TEXT NOT NULL DEFAULT 'manual';

ALTER TABLE search_runs
ADD COLUMN capability_invocation_id TEXT
REFERENCES capability_invocations(id) ON DELETE SET NULL;

ALTER TABLE search_runs
ADD COLUMN capability_context_result_id TEXT
REFERENCES capability_context_results(id) ON DELETE SET NULL;

ALTER TABLE search_runs
ADD COLUMN provider_request_hash TEXT;

ALTER TABLE search_runs
ADD COLUMN provider_response_hash TEXT;

ALTER TABLE search_runs
ADD COLUMN provider_started_at TEXT;

ALTER TABLE search_runs
ADD COLUMN provider_finished_at TEXT;

CREATE UNIQUE INDEX search_runs_capability_invocation_uidx
ON search_runs(capability_invocation_id)
WHERE capability_invocation_id IS NOT NULL;

CREATE UNIQUE INDEX search_runs_capability_result_uidx
ON search_runs(capability_context_result_id)
WHERE capability_context_result_id IS NOT NULL;

CREATE INDEX search_runs_execution_mode_idx
ON search_runs(execution_mode, provider_name, updated_at DESC);

UPDATE capability_registry
SET lifecycle_state = 'available',
    metadata_json = json_set(
        metadata_json,
        '$.search01_trusted_provider_adapter', 1,
        '$.trusted_provider_names', json('["brave_web"]'),
        '$.client_raw_results_trusted', 0,
        '$.context_requires_explicit_grant', 1
    ),
    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
WHERE capability_key = 'web_search';
"""

DOWNGRADE_SQL = r"""
UPDATE capability_registry
SET lifecycle_state = 'shell',
    metadata_json = json_remove(
        metadata_json,
        '$.search01_trusted_provider_adapter',
        '$.trusted_provider_names',
        '$.client_raw_results_trusted',
        '$.context_requires_explicit_grant'
    ),
    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
WHERE capability_key = 'web_search';

DROP INDEX IF EXISTS search_runs_execution_mode_idx;
DROP INDEX IF EXISTS search_runs_capability_result_uidx;
DROP INDEX IF EXISTS search_runs_capability_invocation_uidx;
ALTER TABLE search_runs DROP COLUMN provider_finished_at;
ALTER TABLE search_runs DROP COLUMN provider_started_at;
ALTER TABLE search_runs DROP COLUMN provider_response_hash;
ALTER TABLE search_runs DROP COLUMN provider_request_hash;
ALTER TABLE search_runs DROP COLUMN capability_context_result_id;
ALTER TABLE search_runs DROP COLUMN capability_invocation_id;
ALTER TABLE search_runs DROP COLUMN provider_name;
ALTER TABLE search_runs DROP COLUMN execution_mode;
"""

MIGRATION = Migration(
    version="20260731_0035_v42_trusted_search_provider",
    name="V42 trusted Search Provider execution and receipt links",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
