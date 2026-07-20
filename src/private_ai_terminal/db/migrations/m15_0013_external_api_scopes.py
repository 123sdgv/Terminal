"""M15 room-level external API scopes and output isolation."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
ALTER TABLE model_instances
ADD COLUMN allowed_object_ids TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(allowed_object_ids));

CREATE TABLE external_api_configs (
    id TEXT PRIMARY KEY,
    space_id TEXT NOT NULL,
    model_instance_id TEXT UNIQUE,
    provider_name TEXT NOT NULL CHECK (length(trim(provider_name)) > 0),
    api_base_url TEXT NOT NULL DEFAULT '',
    api_key_ref TEXT NOT NULL DEFAULT '',
    upstream_model_id TEXT NOT NULL CHECK (length(trim(upstream_model_id)) > 0),
    user_display_name TEXT NOT NULL CHECK (length(trim(user_display_name)) > 0),
    system_identity_type TEXT NOT NULL CHECK (system_identity_type IN ('room_external_model', 'tool_model')),
    core_ai_binding TEXT CHECK (core_ai_binding IS NULL),
    runtime_role TEXT NOT NULL CHECK (length(trim(runtime_role)) > 0),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    scope_type TEXT NOT NULL CHECK (
        scope_type IN ('app_room_scoped', 'cabinet_scoped', 'object_scoped', 'one_turn_scoped', 'tool_scoped')
    ),
    scope_space_id TEXT NOT NULL,
    scope_object_id TEXT,
    max_context_messages INTEGER NOT NULL DEFAULT 40 CHECK (max_context_messages BETWEEN 1 AND 500),
    max_input_tokens INTEGER CHECK (max_input_tokens IS NULL OR max_input_tokens > 0),
    max_output_tokens INTEGER CHECK (max_output_tokens IS NULL OR max_output_tokens > 0),
    allowed_memory_layers TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(allowed_memory_layers)),
    allowed_object_ids TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(allowed_object_ids)),
    allowed_tools TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(allowed_tools)),
    test_status TEXT NOT NULL DEFAULT 'not_tested' CHECK (test_status IN ('not_tested', 'success', 'failure')),
    last_tested_at TEXT,
    created_via_pending_change_id TEXT,
    disabled_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(space_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    FOREIGN KEY(scope_space_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL,
    FOREIGN KEY(created_via_pending_change_id) REFERENCES pending_changes(id) ON DELETE SET NULL
);

CREATE INDEX external_api_configs_space_idx
ON external_api_configs(space_id, enabled, scope_type);

CREATE INDEX external_api_configs_model_instance_idx
ON external_api_configs(model_instance_id);

CREATE TABLE external_model_outputs (
    id TEXT PRIMARY KEY,
    model_instance_id TEXT NOT NULL,
    external_api_config_id TEXT,
    provider_invocation_record_id TEXT,
    conversation_id TEXT,
    branch_id TEXT,
    message_id TEXT,
    output_kind TEXT NOT NULL DEFAULT 'assistant_raw' CHECK (length(trim(output_kind)) > 0),
    raw_output_snapshot_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(raw_output_snapshot_json)),
    raw_output_hash TEXT NOT NULL,
    must_not_export_raw INTEGER NOT NULL DEFAULT 1 CHECK (must_not_export_raw IN (0, 1)),
    export_status TEXT NOT NULL DEFAULT 'none' CHECK (export_status IN ('none', 'suggested', 'confirmed', 'rejected')),
    third_person_summary_slot_id TEXT,
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    CHECK (must_not_export_raw = 1),
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE RESTRICT,
    FOREIGN KEY(external_api_config_id) REFERENCES external_api_configs(id) ON DELETE SET NULL,
    FOREIGN KEY(provider_invocation_record_id) REFERENCES provider_invocation_records(id) ON DELETE SET NULL,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE SET NULL,
    FOREIGN KEY(branch_id) REFERENCES conversation_branches(id) ON DELETE SET NULL,
    FOREIGN KEY(message_id) REFERENCES messages(id) ON DELETE SET NULL,
    FOREIGN KEY(third_person_summary_slot_id) REFERENCES third_person_summary_slots(id) ON DELETE SET NULL
);

CREATE INDEX external_model_outputs_model_idx
ON external_model_outputs(model_instance_id, created_at);

CREATE INDEX external_model_outputs_export_idx
ON external_model_outputs(export_status, third_person_summary_slot_id);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS external_model_outputs_export_idx;
DROP INDEX IF EXISTS external_model_outputs_model_idx;
DROP TABLE IF EXISTS external_model_outputs;
DROP INDEX IF EXISTS external_api_configs_model_instance_idx;
DROP INDEX IF EXISTS external_api_configs_space_idx;
DROP TABLE IF EXISTS external_api_configs;
"""

MIGRATION = Migration(
    version="20260626_0013_m15_external_api_scopes",
    name="M15 room-level external API scopes and output isolation",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
