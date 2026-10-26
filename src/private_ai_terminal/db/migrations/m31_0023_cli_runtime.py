"""M31 controlled CLI runtime persistence."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
CREATE TABLE cli_sessions (
    id TEXT PRIMARY KEY,
    caller_space_id TEXT,
    workspace_root TEXT NOT NULL CHECK (length(trim(workspace_root)) > 0),
    runtime_kind TEXT NOT NULL CHECK (runtime_kind IN ('fake', 'acp_sidecar')),
    status TEXT NOT NULL CHECK (status IN ('created', 'active', 'ended', 'failed')),
    capability_manifest_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(capability_manifest_json)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    ended_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(caller_space_id) REFERENCES spaces(id) ON DELETE SET NULL
);

CREATE INDEX cli_sessions_caller_idx
ON cli_sessions(caller_space_id, updated_at DESC);

CREATE INDEX cli_sessions_status_idx
ON cli_sessions(status, updated_at DESC);

CREATE TABLE cli_runs (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    task TEXT NOT NULL CHECK (length(trim(task)) > 0),
    mode TEXT NOT NULL CHECK (mode IN ('read_only', 'propose_change', 'long_running')),
    runtime_kind TEXT NOT NULL CHECK (runtime_kind IN ('fake', 'acp_sidecar')),
    status TEXT NOT NULL CHECK (status IN (
        'created', 'starting', 'running', 'awaiting_confirmation', 'completed', 'cancelled', 'failed'
    )),
    stop_reason TEXT,
    permission_decision TEXT,
    proposed_relative_path TEXT NOT NULL DEFAULT 'example.txt',
    provider_session_id TEXT,
    final_text TEXT NOT NULL DEFAULT '',
    error_code TEXT,
    error_message TEXT,
    change_set_id TEXT,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(session_id) REFERENCES cli_sessions(id) ON DELETE CASCADE
);

CREATE INDEX cli_runs_session_idx
ON cli_runs(session_id, created_at DESC);

CREATE INDEX cli_runs_status_idx
ON cli_runs(status, updated_at DESC);

CREATE TABLE cli_events (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    sequence INTEGER NOT NULL CHECK (sequence >= 1),
    protocol_version TEXT NOT NULL,
    event_type TEXT NOT NULL CHECK (length(trim(event_type)) > 0),
    payload_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(payload_json)),
    created_at TEXT NOT NULL,
    FOREIGN KEY(run_id) REFERENCES cli_runs(id) ON DELETE CASCADE,
    UNIQUE(run_id, sequence)
);

CREATE INDEX cli_events_run_idx
ON cli_events(run_id, sequence);

CREATE TABLE cli_change_sets (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL CHECK (status IN ('proposed', 'approved', 'rejected', 'applied', 'failed')),
    unified_diff TEXT NOT NULL,
    requires_backend_review INTEGER NOT NULL DEFAULT 1 CHECK (requires_backend_review IN (0, 1)),
    applied_to_workspace INTEGER NOT NULL DEFAULT 0 CHECK (applied_to_workspace IN (0, 1)),
    formal_target_modified INTEGER NOT NULL DEFAULT 0 CHECK (formal_target_modified IN (0, 1)),
    pending_change_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    confirmed_at TEXT,
    applied_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(run_id) REFERENCES cli_runs(id) ON DELETE CASCADE,
    FOREIGN KEY(pending_change_id) REFERENCES pending_changes(id) ON DELETE SET NULL
);

CREATE INDEX cli_change_sets_status_idx
ON cli_change_sets(status, updated_at DESC);

CREATE TABLE cli_change_files (
    id TEXT PRIMARY KEY,
    change_set_id TEXT NOT NULL,
    relative_path TEXT NOT NULL CHECK (length(trim(relative_path)) > 0),
    operation TEXT NOT NULL CHECK (operation IN ('create', 'modify', 'delete', 'rename')),
    before_sha256 TEXT,
    after_sha256 TEXT,
    unified_diff TEXT NOT NULL,
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(change_set_id) REFERENCES cli_change_sets(id) ON DELETE CASCADE
);

CREATE INDEX cli_change_files_set_idx
ON cli_change_files(change_set_id, relative_path);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS cli_change_files_set_idx;
DROP TABLE IF EXISTS cli_change_files;
DROP INDEX IF EXISTS cli_change_sets_status_idx;
DROP TABLE IF EXISTS cli_change_sets;
DROP INDEX IF EXISTS cli_events_run_idx;
DROP TABLE IF EXISTS cli_events;
DROP INDEX IF EXISTS cli_runs_status_idx;
DROP INDEX IF EXISTS cli_runs_session_idx;
DROP TABLE IF EXISTS cli_runs;
DROP INDEX IF EXISTS cli_sessions_status_idx;
DROP INDEX IF EXISTS cli_sessions_caller_idx;
DROP TABLE IF EXISTS cli_sessions;
"""

MIGRATION = Migration(
    version="20260723_0023_m31_cli_runtime",
    name="M31 controlled CLI sessions, runs, events, and change sets",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
