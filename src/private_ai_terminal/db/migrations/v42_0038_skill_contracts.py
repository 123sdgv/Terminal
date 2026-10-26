"""V42 SKILL-01 versioned workflow contracts and explicit Space bindings."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = r"""
CREATE TABLE skill_definitions (
    id TEXT PRIMARY KEY,
    skill_key TEXT NOT NULL UNIQUE CHECK (length(trim(skill_key)) > 0),
    display_name TEXT NOT NULL CHECK (length(trim(display_name)) > 0),
    description TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    active_version_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    disabled_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json))
);
CREATE INDEX skill_definitions_enabled_idx
ON skill_definitions(enabled, skill_key);

CREATE TABLE skill_versions (
    id TEXT PRIMARY KEY,
    skill_id TEXT NOT NULL,
    version_number INTEGER NOT NULL CHECK (version_number >= 1),
    prompt_template TEXT NOT NULL,
    input_schema_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(input_schema_json)),
    steps_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(steps_json)),
    contract_hash TEXT NOT NULL CHECK (length(contract_hash) = 64),
    created_by_actor_type TEXT NOT NULL DEFAULT 'system',
    created_by_actor_id TEXT,
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(skill_id) REFERENCES skill_definitions(id) ON DELETE CASCADE,
    UNIQUE(skill_id, version_number)
);
CREATE INDEX skill_versions_skill_idx
ON skill_versions(skill_id, version_number DESC);

CREATE TABLE space_skill_bindings (
    id TEXT PRIMARY KEY,
    space_id TEXT NOT NULL,
    skill_id TEXT NOT NULL,
    skill_version_id TEXT,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    binding_policy_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(binding_policy_json)),
    mounted_by_pending_change_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    disabled_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(space_id) REFERENCES spaces(id) ON DELETE CASCADE,
    FOREIGN KEY(skill_id) REFERENCES skill_definitions(id) ON DELETE CASCADE,
    FOREIGN KEY(skill_version_id) REFERENCES skill_versions(id) ON DELETE RESTRICT,
    FOREIGN KEY(mounted_by_pending_change_id) REFERENCES pending_changes(id) ON DELETE SET NULL,
    UNIQUE(space_id, skill_id)
);
CREATE INDEX space_skill_bindings_space_idx
ON space_skill_bindings(space_id, enabled, skill_id);

CREATE TABLE skill_runs (
    id TEXT PRIMARY KEY,
    skill_id TEXT NOT NULL,
    skill_version_id TEXT NOT NULL,
    binding_id TEXT NOT NULL,
    space_id TEXT NOT NULL,
    turn_id TEXT NOT NULL CHECK (length(trim(turn_id)) > 0),
    model_instance_id TEXT NOT NULL,
    capability_invocation_id TEXT NOT NULL UNIQUE,
    capability_context_result_id TEXT UNIQUE,
    status TEXT NOT NULL DEFAULT 'prepared' CHECK (status IN ('prepared', 'failed', 'cancelled')),
    execution_mode TEXT NOT NULL DEFAULT 'contract_only' CHECK (execution_mode = 'contract_only'),
    input_summary_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(input_summary_json)),
    input_hash TEXT NOT NULL CHECK (length(input_hash) = 64),
    rendered_prompt_text TEXT NOT NULL,
    rendered_prompt_hash TEXT NOT NULL CHECK (length(rendered_prompt_hash) = 64),
    step_plan_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(step_plan_json)),
    tool_execution_count INTEGER NOT NULL DEFAULT 0 CHECK (tool_execution_count = 0),
    contract_hash TEXT NOT NULL CHECK (length(contract_hash) = 64),
    created_at TEXT NOT NULL,
    prepared_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(skill_id) REFERENCES skill_definitions(id) ON DELETE RESTRICT,
    FOREIGN KEY(skill_version_id) REFERENCES skill_versions(id) ON DELETE RESTRICT,
    FOREIGN KEY(binding_id) REFERENCES space_skill_bindings(id) ON DELETE RESTRICT,
    FOREIGN KEY(space_id) REFERENCES spaces(id) ON DELETE CASCADE,
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE RESTRICT,
    FOREIGN KEY(capability_invocation_id) REFERENCES capability_invocations(id) ON DELETE RESTRICT,
    FOREIGN KEY(capability_context_result_id) REFERENCES capability_context_results(id) ON DELETE SET NULL
);
CREATE INDEX skill_runs_scope_idx
ON skill_runs(space_id, turn_id, created_at DESC);
CREATE INDEX skill_runs_skill_idx
ON skill_runs(skill_id, skill_version_id, created_at DESC);

UPDATE skill_definitions
SET active_version_id = (
    SELECT id FROM skill_versions
    WHERE skill_versions.skill_id = skill_definitions.id
    ORDER BY version_number DESC LIMIT 1
)
WHERE active_version_id IS NULL;

UPDATE capability_registry
SET lifecycle_state = 'available',
    enabled = 1,
    implementation_ref = 'skill_contract_service',
    description = 'Versioned Skill workflow contracts with explicit Space binding and per-step capability revalidation. Contract preparation never executes a tool.',
    version = 'v2',
    disabled_at = NULL,
    metadata_json = json_set(
        metadata_json,
        '$.skill01_versioned_contracts', 1,
        '$.contract_only_execution', 1,
        '$.arbitrary_command_execution', 0,
        '$.step_capabilities_revalidated', 1,
        '$.tool_execution_count', 0,
        '$.context_requires_explicit_grant', 1,
        '$.skill_is_permission_principal', 0,
        '$.real_execution', 0
    ),
    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
WHERE capability_key = 'skill_runtime';
"""

DOWNGRADE_SQL = r"""
UPDATE capability_registry
SET lifecycle_state = 'shell',
    enabled = 0,
    implementation_ref = '',
    description = 'Skill registry placeholder only. No production Skill execution exists yet.',
    version = 'v1',
    disabled_at = NULL,
    metadata_json = json_remove(
        metadata_json,
        '$.skill01_versioned_contracts',
        '$.contract_only_execution',
        '$.arbitrary_command_execution',
        '$.step_capabilities_revalidated',
        '$.tool_execution_count',
        '$.context_requires_explicit_grant',
        '$.skill_is_permission_principal'
    ),
    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
WHERE capability_key = 'skill_runtime';

DROP INDEX IF EXISTS skill_runs_skill_idx;
DROP INDEX IF EXISTS skill_runs_scope_idx;
DROP TABLE IF EXISTS skill_runs;
DROP INDEX IF EXISTS space_skill_bindings_space_idx;
DROP TABLE IF EXISTS space_skill_bindings;
DROP INDEX IF EXISTS skill_versions_skill_idx;
DROP TABLE IF EXISTS skill_versions;
DROP INDEX IF EXISTS skill_definitions_enabled_idx;
DROP TABLE IF EXISTS skill_definitions;
"""

MIGRATION = Migration(
    version="20260801_0038_v42_skill_contracts",
    name="V42 Skill workflow contracts, Space bindings, and frozen contract-only plans",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
