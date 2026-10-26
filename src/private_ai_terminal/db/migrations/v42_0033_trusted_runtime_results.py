"""V42 RUN-01 trusted Python Sandbox and CLI runtime receipt links."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = r"""
ALTER TABLE python_sandbox_jobs
ADD COLUMN capability_invocation_id TEXT REFERENCES capability_invocations(id) ON DELETE SET NULL;

ALTER TABLE python_sandbox_jobs
ADD COLUMN capability_context_result_id TEXT REFERENCES capability_context_results(id) ON DELETE SET NULL;

CREATE UNIQUE INDEX python_sandbox_jobs_capability_invocation_uidx
ON python_sandbox_jobs(capability_invocation_id)
WHERE capability_invocation_id IS NOT NULL;

CREATE UNIQUE INDEX python_sandbox_jobs_capability_result_uidx
ON python_sandbox_jobs(capability_context_result_id)
WHERE capability_context_result_id IS NOT NULL;

ALTER TABLE cli_runs
ADD COLUMN capability_invocation_id TEXT REFERENCES capability_invocations(id) ON DELETE SET NULL;

ALTER TABLE cli_runs
ADD COLUMN capability_context_result_id TEXT REFERENCES capability_context_results(id) ON DELETE SET NULL;

CREATE UNIQUE INDEX cli_runs_capability_invocation_uidx
ON cli_runs(capability_invocation_id)
WHERE capability_invocation_id IS NOT NULL;

CREATE UNIQUE INDEX cli_runs_capability_result_uidx
ON cli_runs(capability_context_result_id)
WHERE capability_context_result_id IS NOT NULL;
"""

DOWNGRADE_SQL = r"""
DROP INDEX IF EXISTS cli_runs_capability_result_uidx;
DROP INDEX IF EXISTS cli_runs_capability_invocation_uidx;
ALTER TABLE cli_runs DROP COLUMN capability_context_result_id;
ALTER TABLE cli_runs DROP COLUMN capability_invocation_id;

DROP INDEX IF EXISTS python_sandbox_jobs_capability_result_uidx;
DROP INDEX IF EXISTS python_sandbox_jobs_capability_invocation_uidx;
ALTER TABLE python_sandbox_jobs DROP COLUMN capability_context_result_id;
ALTER TABLE python_sandbox_jobs DROP COLUMN capability_invocation_id;
"""

MIGRATION = Migration(
    version="20260731_0033_v42_trusted_runtime_results",
    name="V42 trusted Python Sandbox and CLI runtime receipt links",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
