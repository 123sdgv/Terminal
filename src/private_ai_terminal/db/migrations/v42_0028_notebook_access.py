"""V42 NB-01 controlled private Notebook access."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
CREATE TABLE notebook_access_requests (
    id TEXT PRIMARY KEY,
    requester_actor_type TEXT NOT NULL CHECK (requester_actor_type = 'user'),
    requester_actor_id TEXT NOT NULL,
    requester_session_id_hash TEXT NOT NULL,
    request_space_id TEXT NOT NULL,
    request_conversation_id TEXT,
    request_message_id TEXT,
    target_core_ai_binding TEXT NOT NULL CHECK (target_core_ai_binding IN ('gemini', 'gpt', 'claude', 'grok')),
    target_notebook_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN (
        'requested', 'refused', 'code_issued', 'verified', 'expired', 'locked', 'consumed', 'cancelled'
    )),
    decision_model_instance_id TEXT,
    decision_invocation_id TEXT,
    decision_message_version_id TEXT,
    decision_reason_code TEXT,
    policy_version TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    requested_at TEXT NOT NULL,
    decided_at TEXT,
    expires_at TEXT,
    cancelled_at TEXT,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(target_notebook_id) REFERENCES private_notebooks(id) ON DELETE RESTRICT,
    FOREIGN KEY(decision_model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL
);

CREATE UNIQUE INDEX notebook_access_requests_idempotency_idx
ON notebook_access_requests(requester_session_id_hash, idempotency_key);
CREATE INDEX notebook_access_requests_status_idx
ON notebook_access_requests(status, requested_at);
CREATE INDEX notebook_access_requests_target_idx
ON notebook_access_requests(target_core_ai_binding, target_notebook_id, status);
CREATE UNIQUE INDEX notebook_access_requests_one_active_idx
ON notebook_access_requests(requester_session_id_hash, target_core_ai_binding)
WHERE status IN ('requested', 'code_issued');

CREATE TABLE notebook_access_grants (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    target_notebook_id TEXT NOT NULL,
    target_core_ai_binding TEXT NOT NULL CHECK (target_core_ai_binding IN ('gemini', 'gpt', 'claude', 'grok')),
    requester_session_id_hash TEXT NOT NULL,
    code_hash TEXT NOT NULL,
    code_salt TEXT NOT NULL,
    hash_algorithm TEXT NOT NULL,
    secret_version TEXT NOT NULL,
    policy_version TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    max_attempts INTEGER NOT NULL CHECK (max_attempts > 0),
    failed_attempts INTEGER NOT NULL DEFAULT 0 CHECK (failed_attempts >= 0),
    single_use INTEGER NOT NULL DEFAULT 1 CHECK (single_use IN (0, 1)),
    verified_at TEXT,
    consumed_at TEXT,
    status TEXT NOT NULL CHECK (status IN ('active', 'expired', 'locked', 'consumed', 'revoked')),
    grant_version INTEGER NOT NULL DEFAULT 1 CHECK (grant_version > 0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(request_id) REFERENCES notebook_access_requests(id) ON DELETE CASCADE,
    FOREIGN KEY(target_notebook_id) REFERENCES private_notebooks(id) ON DELETE RESTRICT
);

CREATE INDEX notebook_access_grants_status_expiry_idx
ON notebook_access_grants(status, expires_at);

CREATE TABLE notebook_read_sessions (
    id TEXT PRIMARY KEY,
    grant_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    requester_session_id_hash TEXT NOT NULL,
    target_notebook_id TEXT NOT NULL,
    target_core_ai_binding TEXT NOT NULL CHECK (target_core_ai_binding IN ('gemini', 'gpt', 'claude', 'grok')),
    expires_at TEXT NOT NULL,
    last_used_at TEXT,
    revoked_at TEXT,
    status TEXT NOT NULL CHECK (status IN ('active', 'expired', 'revoked')),
    policy_version TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(grant_id) REFERENCES notebook_access_grants(id) ON DELETE CASCADE,
    FOREIGN KEY(request_id) REFERENCES notebook_access_requests(id) ON DELETE CASCADE,
    FOREIGN KEY(target_notebook_id) REFERENCES private_notebooks(id) ON DELETE RESTRICT
);

CREATE INDEX notebook_read_sessions_scope_idx
ON notebook_read_sessions(requester_session_id_hash, target_core_ai_binding, status, expires_at);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS notebook_read_sessions_scope_idx;
DROP TABLE IF EXISTS notebook_read_sessions;
DROP INDEX IF EXISTS notebook_access_grants_status_expiry_idx;
DROP TABLE IF EXISTS notebook_access_grants;
DROP INDEX IF EXISTS notebook_access_requests_one_active_idx;
DROP INDEX IF EXISTS notebook_access_requests_target_idx;
DROP INDEX IF EXISTS notebook_access_requests_status_idx;
DROP INDEX IF EXISTS notebook_access_requests_idempotency_idx;
DROP TABLE IF EXISTS notebook_access_requests;
"""

MIGRATION = Migration(
    version="20260730_0028_v42_notebook_access",
    name="V42 controlled private Notebook access",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
