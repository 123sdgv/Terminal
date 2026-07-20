"""M07 audit logs, policy decisions, permission confirmations, and pending changes."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
ALTER TABLE logs ADD COLUMN event_name TEXT NOT NULL DEFAULT '';
ALTER TABLE logs ADD COLUMN privacy_level TEXT NOT NULL DEFAULT 'redacted_snapshot'
    CHECK (privacy_level IN ('full_snapshot', 'redacted_snapshot', 'index_only'));
ALTER TABLE logs ADD COLUMN decision TEXT NOT NULL DEFAULT 'not_applicable'
    CHECK (decision IN ('allow', 'confirm', 'deny', 'not_applicable'));
ALTER TABLE logs ADD COLUMN error_code TEXT;
ALTER TABLE logs ADD COLUMN object_id TEXT;
ALTER TABLE logs ADD COLUMN idempotency_key TEXT;
ALTER TABLE logs ADD COLUMN snapshot_hash TEXT;

CREATE INDEX logs_scope_created_idx ON logs(scope_space_id, created_at);
CREATE INDEX logs_related_space_created_idx ON logs(related_space_id, created_at);
CREATE INDEX logs_action_created_idx ON logs(action_type, created_at);
CREATE INDEX logs_status_created_idx ON logs(status, created_at);
CREATE INDEX logs_privacy_created_idx ON logs(privacy_level, created_at);
CREATE INDEX logs_event_created_idx ON logs(event_name, created_at);
CREATE INDEX logs_idempotency_idx ON logs(idempotency_key);

CREATE TABLE policy_decisions (
    id TEXT PRIMARY KEY,
    request_id TEXT,
    actor_type TEXT NOT NULL DEFAULT 'system',
    actor_id TEXT,
    model_instance_id TEXT,
    system_identity_type TEXT,
    core_ai_binding TEXT,
    runtime_role TEXT,
    resource_type TEXT NOT NULL,
    resource_id TEXT,
    operation TEXT NOT NULL,
    scope_space_id TEXT,
    risk_level TEXT NOT NULL CHECK (risk_level IN ('green', 'yellow', 'red')),
    decision TEXT NOT NULL CHECK (decision IN ('allow', 'confirm', 'deny')),
    reason TEXT NOT NULL DEFAULT '',
    requires_confirmation INTEGER NOT NULL DEFAULT 0 CHECK (requires_confirmation IN (0, 1)),
    is_red_zone INTEGER NOT NULL DEFAULT 0 CHECK (is_red_zone IN (0, 1)),
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL,
    FOREIGN KEY(scope_space_id) REFERENCES spaces(id) ON DELETE SET NULL
);

CREATE INDEX policy_decisions_request_idx ON policy_decisions(request_id);
CREATE INDEX policy_decisions_actor_created_idx ON policy_decisions(actor_type, actor_id, created_at);
CREATE INDEX policy_decisions_resource_idx ON policy_decisions(resource_type, resource_id);
CREATE INDEX policy_decisions_decision_created_idx ON policy_decisions(decision, created_at);
CREATE INDEX policy_decisions_scope_created_idx ON policy_decisions(scope_space_id, created_at);

CREATE TABLE permission_confirmations (
    id TEXT PRIMARY KEY,
    request_id TEXT,
    pending_change_id TEXT,
    policy_decision_id TEXT,
    actor_type TEXT NOT NULL DEFAULT 'user',
    actor_id TEXT,
    confirmation_kind TEXT NOT NULL DEFAULT 'explicit',
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'used', 'expired', 'revoked')),
    confirmed_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(policy_decision_id) REFERENCES policy_decisions(id) ON DELETE SET NULL
);

CREATE INDEX permission_confirmations_pending_idx ON permission_confirmations(pending_change_id, status);
CREATE INDEX permission_confirmations_policy_idx ON permission_confirmations(policy_decision_id, status);
CREATE INDEX permission_confirmations_expires_idx ON permission_confirmations(expires_at, status);

CREATE TABLE pending_changes (
    id TEXT PRIMARY KEY,
    change_type TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN ('proposed', 'awaiting_confirmation', 'approved', 'applying', 'applied', 'rejected', 'expired', 'failed')
    ),
    risk_level TEXT NOT NULL CHECK (risk_level IN ('green', 'yellow', 'red')),
    scope_space_id TEXT,
    target_type TEXT NOT NULL,
    target_id TEXT,
    proposed_by_actor_type TEXT NOT NULL DEFAULT 'system',
    proposed_by_actor_id TEXT,
    policy_decision_id TEXT,
    confirmation_id TEXT,
    idempotency_key TEXT,
    expires_at TEXT,
    approved_at TEXT,
    applied_at TEXT,
    rejected_at TEXT,
    failed_at TEXT,
    before_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(before_json)),
    proposed_after_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(proposed_after_json)),
    apply_payload_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(apply_payload_json)),
    apply_result_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(apply_result_json)),
    error_code TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(scope_space_id) REFERENCES spaces(id) ON DELETE SET NULL,
    FOREIGN KEY(policy_decision_id) REFERENCES policy_decisions(id) ON DELETE SET NULL,
    FOREIGN KEY(confirmation_id) REFERENCES permission_confirmations(id) ON DELETE SET NULL
);

CREATE UNIQUE INDEX pending_changes_idempotency_unique_idx
ON pending_changes(idempotency_key)
WHERE idempotency_key IS NOT NULL AND idempotency_key != '';

CREATE INDEX pending_changes_status_created_idx ON pending_changes(status, created_at);
CREATE INDEX pending_changes_scope_status_idx ON pending_changes(scope_space_id, status, created_at);
CREATE INDEX pending_changes_target_idx ON pending_changes(target_type, target_id);
CREATE INDEX pending_changes_policy_idx ON pending_changes(policy_decision_id);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS pending_changes_policy_idx;
DROP INDEX IF EXISTS pending_changes_target_idx;
DROP INDEX IF EXISTS pending_changes_scope_status_idx;
DROP INDEX IF EXISTS pending_changes_status_created_idx;
DROP INDEX IF EXISTS pending_changes_idempotency_unique_idx;
DROP TABLE IF EXISTS pending_changes;
DROP INDEX IF EXISTS permission_confirmations_expires_idx;
DROP INDEX IF EXISTS permission_confirmations_policy_idx;
DROP INDEX IF EXISTS permission_confirmations_pending_idx;
DROP TABLE IF EXISTS permission_confirmations;
DROP INDEX IF EXISTS policy_decisions_scope_created_idx;
DROP INDEX IF EXISTS policy_decisions_decision_created_idx;
DROP INDEX IF EXISTS policy_decisions_resource_idx;
DROP INDEX IF EXISTS policy_decisions_actor_created_idx;
DROP INDEX IF EXISTS policy_decisions_request_idx;
DROP TABLE IF EXISTS policy_decisions;
DROP INDEX IF EXISTS logs_idempotency_idx;
DROP INDEX IF EXISTS logs_event_created_idx;
DROP INDEX IF EXISTS logs_privacy_created_idx;
DROP INDEX IF EXISTS logs_status_created_idx;
DROP INDEX IF EXISTS logs_action_created_idx;
DROP INDEX IF EXISTS logs_related_space_created_idx;
DROP INDEX IF EXISTS logs_scope_created_idx;
"""

MIGRATION = Migration(
    version="20260625_0006_m07_audit_policy_pending_changes",
    name="M07 audit logs policy decisions and pending changes",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
