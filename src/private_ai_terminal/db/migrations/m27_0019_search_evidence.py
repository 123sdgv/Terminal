"""M27 search configuration, runs, and evidence packs."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
CREATE TABLE search_tool_configs (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    provider_name TEXT NOT NULL DEFAULT 'manual',
    api_base_url TEXT NOT NULL DEFAULT '',
    api_key_ref TEXT,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    auto_allow_in_project INTEGER NOT NULL DEFAULT 0 CHECK (auto_allow_in_project IN (0, 1)),
    default_result_limit INTEGER NOT NULL DEFAULT 5 CHECK (default_result_limit >= 1 AND default_result_limit <= 20),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY(api_key_ref) REFERENCES api_key_refs(id) ON DELETE SET NULL
);

CREATE INDEX search_tool_configs_scope_idx
ON search_tool_configs(project_id, enabled, provider_name);

CREATE TABLE search_runs (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    conversation_id TEXT,
    provider_config_id TEXT,
    query_text TEXT NOT NULL CHECK (length(trim(query_text)) > 0),
    requested_by TEXT NOT NULL DEFAULT 'user',
    status TEXT NOT NULL DEFAULT 'pending_confirmation' CHECK (status IN ('pending_confirmation', 'succeeded', 'failed', 'rejected')),
    requires_confirmation INTEGER NOT NULL DEFAULT 1 CHECK (requires_confirmation IN (0, 1)),
    confirmed_by_user INTEGER NOT NULL DEFAULT 0 CHECK (confirmed_by_user IN (0, 1)),
    raw_results_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(raw_results_json)),
    evidence_pack_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(evidence_pack_json)),
    summary_text TEXT NOT NULL DEFAULT '',
    conflicts_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(conflicts_json)),
    missing_info_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(missing_info_json)),
    source_count INTEGER NOT NULL DEFAULT 0 CHECK (source_count >= 0),
    confirmed_at TEXT,
    finished_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    CHECK (project_id IS NOT NULL OR conversation_id IS NOT NULL),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
    FOREIGN KEY(provider_config_id) REFERENCES search_tool_configs(id) ON DELETE SET NULL
);

CREATE INDEX search_runs_owner_status_idx
ON search_runs(project_id, conversation_id, status, updated_at DESC);

CREATE TABLE search_evidence_items (
    id TEXT PRIMARY KEY,
    search_run_id TEXT NOT NULL,
    rank INTEGER NOT NULL DEFAULT 1 CHECK (rank >= 1),
    title TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    source_name TEXT NOT NULL DEFAULT '',
    snippet TEXT NOT NULL DEFAULT '',
    published_at TEXT,
    credibility_label TEXT NOT NULL DEFAULT 'unverified',
    used_in_answer INTEGER NOT NULL DEFAULT 1 CHECK (used_in_answer IN (0, 1)),
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(search_run_id) REFERENCES search_runs(id) ON DELETE CASCADE
);

CREATE INDEX search_evidence_items_run_idx
ON search_evidence_items(search_run_id, rank, id);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS search_evidence_items_run_idx;
DROP TABLE IF EXISTS search_evidence_items;
DROP INDEX IF EXISTS search_runs_owner_status_idx;
DROP TABLE IF EXISTS search_runs;
DROP INDEX IF EXISTS search_tool_configs_scope_idx;
DROP TABLE IF EXISTS search_tool_configs;
"""

MIGRATION = Migration(
    version="20260629_0019_m27_search_evidence",
    name="M27 search configuration runs and evidence packs",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
