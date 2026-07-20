"""M04 model instances and explicit Core AI identity bindings."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
CREATE TABLE model_instances (
    id TEXT PRIMARY KEY,
    provider_name TEXT NOT NULL CHECK (length(trim(provider_name)) > 0),
    api_base_url TEXT NOT NULL DEFAULT '',
    api_key_ref TEXT NOT NULL DEFAULT '',
    upstream_model_id TEXT NOT NULL CHECK (length(trim(upstream_model_id)) > 0),
    user_display_name TEXT NOT NULL CHECK (length(trim(user_display_name)) > 0),
    system_identity_type TEXT NOT NULL CHECK (
        system_identity_type IN ('core_ai', 'room_external_model', 'compression_worker', 'tool_model', 'none')
    ),
    core_ai_binding TEXT CHECK (core_ai_binding IN ('gemini', 'gpt', 'claude', 'grok')),
    runtime_role TEXT NOT NULL CHECK (
        runtime_role IN (
            'main_chat',
            'creative_assistant',
            'html_code_helper',
            'document_summary',
            'search_compressor',
            'title_generator',
            'memory_candidate_generator',
            'system_organizer',
            'tool_helper',
            'none'
        )
    ),
    owner_scope_type TEXT NOT NULL CHECK (
        owner_scope_type IN (
            'global',
            'app_room_scoped',
            'cabinet_scoped',
            'object_scoped',
            'tool_scoped',
            'one_turn_scoped',
            'none'
        )
    ),
    owner_space_id TEXT,
    owner_object_id TEXT,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    is_default_for_binding INTEGER NOT NULL DEFAULT 0 CHECK (is_default_for_binding IN (0, 1)),
    max_context_messages INTEGER NOT NULL DEFAULT 40 CHECK (max_context_messages BETWEEN 1 AND 500),
    max_input_tokens INTEGER CHECK (max_input_tokens IS NULL OR max_input_tokens > 0),
    max_output_tokens INTEGER CHECK (max_output_tokens IS NULL OR max_output_tokens > 0),
    allowed_memory_layers TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(allowed_memory_layers)),
    allowed_tools TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(allowed_tools)),
    capability_policy_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(capability_policy_json)),
    cost_profile_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(cost_profile_json)),
    disabled_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    CHECK (
        (system_identity_type = 'core_ai' AND core_ai_binding IS NOT NULL)
        OR (system_identity_type != 'core_ai' AND core_ai_binding IS NULL)
    ),
    CHECK (
        is_default_for_binding = 0
        OR (system_identity_type = 'core_ai' AND core_ai_binding IS NOT NULL AND enabled = 1)
    ),
    FOREIGN KEY(owner_space_id) REFERENCES spaces(id) ON DELETE RESTRICT
);

CREATE UNIQUE INDEX model_instances_one_active_default_core_idx
ON model_instances(core_ai_binding)
WHERE system_identity_type = 'core_ai'
  AND core_ai_binding IS NOT NULL
  AND enabled = 1
  AND is_default_for_binding = 1;

CREATE INDEX model_instances_identity_idx
ON model_instances(system_identity_type, core_ai_binding, enabled);

CREATE INDEX model_instances_owner_scope_idx
ON model_instances(owner_scope_type, owner_space_id, owner_object_id);

CREATE TABLE core_ai_identities (
    id TEXT PRIMARY KEY,
    core_ai_type TEXT NOT NULL UNIQUE CHECK (core_ai_type IN ('gemini', 'gpt', 'claude', 'grok')),
    display_name TEXT NOT NULL CHECK (length(trim(display_name)) > 0),
    mainline_space_id TEXT NOT NULL UNIQUE,
    private_notebook_space_id TEXT NOT NULL UNIQUE,
    mainline_identity_key TEXT NOT NULL UNIQUE,
    current_model_instance_id TEXT,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(mainline_space_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    FOREIGN KEY(private_notebook_space_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    FOREIGN KEY(current_model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL
);

CREATE INDEX core_ai_identities_current_model_idx
ON core_ai_identities(current_model_instance_id);

INSERT INTO core_ai_identities(
    id, core_ai_type, display_name, mainline_space_id, private_notebook_space_id,
    mainline_identity_key, current_model_instance_id, created_at, updated_at, metadata_json
) VALUES
('core-ai-gemini', 'gemini', 'Gemini', 'space-core-gemini-mainline', 'space-core-gemini-notebook',
 'core_ai:gemini', NULL, '2026-06-25T00:00:00.000000Z', '2026-06-25T00:00:00.000000Z', '{"seeded_by":"M04"}'),
('core-ai-gpt', 'gpt', 'GPT', 'space-core-gpt-mainline', 'space-core-gpt-notebook',
 'core_ai:gpt', NULL, '2026-06-25T00:00:00.000000Z', '2026-06-25T00:00:00.000000Z', '{"seeded_by":"M04"}'),
('core-ai-claude', 'claude', 'Claude', 'space-core-claude-mainline', 'space-core-claude-notebook',
 'core_ai:claude', NULL, '2026-06-25T00:00:00.000000Z', '2026-06-25T00:00:00.000000Z', '{"seeded_by":"M04"}'),
('core-ai-grok', 'grok', 'Grok', 'space-core-grok-mainline', 'space-core-grok-notebook',
 'core_ai:grok', NULL, '2026-06-25T00:00:00.000000Z', '2026-06-25T00:00:00.000000Z', '{"seeded_by":"M04"}');
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS core_ai_identities_current_model_idx;
DROP TABLE IF EXISTS core_ai_identities;
DROP INDEX IF EXISTS model_instances_owner_scope_idx;
DROP INDEX IF EXISTS model_instances_identity_idx;
DROP INDEX IF EXISTS model_instances_one_active_default_core_idx;
DROP TABLE IF EXISTS model_instances;
"""

MIGRATION = Migration(
    version="20260625_0003_m04_model_instances_core_ai_identities",
    name="M04 model instances and Core AI identity bindings",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
