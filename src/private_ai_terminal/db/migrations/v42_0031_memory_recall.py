"""V42 MEM-01 hybrid recall, debug, timeline and future-hook persistence."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = r'''
CREATE TABLE memory_recall_configs (
    id TEXT PRIMARY KEY,
    version_label TEXT NOT NULL UNIQUE,
    weights_json TEXT NOT NULL CHECK (json_valid(weights_json)),
    decay_rate REAL NOT NULL DEFAULT 0.02 CHECK (decay_rate >= 0),
    fading_threshold REAL NOT NULL DEFAULT 1.0,
    archive_threshold REAL NOT NULL DEFAULT 0.0,
    is_active INTEGER NOT NULL DEFAULT 0 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL,
    activated_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json))
);

CREATE UNIQUE INDEX memory_recall_configs_one_active_idx
ON memory_recall_configs(is_active) WHERE is_active = 1;

INSERT INTO memory_recall_configs(
    id, version_label, weights_json, decay_rate, fading_threshold,
    archive_threshold, is_active, created_at, activated_at, metadata_json
) VALUES (
    'memory-recall-config-v1',
    'mem-recall-v1',
    '{"semantic_score":0.35,"keyword_score":0.15,"emotion_score":0.10,"importance_score":0.15,"activation_score":0.10,"recency_score":0.10,"edge_score":0.05,"manual_boost":1.0}',
    0.02, 1.0, 0.0, 1,
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    '{"v42_stage":"MEM-01","formula":"weighted-v1","weights_are_versioned":true}'
);

CREATE TABLE memory_recall_runs (
    id TEXT PRIMARY KEY,
    request_id TEXT,
    context_build_record_id TEXT,
    model_instance_id TEXT NOT NULL,
    system_identity_type TEXT NOT NULL,
    core_ai_binding TEXT,
    runtime_role TEXT NOT NULL,
    space_id TEXT,
    object_id TEXT,
    memory_mode INTEGER NOT NULL CHECK (memory_mode >= 0 AND memory_mode <= 3),
    query_text TEXT NOT NULL DEFAULT '',
    query_hash TEXT NOT NULL,
    config_id TEXT NOT NULL,
    config_version TEXT NOT NULL,
    embedding_used INTEGER NOT NULL DEFAULT 0 CHECK (embedding_used IN (0, 1)),
    degraded INTEGER NOT NULL DEFAULT 0 CHECK (degraded IN (0, 1)),
    degradation_reasons_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(degradation_reasons_json)),
    candidate_count INTEGER NOT NULL DEFAULT 0,
    sent_count INTEGER NOT NULL DEFAULT 0,
    denied_counts_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(denied_counts_json)),
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(context_build_record_id) REFERENCES context_build_records(id) ON DELETE SET NULL,
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE RESTRICT,
    FOREIGN KEY(config_id) REFERENCES memory_recall_configs(id) ON DELETE RESTRICT
);

CREATE INDEX memory_recall_runs_context_idx
ON memory_recall_runs(context_build_record_id, created_at DESC);
CREATE INDEX memory_recall_runs_model_scope_idx
ON memory_recall_runs(model_instance_id, space_id, object_id, created_at DESC);

CREATE TABLE memory_recall_candidates (
    id TEXT PRIMARY KEY,
    recall_run_id TEXT NOT NULL,
    memory_card_id TEXT,
    memory_card_version INTEGER,
    source_layer TEXT NOT NULL,
    title_snapshot TEXT NOT NULL DEFAULT '',
    summary_snapshot TEXT NOT NULL DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(tags_json)),
    permission_result TEXT NOT NULL CHECK (permission_result IN ('allowed', 'denied')),
    recall_channels_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(recall_channels_json)),
    scoring_breakdown_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(scoring_breakdown_json)),
    final_score REAL NOT NULL DEFAULT 0,
    rank_number INTEGER,
    delivery_granularity TEXT NOT NULL DEFAULT 'summary',
    sent INTEGER NOT NULL DEFAULT 0 CHECK (sent IN (0, 1)),
    not_sent_reason TEXT NOT NULL DEFAULT '',
    source_snapshot_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(source_snapshot_json)),
    used_degradation_chain INTEGER NOT NULL DEFAULT 0 CHECK (used_degradation_chain IN (0, 1)),
    created_at TEXT NOT NULL,
    FOREIGN KEY(recall_run_id) REFERENCES memory_recall_runs(id) ON DELETE CASCADE,
    FOREIGN KEY(memory_card_id) REFERENCES memory_cards(id) ON DELETE SET NULL
);

CREATE INDEX memory_recall_candidates_run_rank_idx
ON memory_recall_candidates(recall_run_id, permission_result, sent DESC, rank_number ASC, final_score DESC);
CREATE INDEX memory_recall_candidates_memory_idx
ON memory_recall_candidates(memory_card_id, created_at DESC);

CREATE TABLE future_hooks (
    id TEXT PRIMARY KEY,
    owner_type TEXT NOT NULL CHECK (owner_type IN ('core_ai', 'space', 'object', 'project', 'conversation', 'global')),
    owner_id TEXT NOT NULL,
    core_ai_binding TEXT,
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    description TEXT NOT NULL DEFAULT '',
    trigger_type TEXT NOT NULL CHECK (trigger_type IN ('datetime', 'date', 'anniversary', 'deadline', 'periodic_review', 'unresolved_state', 'manual')),
    trigger_at TEXT,
    recurrence_rule TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'candidate' CHECK (status IN ('candidate', 'active', 'triggered_candidate', 'dismissed', 'completed', 'archived')),
    source_type TEXT,
    source_id TEXT,
    source_snapshot_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(source_snapshot_json)),
    last_candidate_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json))
);

CREATE INDEX future_hooks_owner_due_idx
ON future_hooks(owner_type, owner_id, status, trigger_at, updated_at DESC);
'''

DOWNGRADE_SQL = r'''
DROP INDEX IF EXISTS future_hooks_owner_due_idx;
DROP TABLE IF EXISTS future_hooks;
DROP INDEX IF EXISTS memory_recall_candidates_memory_idx;
DROP INDEX IF EXISTS memory_recall_candidates_run_rank_idx;
DROP TABLE IF EXISTS memory_recall_candidates;
DROP INDEX IF EXISTS memory_recall_runs_model_scope_idx;
DROP INDEX IF EXISTS memory_recall_runs_context_idx;
DROP TABLE IF EXISTS memory_recall_runs;
DROP INDEX IF EXISTS memory_recall_configs_one_active_idx;
DROP TABLE IF EXISTS memory_recall_configs;
'''

MIGRATION = Migration(
    version="20260731_0031_v42_memory_recall",
    name="V42 MEM-01 hybrid recall and memory debug",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
