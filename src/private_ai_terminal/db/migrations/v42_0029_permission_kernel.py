"""V42 PERM-01 unified pending actions, scoped idempotency, and execution review."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = r"""
DROP INDEX IF EXISTS pending_changes_idempotency_unique_idx;

ALTER TABLE pending_changes ADD COLUMN idempotency_scope TEXT NOT NULL DEFAULT 'legacy-global';
ALTER TABLE pending_changes ADD COLUMN request_fingerprint TEXT NOT NULL DEFAULT '';
ALTER TABLE pending_changes ADD COLUMN item_mode TEXT NOT NULL DEFAULT 'single'
    CHECK (item_mode IN ('single', 'all', 'partial'));
ALTER TABLE pending_changes ADD COLUMN verification_status TEXT NOT NULL DEFAULT 'not_run'
    CHECK (verification_status IN ('not_run', 'passed', 'failed', 'partial'));
ALTER TABLE pending_changes ADD COLUMN verification_snapshot_json TEXT NOT NULL DEFAULT '{}'
    CHECK (json_valid(verification_snapshot_json));
ALTER TABLE pending_changes ADD COLUMN verification_snapshot_hash TEXT;
ALTER TABLE pending_changes ADD COLUMN reviewed_at TEXT;
ALTER TABLE pending_changes ADD COLUMN reviewed_by_actor_id TEXT;
ALTER TABLE pending_changes ADD COLUMN execution_attempts INTEGER NOT NULL DEFAULT 0
    CHECK (execution_attempts >= 0);
ALTER TABLE pending_changes ADD COLUMN state_version INTEGER NOT NULL DEFAULT 1
    CHECK (state_version > 0);

CREATE UNIQUE INDEX pending_changes_scoped_idempotency_unique_idx
ON pending_changes(idempotency_scope, idempotency_key)
WHERE idempotency_key IS NOT NULL AND idempotency_key != '';

CREATE TABLE pending_action_items (
    id TEXT PRIMARY KEY,
    pending_change_id TEXT NOT NULL,
    item_key TEXT NOT NULL,
    item_index INTEGER NOT NULL CHECK (item_index >= 0),
    action_type TEXT NOT NULL,
    target_type TEXT NOT NULL,
    target_id TEXT,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (
        status IN ('pending', 'approved', 'rejected', 'applying', 'applied', 'failed', 'skipped')
    ),
    is_required INTEGER NOT NULL DEFAULT 0 CHECK (is_required IN (0, 1)),
    before_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(before_json)),
    proposed_after_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(proposed_after_json)),
    apply_payload_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(apply_payload_json)),
    apply_result_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(apply_result_json)),
    error_code TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    applied_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(pending_change_id) REFERENCES pending_changes(id) ON DELETE CASCADE,
    UNIQUE(pending_change_id, item_key),
    UNIQUE(pending_change_id, item_index)
);

CREATE INDEX pending_action_items_parent_status_idx
ON pending_action_items(pending_change_id, status, item_index);
CREATE INDEX pending_action_items_target_idx
ON pending_action_items(target_type, target_id);

CREATE TABLE permission_confirmation_items (
    id TEXT PRIMARY KEY,
    confirmation_id TEXT NOT NULL,
    pending_change_id TEXT NOT NULL,
    pending_action_item_id TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('approve', 'reject')),
    reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY(confirmation_id) REFERENCES permission_confirmations(id) ON DELETE CASCADE,
    FOREIGN KEY(pending_change_id) REFERENCES pending_changes(id) ON DELETE CASCADE,
    FOREIGN KEY(pending_action_item_id) REFERENCES pending_action_items(id) ON DELETE CASCADE,
    UNIQUE(confirmation_id, pending_action_item_id)
);

CREATE INDEX permission_confirmation_items_parent_idx
ON permission_confirmation_items(pending_change_id, confirmation_id);

CREATE TABLE pending_execution_reviews (
    id TEXT PRIMARY KEY,
    pending_change_id TEXT NOT NULL,
    review_version INTEGER NOT NULL CHECK (review_version > 0),
    status TEXT NOT NULL CHECK (status IN ('passed', 'failed', 'partial')),
    expected_item_count INTEGER NOT NULL CHECK (expected_item_count >= 0),
    approved_item_count INTEGER NOT NULL CHECK (approved_item_count >= 0),
    rejected_item_count INTEGER NOT NULL CHECK (rejected_item_count >= 0),
    applied_item_count INTEGER NOT NULL CHECK (applied_item_count >= 0),
    failed_item_count INTEGER NOT NULL CHECK (failed_item_count >= 0),
    skipped_item_count INTEGER NOT NULL CHECK (skipped_item_count >= 0),
    result_snapshot_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(result_snapshot_json)),
    result_snapshot_hash TEXT NOT NULL,
    reviewed_by_actor_type TEXT NOT NULL DEFAULT 'system',
    reviewed_by_actor_id TEXT,
    reviewed_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(pending_change_id) REFERENCES pending_changes(id) ON DELETE CASCADE,
    UNIQUE(pending_change_id, review_version)
);

CREATE INDEX pending_execution_reviews_parent_idx
ON pending_execution_reviews(pending_change_id, reviewed_at);

CREATE TABLE write_command_receipts (
    id TEXT PRIMARY KEY,
    idempotency_scope TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    request_fingerprint TEXT NOT NULL,
    operation TEXT NOT NULL,
    pending_change_id TEXT,
    status TEXT NOT NULL CHECK (status IN ('proposed', 'approved', 'applying', 'applied', 'rejected', 'failed', 'expired')),
    response_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(response_json)),
    response_hash TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(pending_change_id) REFERENCES pending_changes(id) ON DELETE SET NULL,
    UNIQUE(idempotency_scope, idempotency_key)
);

CREATE INDEX write_command_receipts_pending_idx
ON write_command_receipts(pending_change_id, status);

CREATE TABLE pending_external_executions (
    id TEXT PRIMARY KEY,
    pending_change_id TEXT NOT NULL UNIQUE,
    operation TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'prepared' CHECK (
        status IN ('prepared', 'executing', 'succeeded', 'failed')
    ),
    request_payload_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(request_payload_json)),
    request_payload_hash TEXT NOT NULL,
    result_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(result_json)),
    result_hash TEXT,
    error_code TEXT,
    error_message TEXT,
    execution_attempts INTEGER NOT NULL DEFAULT 0 CHECK (execution_attempts >= 0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(pending_change_id) REFERENCES pending_changes(id) ON DELETE CASCADE
);

CREATE INDEX pending_external_executions_status_idx
ON pending_external_executions(status, updated_at);
"""

DOWNGRADE_SQL = r"""
DROP INDEX IF EXISTS pending_external_executions_status_idx;
DROP TABLE IF EXISTS pending_external_executions;
DROP INDEX IF EXISTS write_command_receipts_pending_idx;
DROP TABLE IF EXISTS write_command_receipts;
DROP INDEX IF EXISTS pending_execution_reviews_parent_idx;
DROP TABLE IF EXISTS pending_execution_reviews;
DROP INDEX IF EXISTS permission_confirmation_items_parent_idx;
DROP TABLE IF EXISTS permission_confirmation_items;
DROP INDEX IF EXISTS pending_action_items_target_idx;
DROP INDEX IF EXISTS pending_action_items_parent_status_idx;
DROP TABLE IF EXISTS pending_action_items;
DROP INDEX IF EXISTS pending_changes_scoped_idempotency_unique_idx;

ALTER TABLE pending_changes DROP COLUMN state_version;
ALTER TABLE pending_changes DROP COLUMN execution_attempts;
ALTER TABLE pending_changes DROP COLUMN reviewed_by_actor_id;
ALTER TABLE pending_changes DROP COLUMN reviewed_at;
ALTER TABLE pending_changes DROP COLUMN verification_snapshot_hash;
ALTER TABLE pending_changes DROP COLUMN verification_snapshot_json;
ALTER TABLE pending_changes DROP COLUMN verification_status;
ALTER TABLE pending_changes DROP COLUMN item_mode;
ALTER TABLE pending_changes DROP COLUMN request_fingerprint;
ALTER TABLE pending_changes DROP COLUMN idempotency_scope;

CREATE UNIQUE INDEX pending_changes_idempotency_unique_idx
ON pending_changes(idempotency_key)
WHERE idempotency_key IS NOT NULL AND idempotency_key != '';
"""

MIGRATION = Migration(
    version="20260730_0029_v42_permission_kernel",
    name="V42 unified permission kernel pending actions and execution review",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
