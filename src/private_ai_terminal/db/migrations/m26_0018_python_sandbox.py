"""M26 Python sandbox jobs, runs, and generated file metadata."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
CREATE TABLE python_sandbox_jobs (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    conversation_id TEXT,
    title TEXT NOT NULL DEFAULT 'Python sandbox job' CHECK (length(trim(title)) > 0),
    requested_by TEXT NOT NULL DEFAULT 'user',
    status TEXT NOT NULL DEFAULT 'pending_confirmation' CHECK (status IN ('pending_confirmation', 'running', 'succeeded', 'failed', 'timeout', 'rejected', 'blocked')),
    script_text TEXT NOT NULL CHECK (length(script_text) > 0),
    input_file_ids_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(input_file_ids_json)),
    timeout_seconds INTEGER NOT NULL DEFAULT 10 CHECK (timeout_seconds >= 1 AND timeout_seconds <= 60),
    working_dir_ref TEXT NOT NULL DEFAULT '',
    stdout_text TEXT NOT NULL DEFAULT '',
    stderr_text TEXT NOT NULL DEFAULT '',
    exit_code INTEGER,
    safety_scan_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(safety_scan_json)),
    started_at TEXT,
    finished_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    CHECK (project_id IS NOT NULL OR conversation_id IS NOT NULL),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);

CREATE INDEX python_sandbox_jobs_owner_idx
ON python_sandbox_jobs(project_id, conversation_id, updated_at DESC);

CREATE INDEX python_sandbox_jobs_status_idx
ON python_sandbox_jobs(status, updated_at DESC);

CREATE TABLE python_sandbox_files (
    id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    project_file_id TEXT,
    file_role TEXT NOT NULL DEFAULT 'output' CHECK (file_role IN ('input', 'output', 'chart', 'table', 'artifact', 'log')),
    display_name TEXT NOT NULL CHECK (length(trim(display_name)) > 0),
    relative_path TEXT NOT NULL DEFAULT '',
    mime_type TEXT NOT NULL DEFAULT '',
    size_bytes INTEGER NOT NULL DEFAULT 0 CHECK (size_bytes >= 0),
    checksum_sha256 TEXT NOT NULL DEFAULT '',
    content_preview TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(job_id) REFERENCES python_sandbox_jobs(id) ON DELETE CASCADE,
    FOREIGN KEY(project_file_id) REFERENCES project_files(id) ON DELETE SET NULL
);

CREATE INDEX python_sandbox_files_job_idx
ON python_sandbox_files(job_id, file_role, display_name);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS python_sandbox_files_job_idx;
DROP TABLE IF EXISTS python_sandbox_files;
DROP INDEX IF EXISTS python_sandbox_jobs_status_idx;
DROP INDEX IF EXISTS python_sandbox_jobs_owner_idx;
DROP TABLE IF EXISTS python_sandbox_jobs;
"""

MIGRATION = Migration(
    version="20260629_0018_m26_python_sandbox",
    name="M26 Python sandbox jobs and generated file metadata",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
