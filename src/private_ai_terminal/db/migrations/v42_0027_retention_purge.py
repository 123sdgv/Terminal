"""V42 retention review, transactional Artifact purge, and copy independence."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
CREATE TABLE purge_transactions (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    retention_review_job_id TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'prepared' CHECK (
        status IN ('prepared', 'completed', 'failed', 'cancelled')
    ),
    review_snapshot_hash TEXT NOT NULL,
    artifact_count INTEGER NOT NULL DEFAULT 0 CHECK (artifact_count >= 0),
    total_size_bytes INTEGER NOT NULL DEFAULT 0 CHECK (total_size_bytes >= 0),
    purge_summary_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(purge_summary_json)),
    error_summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    approved_at TEXT,
    completed_at TEXT,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(retention_review_job_id) REFERENCES retention_review_jobs(id) ON DELETE RESTRICT,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT
);

CREATE UNIQUE INDEX purge_transactions_idempotency_idx
ON purge_transactions(idempotency_key);

CREATE INDEX purge_transactions_conversation_idx
ON purge_transactions(conversation_id, created_at DESC);

CREATE INDEX purge_transactions_review_idx
ON purge_transactions(retention_review_job_id, created_at DESC);

CREATE INDEX purge_transactions_status_idx
ON purge_transactions(status, created_at DESC);

CREATE TABLE purge_transaction_items (
    id TEXT PRIMARY KEY,
    purge_transaction_id TEXT NOT NULL,
    item_type TEXT NOT NULL CHECK (item_type IN ('artifact', 'artifact_version', 'file')),
    item_id TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('redact_content', 'mark_purged')),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (
        status IN ('pending', 'completed', 'failed', 'skipped')
    ),
    before_hash TEXT NOT NULL DEFAULT '',
    after_hash TEXT NOT NULL DEFAULT '',
    error_summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    completed_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(purge_transaction_id) REFERENCES purge_transactions(id) ON DELETE RESTRICT,
    UNIQUE(purge_transaction_id, item_type, item_id, action)
);

CREATE INDEX purge_transaction_items_transaction_idx
ON purge_transaction_items(purge_transaction_id, item_type, status, created_at);

UPDATE artifact_retention_state
SET review_after = (
    SELECT strftime('%Y-%m-%dT%H:%M:%fZ', datetime(a.created_at, '+180 days'))
    FROM conversation_artifacts a
    WHERE a.id = artifact_retention_state.artifact_id
)
WHERE review_after IS NULL;
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS purge_transaction_items_transaction_idx;
DROP TABLE IF EXISTS purge_transaction_items;
DROP INDEX IF EXISTS purge_transactions_status_idx;
DROP INDEX IF EXISTS purge_transactions_review_idx;
DROP INDEX IF EXISTS purge_transactions_conversation_idx;
DROP INDEX IF EXISTS purge_transactions_idempotency_idx;
DROP TABLE IF EXISTS purge_transactions;
"""

MIGRATION = Migration(
    version="20260728_0027_v42_retention_purge",
    name="V42 retention review and transactional Artifact purge",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
