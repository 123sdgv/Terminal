"""M30 minimal v3.11 alive memory primitives."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
ALTER TABLE memory_cards ADD COLUMN signal_importance INTEGER NOT NULL DEFAULT 3;
ALTER TABLE memory_cards ADD COLUMN signal_valence REAL;
ALTER TABLE memory_cards ADD COLUMN signal_arousal REAL;
ALTER TABLE memory_cards ADD COLUMN signal_emotion_tags_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(signal_emotion_tags_json));
ALTER TABLE memory_cards ADD COLUMN activation_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE memory_cards ADD COLUMN last_activated_at TEXT;
ALTER TABLE memory_cards ADD COLUMN decay_score REAL;
ALTER TABLE memory_cards ADD COLUMN memory_life_state TEXT NOT NULL DEFAULT 'active';
ALTER TABLE memory_cards ADD COLUMN protected_flag INTEGER NOT NULL DEFAULT 0 CHECK (protected_flag IN (0, 1));
ALTER TABLE memory_cards ADD COLUMN dont_surface INTEGER NOT NULL DEFAULT 0 CHECK (dont_surface IN (0, 1));
ALTER TABLE memory_cards ADD COLUMN anchor_flag INTEGER NOT NULL DEFAULT 0 CHECK (anchor_flag IN (0, 1));
ALTER TABLE memory_cards ADD COLUMN why_remembered TEXT NOT NULL DEFAULT '';
ALTER TABLE memory_cards ADD COLUMN derived_from_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(derived_from_json));

CREATE INDEX memory_cards_alive_signal_idx
ON memory_cards(memory_life_state, dont_surface, anchor_flag, signal_importance DESC, updated_at DESC);

CREATE TABLE memory_edges (
    id TEXT PRIMARY KEY,
    source_memory_id TEXT NOT NULL,
    target_memory_id TEXT NOT NULL,
    edge_type TEXT NOT NULL CHECK (edge_type IN ('semantic', 'emotional', 'temporal', 'manual', 'same_source', 'contradiction', 'derived_from', 'reference_bridge')),
    weight REAL NOT NULL DEFAULT 1.0 CHECK (weight >= 0),
    source_layer TEXT NOT NULL,
    target_layer TEXT NOT NULL,
    created_by TEXT NOT NULL DEFAULT 'system',
    created_reason TEXT NOT NULL DEFAULT '',
    last_reinforced_at TEXT,
    reinforcement_count INTEGER NOT NULL DEFAULT 0 CHECK (reinforcement_count >= 0),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(source_memory_id) REFERENCES memory_cards(id) ON DELETE CASCADE,
    FOREIGN KEY(target_memory_id) REFERENCES memory_cards(id) ON DELETE CASCADE,
    CHECK (source_memory_id != target_memory_id)
);

CREATE INDEX memory_edges_source_idx
ON memory_edges(source_memory_id, is_active, weight DESC, updated_at DESC);
CREATE INDEX memory_edges_target_idx
ON memory_edges(target_memory_id, is_active, weight DESC, updated_at DESC);

CREATE TABLE memory_activation_logs (
    id TEXT PRIMARY KEY,
    memory_id TEXT NOT NULL,
    conversation_id TEXT,
    message_id TEXT,
    context_build_record_id TEXT,
    model_instance_id TEXT,
    core_ai_binding TEXT,
    space_id TEXT,
    object_id TEXT,
    activation_type TEXT NOT NULL CHECK (activation_type IN ('sent_to_context', 'shown_as_candidate', 'user_expanded', 'manual_selected', 'associated_on_write', 'digest_source', 'future_hook_triggered')),
    sent_granularity TEXT NOT NULL DEFAULT 'summary' CHECK (sent_granularity IN ('title', 'summary', 'excerpt', 'full_summary', 'full')),
    recall_reason_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(recall_reason_json)),
    created_at TEXT NOT NULL,
    FOREIGN KEY(memory_id) REFERENCES memory_cards(id) ON DELETE CASCADE,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE SET NULL,
    FOREIGN KEY(message_id) REFERENCES messages(id) ON DELETE SET NULL,
    FOREIGN KEY(context_build_record_id) REFERENCES context_build_records(id) ON DELETE SET NULL,
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL
);

CREATE INDEX memory_activation_logs_memory_idx
ON memory_activation_logs(memory_id, created_at DESC);
CREATE INDEX memory_activation_logs_context_idx
ON memory_activation_logs(context_build_record_id, activation_type);

CREATE TABLE state_digests (
    id TEXT PRIMARY KEY,
    digest_type TEXT NOT NULL CHECK (digest_type IN ('core_ai_state', 'space_state', 'object_state', 'timeline_daily', 'timeline_weekly', 'timeline_monthly', 'project_phase')),
    owner_type TEXT NOT NULL CHECK (owner_type IN ('core_ai', 'space', 'object', 'project', 'conversation', 'global')),
    owner_id TEXT NOT NULL,
    core_ai_binding TEXT,
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    content_text TEXT NOT NULL CHECK (length(trim(content_text)) > 0),
    source_snapshot_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(source_snapshot_json)),
    generated_by_model_instance_id TEXT,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'stale', 'archived', 'superseded', 'candidate')),
    stale_after TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(generated_by_model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL
);

CREATE INDEX state_digests_owner_idx
ON state_digests(owner_type, owner_id, status, updated_at DESC);
CREATE INDEX state_digests_core_idx
ON state_digests(core_ai_binding, digest_type, status, updated_at DESC);

CREATE TABLE corridor_notes (
    id TEXT PRIMARY KEY,
    core_ai_binding TEXT NOT NULL CHECK (core_ai_binding IN ('gemini', 'gpt', 'claude', 'grok')),
    source_conversation_id TEXT,
    source_message_id TEXT,
    note_text TEXT NOT NULL CHECK (length(trim(note_text)) > 0),
    note_type TEXT NOT NULL DEFAULT 'handoff' CHECK (note_type IN ('handoff', 'reminder', 'state', 'debug', 'anchor')),
    importance INTEGER NOT NULL DEFAULT 3 CHECK (importance >= 0 AND importance <= 10),
    valence REAL,
    arousal REAL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived')),
    created_at TEXT NOT NULL,
    archived_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(source_conversation_id) REFERENCES conversations(id) ON DELETE SET NULL,
    FOREIGN KEY(source_message_id) REFERENCES messages(id) ON DELETE SET NULL
);

CREATE INDEX corridor_notes_core_idx
ON corridor_notes(core_ai_binding, status, importance DESC, created_at DESC);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS corridor_notes_core_idx;
DROP TABLE IF EXISTS corridor_notes;
DROP INDEX IF EXISTS state_digests_core_idx;
DROP INDEX IF EXISTS state_digests_owner_idx;
DROP TABLE IF EXISTS state_digests;
DROP INDEX IF EXISTS memory_activation_logs_context_idx;
DROP INDEX IF EXISTS memory_activation_logs_memory_idx;
DROP TABLE IF EXISTS memory_activation_logs;
DROP INDEX IF EXISTS memory_edges_target_idx;
DROP INDEX IF EXISTS memory_edges_source_idx;
DROP TABLE IF EXISTS memory_edges;
DROP INDEX IF EXISTS memory_cards_alive_signal_idx;
"""

MIGRATION = Migration(
    version="20260629_0021_m30_alive_memory",
    name="M30 minimal alive memory primitives",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
