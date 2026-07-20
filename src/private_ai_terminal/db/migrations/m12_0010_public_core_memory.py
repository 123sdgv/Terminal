"""M12 Public Core long-term memory chunks and embedding metadata."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
CREATE TABLE embedding_models (
    id TEXT PRIMARY KEY,
    model_key TEXT NOT NULL UNIQUE,
    provider_name TEXT NOT NULL,
    provider_base_url TEXT NOT NULL DEFAULT '',
    provider_model_id TEXT NOT NULL DEFAULT '',
    display_name TEXT NOT NULL,
    model_family TEXT NOT NULL,
    version_label TEXT NOT NULL,
    dimension INTEGER CHECK (dimension IS NULL OR dimension > 0),
    distance_metric TEXT NOT NULL DEFAULT 'cosine' CHECK (distance_metric IN ('cosine', 'dot', 'l2')),
    status TEXT NOT NULL DEFAULT 'configured' CHECK (status IN ('configured', 'ready', 'disabled', 'failed', 'unavailable')),
    is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json))
);

CREATE UNIQUE INDEX embedding_models_single_default_idx ON embedding_models(is_default) WHERE is_default = 1;
CREATE INDEX embedding_models_status_idx ON embedding_models(status, model_key);

CREATE TABLE public_memory_chunks (
    id TEXT PRIMARY KEY,
    memory_card_id TEXT NOT NULL,
    memory_card_version INTEGER NOT NULL CHECK (memory_card_version >= 1),
    chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),
    chunk_type TEXT NOT NULL CHECK (chunk_type IN ('title_summary', 'summary', 'content', 'source_note')),
    title_snapshot TEXT NOT NULL DEFAULT '',
    summary_snapshot TEXT NOT NULL DEFAULT '',
    content_snapshot TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    token_estimate INTEGER NOT NULL DEFAULT 0 CHECK (token_estimate >= 0),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived', 'stale')),
    source_snapshot_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(source_snapshot_json)),
    created_via_pending_change_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    archived_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    UNIQUE(memory_card_id, memory_card_version, chunk_index),
    FOREIGN KEY(memory_card_id) REFERENCES memory_cards(id) ON DELETE RESTRICT,
    FOREIGN KEY(created_via_pending_change_id) REFERENCES pending_changes(id) ON DELETE SET NULL
);

CREATE INDEX public_memory_chunks_card_idx ON public_memory_chunks(memory_card_id, status, chunk_index);
CREATE INDEX public_memory_chunks_hash_idx ON public_memory_chunks(content_hash);
CREATE INDEX public_memory_chunks_status_idx ON public_memory_chunks(status, chunk_type, updated_at DESC);

CREATE TABLE public_memory_embeddings (
    id TEXT PRIMARY KEY,
    chunk_id TEXT NOT NULL,
    memory_card_id TEXT NOT NULL,
    embedding_model_id TEXT NOT NULL,
    embedding_model_key TEXT NOT NULL,
    embedding_model_version TEXT NOT NULL,
    dimension INTEGER CHECK (dimension IS NULL OR dimension > 0),
    vector_json TEXT CHECK (vector_json IS NULL OR json_valid(vector_json)),
    vector_hash TEXT NOT NULL DEFAULT '',
    content_hash TEXT NOT NULL,
    score_norm TEXT NOT NULL DEFAULT 'cosine',
    status TEXT NOT NULL DEFAULT 'unavailable' CHECK (status IN ('ready', 'stale', 'failed', 'unavailable')),
    is_current INTEGER NOT NULL DEFAULT 1 CHECK (is_current IN (0, 1)),
    generated_at TEXT,
    error_code TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(chunk_id) REFERENCES public_memory_chunks(id) ON DELETE RESTRICT,
    FOREIGN KEY(memory_card_id) REFERENCES memory_cards(id) ON DELETE RESTRICT,
    FOREIGN KEY(embedding_model_id) REFERENCES embedding_models(id) ON DELETE RESTRICT
);

CREATE INDEX public_memory_embeddings_chunk_model_idx ON public_memory_embeddings(chunk_id, embedding_model_id, is_current);
CREATE INDEX public_memory_embeddings_card_model_idx ON public_memory_embeddings(memory_card_id, embedding_model_id, is_current);
CREATE INDEX public_memory_embeddings_status_idx ON public_memory_embeddings(status, embedding_model_key);

INSERT INTO embedding_models(
    id, model_key, provider_name, provider_base_url, provider_model_id, display_name,
    model_family, version_label, dimension, distance_metric, status, is_default,
    created_at, updated_at, metadata_json
)
VALUES (
    'embedding-model-bge-small-zh-v1-5',
    'bge-small-zh-v1.5',
    'ollama',
    'http://127.0.0.1:11434',
    'qllama/bge-small-zh-v1.5:latest',
    'BGE Small ZH v1.5',
    'bge',
    'v1.5',
    NULL,
    'cosine',
    'configured',
    1,
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    json('{"m12_default":true,"configured_for":"public_core_memory","ollama_list_name":"qllama/bge-small-zh-v1.5:latest","no_fake_vector_results":true}')
);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS public_memory_embeddings_status_idx;
DROP INDEX IF EXISTS public_memory_embeddings_card_model_idx;
DROP INDEX IF EXISTS public_memory_embeddings_chunk_model_idx;
DROP TABLE IF EXISTS public_memory_embeddings;
DROP INDEX IF EXISTS public_memory_chunks_status_idx;
DROP INDEX IF EXISTS public_memory_chunks_hash_idx;
DROP INDEX IF EXISTS public_memory_chunks_card_idx;
DROP TABLE IF EXISTS public_memory_chunks;
DROP INDEX IF EXISTS embedding_models_status_idx;
DROP INDEX IF EXISTS embedding_models_single_default_idx;
DROP TABLE IF EXISTS embedding_models;
"""

MIGRATION = Migration(
    version="20260626_0010_m12_public_core_memory",
    name="M12 Public Core long-term memory chunks and embedding metadata",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
