"""M35 Chat Orchestrator to controlled CLI task boundary."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
CREATE TABLE cli_orchestrator_tasks (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    branch_id TEXT NOT NULL,
    trigger_message_id TEXT,
    model_instance_id TEXT NOT NULL,
    core_ai_binding TEXT NOT NULL CHECK (core_ai_binding IN ('gemini', 'gpt', 'claude', 'grok')),
    context_build_record_id TEXT NOT NULL,
    context_plan_hash TEXT NOT NULL,
    context_snapshot_hash TEXT NOT NULL,
    context_resolved_hash TEXT NOT NULL,
    caller_space_id TEXT NOT NULL,
    project_id TEXT,
    scope_type TEXT NOT NULL CHECK (scope_type IN ('root_chat', 'room', 'project')),
    workspace_root TEXT NOT NULL CHECK (length(trim(workspace_root)) > 0),
    workspace_binding_source TEXT NOT NULL CHECK (
        workspace_binding_source IN ('user_confirmed', 'room_binding', 'project_binding')
    ),
    runtime_kind TEXT NOT NULL CHECK (runtime_kind IN ('fake', 'acp_sidecar')),
    action TEXT NOT NULL CHECK (
        action IN ('describe', 'list_workspace', 'read_file', 'propose_patch', 'long_running')
    ),
    mode TEXT NOT NULL CHECK (mode IN ('read_only', 'propose_change', 'long_running')),
    task_summary TEXT NOT NULL CHECK (length(trim(task_summary)) > 0),
    status TEXT NOT NULL CHECK (
        status IN ('preparing', 'running', 'awaiting_confirmation', 'completed', 'cancelled', 'failed')
    ),
    cli_session_id TEXT,
    cli_run_id TEXT,
    change_set_id TEXT,
    result_context_status TEXT NOT NULL DEFAULT 'blocked' CHECK (
        result_context_status IN ('blocked', 'available', 'granted', 'revoked')
    ),
    result_context_granted_at TEXT,
    result_context_granted_by TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    finished_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
    FOREIGN KEY(branch_id) REFERENCES conversation_branches(id) ON DELETE CASCADE,
    FOREIGN KEY(trigger_message_id) REFERENCES messages(id) ON DELETE SET NULL,
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE RESTRICT,
    FOREIGN KEY(context_build_record_id) REFERENCES context_build_records(id) ON DELETE RESTRICT,
    FOREIGN KEY(caller_space_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE SET NULL,
    FOREIGN KEY(cli_session_id) REFERENCES cli_sessions(id) ON DELETE SET NULL,
    FOREIGN KEY(cli_run_id) REFERENCES cli_runs(id) ON DELETE SET NULL,
    FOREIGN KEY(change_set_id) REFERENCES cli_change_sets(id) ON DELETE SET NULL
);

CREATE INDEX cli_orchestrator_tasks_conversation_idx
ON cli_orchestrator_tasks(conversation_id, updated_at DESC);

CREATE INDEX cli_orchestrator_tasks_scope_idx
ON cli_orchestrator_tasks(caller_space_id, project_id, updated_at DESC);

CREATE INDEX cli_orchestrator_tasks_status_idx
ON cli_orchestrator_tasks(status, result_context_status, updated_at DESC);

CREATE UNIQUE INDEX cli_orchestrator_tasks_run_idx
ON cli_orchestrator_tasks(cli_run_id)
WHERE cli_run_id IS NOT NULL;
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS cli_orchestrator_tasks_run_idx;
DROP INDEX IF EXISTS cli_orchestrator_tasks_status_idx;
DROP INDEX IF EXISTS cli_orchestrator_tasks_scope_idx;
DROP INDEX IF EXISTS cli_orchestrator_tasks_conversation_idx;
DROP TABLE IF EXISTS cli_orchestrator_tasks;
"""

MIGRATION = Migration(
    version="20260723_0024_m35_cli_orchestrator",
    name="M35 Chat Orchestrator controlled CLI tasks and context grants",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
