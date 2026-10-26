"""V42 EXEC-01 CLI Sidecar readiness attestations and session binding."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = r"""
CREATE TABLE cli_runtime_readiness_reports (
    id TEXT PRIMARY KEY,
    workspace_root TEXT NOT NULL,
    runtime_kind TEXT NOT NULL CHECK (runtime_kind = 'acp_sidecar'),
    transport TEXT NOT NULL CHECK (transport IN ('explicit_command', 'wsl_stdio', 'unresolved')),
    status TEXT NOT NULL CHECK (status IN ('ready', 'safe_baseline', 'blocked')),
    activation_allowed INTEGER NOT NULL CHECK (activation_allowed IN (0, 1)),
    config_sha256 TEXT NOT NULL CHECK (length(config_sha256) = 64),
    launch_plan_sha256 TEXT NOT NULL CHECK (length(launch_plan_sha256) = 64),
    checks_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(checks_json)),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json))
);

CREATE INDEX cli_runtime_readiness_lookup_idx
ON cli_runtime_readiness_reports(workspace_root, config_sha256, created_at DESC);

CREATE INDEX cli_runtime_readiness_status_idx
ON cli_runtime_readiness_reports(status, expires_at);

ALTER TABLE cli_sessions
ADD COLUMN readiness_report_id TEXT REFERENCES cli_runtime_readiness_reports(id) ON DELETE SET NULL;

CREATE INDEX cli_sessions_readiness_report_idx
ON cli_sessions(readiness_report_id)
WHERE readiness_report_id IS NOT NULL;
"""

DOWNGRADE_SQL = r"""
DROP INDEX IF EXISTS cli_sessions_readiness_report_idx;
ALTER TABLE cli_sessions DROP COLUMN readiness_report_id;
DROP INDEX IF EXISTS cli_runtime_readiness_status_idx;
DROP INDEX IF EXISTS cli_runtime_readiness_lookup_idx;
DROP TABLE IF EXISTS cli_runtime_readiness_reports;
"""

MIGRATION = Migration(
    version="20260731_0034_v42_cli_runtime_readiness",
    name="V42 CLI Sidecar readiness attestations and session binding",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
