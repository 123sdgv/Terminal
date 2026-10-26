"""V42 CAP-01 capability registry, explicit space mounts, turn enablement, and invocation receipts."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = r"""
CREATE TABLE capability_registry (
    id TEXT PRIMARY KEY,
    capability_key TEXT NOT NULL UNIQUE CHECK (length(trim(capability_key)) > 0),
    display_name TEXT NOT NULL CHECK (length(trim(display_name)) > 0),
    capability_kind TEXT NOT NULL CHECK (
        capability_kind IN ('tool', 'mcp', 'skill', 'api', 'model', 'sandbox', 'runtime', 'memory', 'media', 'file')
    ),
    lifecycle_state TEXT NOT NULL DEFAULT 'configured' CHECK (
        lifecycle_state IN ('configured', 'shell', 'available', 'production_ready', 'disabled')
    ),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    risk_level TEXT NOT NULL DEFAULT 'green' CHECK (risk_level IN ('green', 'yellow', 'red')),
    requires_network INTEGER NOT NULL DEFAULT 0 CHECK (requires_network IN (0, 1)),
    requires_confirmation INTEGER NOT NULL DEFAULT 0 CHECK (requires_confirmation IN (0, 1)),
    implementation_ref TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    version TEXT NOT NULL DEFAULT 'v1',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    disabled_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json))
);
CREATE INDEX capability_registry_kind_state_idx
ON capability_registry(capability_kind, lifecycle_state, enabled, capability_key);

CREATE TABLE space_capability_bindings (
    id TEXT PRIMARY KEY,
    space_id TEXT NOT NULL,
    capability_id TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    binding_policy_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(binding_policy_json)),
    mounted_by_pending_change_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    disabled_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(space_id) REFERENCES spaces(id) ON DELETE CASCADE,
    FOREIGN KEY(capability_id) REFERENCES capability_registry(id) ON DELETE CASCADE,
    FOREIGN KEY(mounted_by_pending_change_id) REFERENCES pending_changes(id) ON DELETE SET NULL,
    UNIQUE(space_id, capability_id)
);
CREATE INDEX space_capability_bindings_space_idx
ON space_capability_bindings(space_id, enabled, capability_id);

CREATE TABLE turn_capability_selections (
    id TEXT PRIMARY KEY,
    turn_id TEXT NOT NULL CHECK (length(trim(turn_id)) > 0),
    space_id TEXT NOT NULL,
    capability_id TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    selected_by_actor_type TEXT NOT NULL DEFAULT 'user',
    selected_by_actor_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(space_id) REFERENCES spaces(id) ON DELETE CASCADE,
    FOREIGN KEY(capability_id) REFERENCES capability_registry(id) ON DELETE CASCADE,
    UNIQUE(turn_id, space_id, capability_id)
);
CREATE INDEX turn_capability_selections_turn_idx
ON turn_capability_selections(turn_id, space_id, enabled, capability_id);

CREATE TABLE capability_invocations (
    id TEXT PRIMARY KEY,
    capability_id TEXT NOT NULL,
    binding_id TEXT,
    space_id TEXT NOT NULL,
    turn_id TEXT NOT NULL,
    model_instance_id TEXT,
    status TEXT NOT NULL DEFAULT 'running' CHECK (
        status IN ('running', 'succeeded', 'failed', 'cancelled', 'blocked')
    ),
    requested_by_actor_type TEXT NOT NULL DEFAULT 'system',
    requested_by_actor_id TEXT,
    input_summary_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(input_summary_json)),
    input_hash TEXT NOT NULL,
    output_summary_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(output_summary_json)),
    output_hash TEXT,
    error_code TEXT,
    error_message TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(capability_id) REFERENCES capability_registry(id) ON DELETE RESTRICT,
    FOREIGN KEY(binding_id) REFERENCES space_capability_bindings(id) ON DELETE SET NULL,
    FOREIGN KEY(space_id) REFERENCES spaces(id) ON DELETE CASCADE,
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL
);
CREATE INDEX capability_invocations_turn_idx
ON capability_invocations(turn_id, space_id, status, started_at);
CREATE INDEX capability_invocations_capability_idx
ON capability_invocations(capability_id, status, started_at);

CREATE TABLE capability_effective_snapshots (
    id TEXT PRIMARY KEY,
    space_id TEXT NOT NULL,
    turn_id TEXT,
    model_instance_id TEXT,
    snapshot_json TEXT NOT NULL CHECK (json_valid(snapshot_json)),
    snapshot_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(space_id) REFERENCES spaces(id) ON DELETE CASCADE,
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL
);
CREATE INDEX capability_effective_snapshots_scope_idx
ON capability_effective_snapshots(space_id, turn_id, created_at);

INSERT INTO capability_registry(
    id, capability_key, display_name, capability_kind, lifecycle_state, enabled,
    risk_level, requires_network, requires_confirmation, implementation_ref,
    description, version, created_at, updated_at, metadata_json
) VALUES
('cap-project-files', 'project_files', 'Project Files', 'file', 'available', 1, 'green', 0, 0,
 'project_workspace', 'Read explicitly authorized project file versions.', 'v1',
 '2026-07-30T00:00:00.000000Z', '2026-07-30T00:00:00.000000Z', '{"seeded_by":"CAP01"}'),
('cap-tool-results', 'tool_results', 'Tool Results', 'tool', 'available', 1, 'green', 0, 0,
 'context_builder', 'Use explicitly granted tool result summaries.', 'v1',
 '2026-07-30T00:00:00.000000Z', '2026-07-30T00:00:00.000000Z', '{"seeded_by":"CAP01"}'),
('cap-web-search', 'web_search', 'Web Search', 'tool', 'shell', 1, 'yellow', 1, 1,
 'search_service', 'Evidence-pack shell. Real provider execution is not production-ready.', 'v1',
 '2026-07-30T00:00:00.000000Z', '2026-07-30T00:00:00.000000Z', '{"seeded_by":"CAP01","real_execution":false}'),
('cap-python-sandbox', 'python_sandbox', 'Python Sandbox', 'sandbox', 'available', 1, 'yellow', 0, 1,
 'python_sandbox_service', 'Confirmed subprocess runner. OS-grade production isolation remains incomplete.', 'v1',
 '2026-07-30T00:00:00.000000Z', '2026-07-30T00:00:00.000000Z', '{"seeded_by":"CAP01","production_ready":false}'),
('cap-mcp-tool-results', 'mcp_tool_results', 'MCP Tool Results', 'mcp', 'shell', 1, 'yellow', 1, 1,
 'mcp_service', 'MCP registry and confirmed result shell. Real runtime is not production-ready.', 'v1',
 '2026-07-30T00:00:00.000000Z', '2026-07-30T00:00:00.000000Z', '{"seeded_by":"CAP01","real_execution":false}'),
('cap-media-assets', 'media_assets', 'Media Assets', 'media', 'shell', 1, 'yellow', 1, 1,
 'media_service', 'Media task and asset registry. Real provider execution is not production-ready.', 'v1',
 '2026-07-30T00:00:00.000000Z', '2026-07-30T00:00:00.000000Z', '{"seeded_by":"CAP01","real_execution":false}'),
('cap-state-digest', 'state_digest', 'State Digest', 'memory', 'available', 1, 'green', 0, 0,
 'alive_memory_service', 'Derived state digest. It never grants access or becomes a fact automatically.', 'v1',
 '2026-07-30T00:00:00.000000Z', '2026-07-30T00:00:00.000000Z', '{"seeded_by":"CAP01","derived":true}'),
('cap-cli-runtime', 'cli_runtime', 'CLI/TUI Runtime', 'runtime', 'available', 1, 'yellow', 0, 1,
 'cli_orchestrator_service', 'Scoped CLI/TUI runtime. Production Sidecar remains separately disabled.', 'v1',
 '2026-07-30T00:00:00.000000Z', '2026-07-30T00:00:00.000000Z', '{"seeded_by":"CAP01","sidecar_default_enabled":false}'),
('cap-local-compression', 'local_compression', 'Local Compression', 'model', 'available', 1, 'green', 0, 0,
 'compression_worker_service', 'Restricted compression-worker role without permission or fact authority.', 'v1',
 '2026-07-30T00:00:00.000000Z', '2026-07-30T00:00:00.000000Z', '{"seeded_by":"CAP01"}'),
('cap-skill-runtime', 'skill_runtime', 'Skill Runtime', 'skill', 'shell', 0, 'yellow', 0, 1,
 '', 'Skill registry placeholder only. No production Skill execution exists yet.', 'v1',
 '2026-07-30T00:00:00.000000Z', '2026-07-30T00:00:00.000000Z', '{"seeded_by":"CAP01","real_execution":false}');
"""

DOWNGRADE_SQL = r"""
DROP INDEX IF EXISTS capability_effective_snapshots_scope_idx;
DROP TABLE IF EXISTS capability_effective_snapshots;
DROP INDEX IF EXISTS capability_invocations_capability_idx;
DROP INDEX IF EXISTS capability_invocations_turn_idx;
DROP TABLE IF EXISTS capability_invocations;
DROP INDEX IF EXISTS turn_capability_selections_turn_idx;
DROP TABLE IF EXISTS turn_capability_selections;
DROP INDEX IF EXISTS space_capability_bindings_space_idx;
DROP TABLE IF EXISTS space_capability_bindings;
DROP INDEX IF EXISTS capability_registry_kind_state_idx;
DROP TABLE IF EXISTS capability_registry;
"""

MIGRATION = Migration(
    version="20260730_0030_v42_capability_registry",
    name="V42 capability registry, explicit mounts, turn enablement, and invocation receipts",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
