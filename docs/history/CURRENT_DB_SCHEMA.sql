-- Generated from a clean database migrated through 20260801_0039_v42_worldbook_contracts.
BEGIN TRANSACTION;
CREATE TABLE api_key_refs (
    id TEXT PRIMARY KEY,
    provider_name TEXT NOT NULL CHECK (length(trim(provider_name)) > 0),
    key_alias TEXT NOT NULL CHECK (length(trim(key_alias)) > 0),
    storage_ref TEXT NOT NULL CHECK (length(trim(storage_ref)) > 0),
    storage_backend TEXT NOT NULL DEFAULT 'local_file'
        CHECK (storage_backend IN ('local_file', 'environment', 'unavailable')),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    last_verified_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    CHECK (instr(lower(storage_ref), 'sk-') = 0),
    CHECK (instr(lower(storage_ref), 'bearer ') = 0)
);
CREATE TABLE artifact_ctx_links (
    id TEXT PRIMARY KEY,
    artifact_version_id TEXT NOT NULL,
    context_build_record_id TEXT NOT NULL,
    link_type TEXT NOT NULL CHECK (link_type IN ('used', 'generated', 'mentioned')),
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(artifact_version_id) REFERENCES artifact_versions(id) ON DELETE RESTRICT,
    FOREIGN KEY(context_build_record_id) REFERENCES context_build_records(id) ON DELETE RESTRICT,
    UNIQUE(artifact_version_id, context_build_record_id, link_type)
);
CREATE TABLE artifact_message_links (
    id TEXT PRIMARY KEY,
    artifact_version_id TEXT NOT NULL,
    message_id TEXT NOT NULL,
    message_version_id TEXT NOT NULL,
    link_type TEXT NOT NULL CHECK (link_type IN ('attached', 'generated', 'referenced', 'copied')),
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(artifact_version_id) REFERENCES artifact_versions(id) ON DELETE RESTRICT,
    FOREIGN KEY(message_id) REFERENCES messages(id) ON DELETE RESTRICT,
    FOREIGN KEY(message_version_id) REFERENCES message_versions(id) ON DELETE RESTRICT,
    UNIQUE(artifact_version_id, message_version_id, link_type)
);
CREATE TABLE artifact_retention_state (
    artifact_id TEXT PRIMARY KEY,
    state TEXT NOT NULL DEFAULT 'active' CHECK (
        state IN ('active', 'expiring', 'reviewed', 'purge_pending', 'purged')
    ),
    review_after TEXT,
    reviewed_at TEXT,
    purge_approved_at TEXT,
    purged_at TEXT,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(artifact_id) REFERENCES conversation_artifacts(id) ON DELETE RESTRICT
);
CREATE TABLE artifact_sources (
    id TEXT PRIMARY KEY,
    artifact_version_id TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK (
        source_type IN (
            'user_upload', 'model_output', 'tool_output', 'sandbox', 'search',
            'reference_bridge', 'message', 'manual_import', 'copied_artifact'
        )
    ),
    source_id TEXT,
    source_version_id TEXT,
    source_snapshot_hash TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(artifact_version_id) REFERENCES artifact_versions(id) ON DELETE RESTRICT
);
CREATE TABLE artifact_versions (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    artifact_id TEXT NOT NULL,
    version_number INTEGER NOT NULL CHECK (version_number >= 1),
    file_id TEXT,
    original_filename TEXT NOT NULL DEFAULT '',
    mime_type TEXT NOT NULL DEFAULT 'text/plain',
    size_bytes INTEGER NOT NULL DEFAULT 0 CHECK (size_bytes >= 0),
    checksum_sha256 TEXT NOT NULL,
    content_text TEXT NOT NULL DEFAULT '',
    preview_text TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK (
        status IN ('complete', 'partial', 'failed', 'interrupted', 'superseded')
    ),
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(artifact_id) REFERENCES conversation_artifacts(id) ON DELETE RESTRICT,
    FOREIGN KEY(file_id) REFERENCES files(id) ON DELETE SET NULL,
    UNIQUE(artifact_id, version_number)
);
CREATE TABLE backup_package_manifests (
    id TEXT PRIMARY KEY,
    package_kind TEXT NOT NULL CHECK (package_kind IN ('consistent_backup', 'data_export', 'restore_package', 'import_package')),
    package_path TEXT NOT NULL,
    manifest_hash TEXT NOT NULL,
    manifest_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(manifest_json)),
    app_version TEXT NOT NULL DEFAULT '',
    migration_version TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'created' CHECK (status IN ('created', 'verified', 'rejected', 'restored', 'imported', 'failed')),
    verified_at TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json))
);
CREATE TABLE backups (
    id TEXT PRIMARY KEY,
    backup_type TEXT NOT NULL DEFAULT 'snapshot'
        CHECK (backup_type IN ('snapshot', 'export', 'restore_drill')),
    source_database_path TEXT NOT NULL,
    backup_path TEXT NOT NULL,
    size_bytes INTEGER NOT NULL DEFAULT 0 CHECK (size_bytes >= 0),
    sha256 TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'created'
        CHECK (status IN ('created', 'verified', 'restored', 'failed')),
    is_archived INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1)),
    archived_at TEXT,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    restored_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(metadata_json))
);
CREATE TABLE canvas_states (
    id TEXT PRIMARY KEY,
    owner_type TEXT NOT NULL CHECK (owner_type IN ('project', 'conversation')),
    owner_id TEXT NOT NULL,
    is_open INTEGER NOT NULL DEFAULT 1 CHECK (is_open IN (0, 1)),
    active_tab_key TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    UNIQUE(owner_type, owner_id)
);
CREATE TABLE canvas_tabs (
    id TEXT PRIMARY KEY,
    canvas_state_id TEXT NOT NULL,
    tab_key TEXT NOT NULL CHECK (length(trim(tab_key)) > 0),
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    tab_kind TEXT NOT NULL DEFAULT 'preview' CHECK (tab_kind IN ('file_preview', 'python_result', 'chart', 'table', 'search_report', 'pending_change', 'log_detail', 'memory_debug', 'worldbook_entry', 'preview', 'other')),
    source_type TEXT NOT NULL DEFAULT '',
    source_id TEXT,
    content_snapshot TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 100,
    is_pinned INTEGER NOT NULL DEFAULT 0 CHECK (is_pinned IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(canvas_state_id) REFERENCES canvas_states(id) ON DELETE CASCADE,
    UNIQUE(canvas_state_id, tab_key)
);
CREATE TABLE capability_context_results (
    id TEXT PRIMARY KEY,
    capability_invocation_id TEXT NOT NULL UNIQUE,
    capability_id TEXT NOT NULL,
    capability_key TEXT NOT NULL CHECK (length(trim(capability_key)) > 0),
    space_id TEXT NOT NULL,
    turn_id TEXT NOT NULL CHECK (length(trim(turn_id)) > 0),
    model_instance_id TEXT,
    source_type TEXT NOT NULL CHECK (length(trim(source_type)) > 0),
    source_id TEXT NOT NULL CHECK (length(trim(source_id)) > 0),
    source_version_id TEXT,
    context_status TEXT NOT NULL DEFAULT 'available' CHECK (
        context_status IN ('available', 'granted', 'revoked')
    ),
    context_text TEXT NOT NULL DEFAULT '',
    context_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(context_json)),
    context_hash TEXT NOT NULL CHECK (length(context_hash) = 64),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    granted_at TEXT,
    granted_by_actor_type TEXT,
    granted_by_actor_id TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(capability_invocation_id) REFERENCES capability_invocations(id) ON DELETE RESTRICT,
    FOREIGN KEY(capability_id) REFERENCES capability_registry(id) ON DELETE RESTRICT,
    FOREIGN KEY(space_id) REFERENCES spaces(id) ON DELETE CASCADE,
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL,
    UNIQUE(source_type, source_id, capability_invocation_id)
);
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
INSERT INTO "capability_registry" VALUES('cap-project-files','project_files','Project Files','file','available',1,'green',0,0,'project_workspace','Read explicitly authorized project file versions.','v1','2026-07-30T00:00:00.000000Z','2026-07-30T00:00:00.000000Z',NULL,'{"seeded_by":"CAP01"}');
INSERT INTO "capability_registry" VALUES('cap-tool-results','tool_results','Tool Results','tool','available',1,'green',0,0,'context_builder','Use explicitly granted tool result summaries.','v1','2026-07-30T00:00:00.000000Z','2026-07-30T00:00:00.000000Z',NULL,'{"seeded_by":"CAP01"}');
INSERT INTO "capability_registry" VALUES('cap-web-search','web_search','Web Search','tool','available',1,'yellow',1,1,'search_service','Evidence-pack shell. Real provider execution is not production-ready.','v1','2026-07-30T00:00:00.000000Z','2026-08-01T09:13:59.610Z',NULL,'{"seeded_by":"CAP01","real_execution":false,"search01_trusted_provider_adapter":1,"trusted_provider_names":["brave_web"],"client_raw_results_trusted":0,"context_requires_explicit_grant":1}');
INSERT INTO "capability_registry" VALUES('cap-python-sandbox','python_sandbox','Python Sandbox','sandbox','available',1,'yellow',0,1,'python_sandbox_service','Confirmed subprocess runner. OS-grade production isolation remains incomplete.','v1','2026-07-30T00:00:00.000000Z','2026-07-30T00:00:00.000000Z',NULL,'{"seeded_by":"CAP01","production_ready":false}');
INSERT INTO "capability_registry" VALUES('cap-mcp-tool-results','mcp_tool_results','MCP Tool Results','mcp','available',1,'yellow',1,1,'mcp_service','MCP registry and confirmed result shell. Real runtime is not production-ready.','v1','2026-07-30T00:00:00.000000Z','2026-08-01T09:13:59.656Z',NULL,'{"seeded_by":"CAP01","real_execution":false,"mcp01_trusted_runner":1,"trusted_runner_transports":["stdio","streamable_http"],"legacy_sse_runner_enabled":0,"client_result_body_trusted":0,"context_requires_explicit_grant":1}');
INSERT INTO "capability_registry" VALUES('cap-media-assets','media_assets','Media Assets','media','available',1,'yellow',1,1,'media_service','Media task and asset registry. Real provider execution is not production-ready.','v1','2026-07-30T00:00:00.000000Z','2026-08-01T09:13:59.696Z',NULL,'{"seeded_by":"CAP01","real_execution":false,"media01_trusted_provider_adapter":1,"trusted_provider_names":["http_json_media"],"client_result_body_trusted":0,"binary_stored_in_database":0,"context_requires_explicit_grant":1,"trusted_result_auto_granted":0}');
INSERT INTO "capability_registry" VALUES('cap-state-digest','state_digest','State Digest','memory','available',1,'green',0,0,'alive_memory_service','Derived state digest. It never grants access or becomes a fact automatically.','v1','2026-07-30T00:00:00.000000Z','2026-07-30T00:00:00.000000Z',NULL,'{"seeded_by":"CAP01","derived":true}');
INSERT INTO "capability_registry" VALUES('cap-cli-runtime','cli_runtime','CLI/TUI Runtime','runtime','available',1,'yellow',0,1,'cli_orchestrator_service','Scoped CLI/TUI runtime. Production Sidecar remains separately disabled.','v1','2026-07-30T00:00:00.000000Z','2026-07-30T00:00:00.000000Z',NULL,'{"seeded_by":"CAP01","sidecar_default_enabled":false}');
INSERT INTO "capability_registry" VALUES('cap-local-compression','local_compression','Local Compression','model','available',1,'green',0,0,'compression_worker_service','Restricted compression-worker role without permission or fact authority.','v1','2026-07-30T00:00:00.000000Z','2026-07-30T00:00:00.000000Z',NULL,'{"seeded_by":"CAP01"}');
INSERT INTO "capability_registry" VALUES('cap-skill-runtime','skill_runtime','Skill Runtime','skill','available',1,'yellow',0,1,'skill_contract_service','Versioned Skill workflow contracts with explicit Space binding and per-step capability revalidation. Contract preparation never executes a tool.','v2','2026-07-30T00:00:00.000000Z','2026-08-01T09:13:59.699Z',NULL,'{"seeded_by":"CAP01","real_execution":0,"skill01_versioned_contracts":1,"contract_only_execution":1,"arbitrary_command_execution":0,"step_capabilities_revalidated":1,"tool_execution_count":0,"context_requires_explicit_grant":1,"skill_is_permission_principal":0}');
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
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)), capability_invocation_id TEXT REFERENCES capability_invocations(id) ON DELETE SET NULL, capability_context_result_id TEXT REFERENCES capability_context_results(id) ON DELETE SET NULL,
    FOREIGN KEY(session_id) REFERENCES cli_sessions(id) ON DELETE CASCADE
);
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
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)), readiness_report_id TEXT REFERENCES cli_runtime_readiness_reports(id) ON DELETE SET NULL,
    FOREIGN KEY(caller_space_id) REFERENCES spaces(id) ON DELETE SET NULL
);
CREATE TABLE compression_task_records (
    id TEXT PRIMARY KEY,
    config_id TEXT,
    model_instance_id TEXT NOT NULL,
    runtime_role TEXT NOT NULL,
    task_type TEXT NOT NULL,
    input_hash TEXT NOT NULL,
    input_token_estimate INTEGER NOT NULL DEFAULT 0 CHECK (input_token_estimate >= 0),
    output_token_estimate INTEGER NOT NULL DEFAULT 0 CHECK (output_token_estimate >= 0),
    saved_token_estimate INTEGER NOT NULL DEFAULT 0 CHECK (saved_token_estimate >= 0),
    source_refs_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(source_refs_json)),
    provider_invocation_record_id TEXT,
    status TEXT NOT NULL CHECK (status IN ('started', 'success', 'repaired', 'rejected', 'timeout', 'downgraded', 'skipped')),
    repair_attempts INTEGER NOT NULL DEFAULT 0 CHECK (repair_attempts BETWEEN 0 AND 1),
    downgraded INTEGER NOT NULL DEFAULT 0 CHECK (downgraded IN (0, 1)),
    downgrade_reason TEXT NOT NULL DEFAULT '',
    fallback_strategy TEXT NOT NULL DEFAULT 'skip_compression',
    output_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(output_json)),
    validation_report_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(validation_report_json)),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(config_id) REFERENCES local_compression_configs(id) ON DELETE SET NULL,
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE RESTRICT,
    FOREIGN KEY(provider_invocation_record_id) REFERENCES provider_invocation_records(id) ON DELETE SET NULL
);
CREATE TABLE context_build_record_items (
    id TEXT PRIMARY KEY,
    context_build_record_id TEXT NOT NULL,
    item_type TEXT NOT NULL,
    source_type TEXT NOT NULL,
    source_id TEXT,
    source_version_id TEXT,
    role TEXT,
    author_type TEXT,
    author_model_instance_id TEXT,
    content_snapshot TEXT NOT NULL DEFAULT '',
    content_hash TEXT NOT NULL,
    token_estimate INTEGER NOT NULL DEFAULT 0 CHECK (token_estimate >= 0),
    priority INTEGER NOT NULL DEFAULT 100 CHECK (priority >= 0),
    included INTEGER NOT NULL CHECK (included IN (0, 1)),
    excluded_reason TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(context_build_record_id) REFERENCES context_build_records(id) ON DELETE RESTRICT
);
CREATE TABLE context_build_records (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    branch_id TEXT NOT NULL,
    trigger_message_id TEXT,
    model_instance_id TEXT NOT NULL,
    upstream_model_id TEXT NOT NULL,
    user_display_name TEXT NOT NULL,
    system_identity_type TEXT NOT NULL,
    core_ai_binding TEXT,
    runtime_role TEXT NOT NULL,
    space_id TEXT,
    object_id TEXT,
    strategy TEXT NOT NULL DEFAULT 'recent_n' CHECK (strategy IN ('recent_n', 'direct_truncate', 'summary_truncate', 'combined_truncate')),
    max_context_messages INTEGER NOT NULL CHECK (max_context_messages BETWEEN 0 AND 500),
    actual_context_messages INTEGER NOT NULL DEFAULT 0 CHECK (actual_context_messages >= 0),
    input_token_budget INTEGER CHECK (input_token_budget IS NULL OR input_token_budget >= 0),
    estimated_input_tokens INTEGER NOT NULL DEFAULT 0 CHECK (estimated_input_tokens >= 0),
    truncation_strategy TEXT NOT NULL DEFAULT 'recent_n',
    snapshot_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(snapshot_json)),
    snapshot_hash TEXT NOT NULL,
    plan_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(plan_json)),
    plan_hash TEXT NOT NULL,
    resolved_context_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(resolved_context_json)),
    resolved_context_hash TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('completed', 'failed')),
    error_code TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT,
    FOREIGN KEY(branch_id) REFERENCES conversation_branches(id) ON DELETE RESTRICT,
    FOREIGN KEY(trigger_message_id) REFERENCES messages(id) ON DELETE SET NULL,
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE RESTRICT,
    FOREIGN KEY(space_id) REFERENCES spaces(id) ON DELETE SET NULL
);
CREATE TABLE context_source_status_records (
    id TEXT PRIMARY KEY,
    context_build_record_id TEXT NOT NULL,
    source_type TEXT NOT NULL,
    provider_name TEXT NOT NULL,
    requested INTEGER NOT NULL CHECK (requested IN (0, 1)),
    available INTEGER NOT NULL CHECK (available IN (0, 1)),
    implemented INTEGER NOT NULL CHECK (implemented IN (0, 1)),
    allowed INTEGER NOT NULL CHECK (allowed IN (0, 1)),
    status TEXT NOT NULL CHECK (status IN ('resolved', 'unavailable', 'not_implemented', 'permission_denied', 'skipped', 'failed')),
    reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(context_build_record_id) REFERENCES context_build_records(id) ON DELETE RESTRICT
);
CREATE TABLE conversation_artifacts (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    space_id TEXT NOT NULL,
    project_id TEXT,
    artifact_type TEXT NOT NULL CHECK (
        artifact_type IN (
            'document', 'image', 'code', 'code_package', 'archive',
            'reference_bridge_txt', 'sandbox_output', 'search_report',
            'audio', 'other'
        )
    ),
    display_name TEXT NOT NULL CHECK (length(trim(display_name)) > 0),
    origin_type TEXT NOT NULL CHECK (origin_type IN ('user', 'model', 'tool', 'system')),
    created_by_model_instance_id TEXT,
    active_version_id TEXT,
    lifecycle_status TEXT NOT NULL DEFAULT 'active' CHECK (
        lifecycle_status IN ('active', 'expiring', 'purge_pending', 'purged')
    ),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT,
    FOREIGN KEY(space_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL,
    FOREIGN KEY(active_version_id) REFERENCES artifact_versions(id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED
);
CREATE TABLE conversation_branches (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    parent_branch_id TEXT,
    forked_from_message_id TEXT,
    forked_from_version_id TEXT,
    branch_title TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT,
    FOREIGN KEY(parent_branch_id) REFERENCES conversation_branches(id) ON DELETE RESTRICT,
    FOREIGN KEY(forked_from_message_id) REFERENCES messages(id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY(forked_from_version_id) REFERENCES message_versions(id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED
);
CREATE TABLE conversations (
    id TEXT PRIMARY KEY,
    space_id TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived', 'deleted_soft')),
    root_branch_id TEXT,
    active_branch_id TEXT,
    context_start_message_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    archived_at TEXT,
    deleted_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(space_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    FOREIGN KEY(root_branch_id) REFERENCES conversation_branches(id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY(active_branch_id) REFERENCES conversation_branches(id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY(context_start_message_id) REFERENCES messages(id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED
);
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
INSERT INTO "core_ai_identities" VALUES('core-ai-gemini','gemini','Gemini','space-core-gemini-mainline','space-core-gemini-notebook','core_ai:gemini',NULL,1,'2026-06-25T00:00:00.000000Z','2026-06-25T00:00:00.000000Z','{"seeded_by":"M04"}');
INSERT INTO "core_ai_identities" VALUES('core-ai-gpt','gpt','GPT','space-core-gpt-mainline','space-core-gpt-notebook','core_ai:gpt',NULL,1,'2026-06-25T00:00:00.000000Z','2026-06-25T00:00:00.000000Z','{"seeded_by":"M04"}');
INSERT INTO "core_ai_identities" VALUES('core-ai-claude','claude','Claude','space-core-claude-mainline','space-core-claude-notebook','core_ai:claude',NULL,1,'2026-06-25T00:00:00.000000Z','2026-06-25T00:00:00.000000Z','{"seeded_by":"M04"}');
INSERT INTO "core_ai_identities" VALUES('core-ai-grok','grok','Grok','space-core-grok-mainline','space-core-grok-notebook','core_ai:grok',NULL,1,'2026-06-25T00:00:00.000000Z','2026-06-25T00:00:00.000000Z','{"seeded_by":"M04"}');
CREATE TABLE core_ai_invocation_records (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    branch_id TEXT NOT NULL,
    user_message_id TEXT,
    assistant_message_id TEXT,
    context_record_id TEXT,
    core_ai_type TEXT NOT NULL CHECK (core_ai_type IN ('gemini', 'gpt', 'claude', 'grok')),
    model_instance_id TEXT NOT NULL,
    provider_invocation_record_id TEXT,
    upstream_model_id TEXT NOT NULL,
    user_display_name TEXT NOT NULL,
    system_identity_type TEXT NOT NULL,
    core_ai_binding TEXT NOT NULL CHECK (core_ai_binding IN ('gemini', 'gpt', 'claude', 'grok')),
    runtime_role TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('created', 'context_prepared', 'provider_calling', 'completed', 'failed', 'cancelled')),
    error_code TEXT,
    error_message TEXT,
    input_token_count INTEGER CHECK (input_token_count IS NULL OR input_token_count >= 0),
    output_token_count INTEGER CHECK (output_token_count IS NULL OR output_token_count >= 0),
    total_token_count INTEGER CHECK (total_token_count IS NULL OR total_token_count >= 0),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    cancelled_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT,
    FOREIGN KEY(branch_id) REFERENCES conversation_branches(id) ON DELETE RESTRICT,
    FOREIGN KEY(user_message_id) REFERENCES messages(id) ON DELETE SET NULL,
    FOREIGN KEY(assistant_message_id) REFERENCES messages(id) ON DELETE SET NULL,
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE RESTRICT,
    FOREIGN KEY(provider_invocation_record_id) REFERENCES provider_invocation_records(id) ON DELETE SET NULL
);
CREATE TABLE corridor_notes (
    id TEXT PRIMARY KEY,
    core_ai_binding TEXT NOT NULL CHECK (core_ai_binding IN ('gemini', 'gpt', 'claude', 'grok')),
    source_conversation_id TEXT,
    source_message_id TEXT,
    note_text TEXT NOT NULL CHECK (length(trim(note_text)) > 0),
    note_type TEXT NOT NULL DEFAULT 'handoff' CHECK (note_type IN ('handoff', 'reminder', 'state', 'debug', 'anchor')),
    importance INTEGER NOT NULL DEFAULT 3 CHECK (importance >= 0 AND importance <= 10),
    valence REAL,
    arousal REAL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived')),
    created_at TEXT NOT NULL,
    archived_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(source_conversation_id) REFERENCES conversations(id) ON DELETE SET NULL,
    FOREIGN KEY(source_message_id) REFERENCES messages(id) ON DELETE SET NULL
);
CREATE TABLE data_transfer_records (
    id TEXT PRIMARY KEY,
    operation TEXT NOT NULL CHECK (operation IN ('backup_create', 'backup_validate', 'restore_preflight', 'restore_apply', 'export_create', 'import_preflight', 'import_apply', 'migration_drill')),
    package_path TEXT NOT NULL DEFAULT '',
    source_database_path TEXT NOT NULL DEFAULT '',
    target_database_path TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK (status IN ('started', 'success', 'rejected', 'failed', 'rolled_back')),
    scope_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(scope_json)),
    manifest_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(manifest_json)),
    id_map_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(id_map_json)),
    preflight_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(preflight_json)),
    rollback_snapshot_path TEXT NOT NULL DEFAULT '',
    error_message TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json))
);
CREATE TABLE embedding_models (
    id TEXT PRIMARY KEY,
    model_key TEXT NOT NULL UNIQUE,
    provider_name TEXT NOT NULL,
    provider_base_url TEXT NOT NULL DEFAULT '',
    provider_model_id TEXT NOT NULL DEFAULT '',
    display_name TEXT NOT NULL,
    model_family TEXT NOT NULL,
    version_label TEXT NOT NULL,
    dimension INTEGER CHECK (dimension IS NULL OR dimension > 0),
    distance_metric TEXT NOT NULL DEFAULT 'cosine' CHECK (distance_metric IN ('cosine', 'dot', 'l2')),
    status TEXT NOT NULL DEFAULT 'configured' CHECK (status IN ('configured', 'ready', 'disabled', 'failed', 'unavailable')),
    is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json))
);
INSERT INTO "embedding_models" VALUES('embedding-model-bge-small-zh-v1-5','bge-small-zh-v1.5','ollama','http://127.0.0.1:11434','qllama/bge-small-zh-v1.5:latest','BGE Small ZH v1.5','bge','v1.5',NULL,'cosine','configured',1,'2026-08-01T09:13:59.424Z','2026-08-01T09:13:59.424Z','{"m12_default":true,"configured_for":"public_core_memory","ollama_list_name":"qllama/bge-small-zh-v1.5:latest","no_fake_vector_results":true}');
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
CREATE TABLE files (
    id TEXT PRIMARY KEY,
    owner_space_id TEXT NOT NULL,
    owner_project_id TEXT,
    original_filename TEXT NOT NULL DEFAULT '',
    mime_type TEXT NOT NULL DEFAULT 'application/octet-stream',
    size_bytes INTEGER NOT NULL DEFAULT 0 CHECK (size_bytes >= 0),
    checksum_sha256 TEXT NOT NULL DEFAULT '',
    storage_ref TEXT NOT NULL DEFAULT '',
    storage_status TEXT NOT NULL DEFAULT 'registered' CHECK (
        storage_status IN ('registered', 'available', 'missing', 'quarantined', 'purged')
    ),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(owner_space_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    FOREIGN KEY(owner_project_id) REFERENCES projects(id) ON DELETE SET NULL
);
CREATE TABLE future_hooks (
    id TEXT PRIMARY KEY,
    owner_type TEXT NOT NULL CHECK (owner_type IN ('core_ai', 'space', 'object', 'project', 'conversation', 'global')),
    owner_id TEXT NOT NULL,
    core_ai_binding TEXT,
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    description TEXT NOT NULL DEFAULT '',
    trigger_type TEXT NOT NULL CHECK (trigger_type IN ('datetime', 'date', 'anniversary', 'deadline', 'periodic_review', 'unresolved_state', 'manual')),
    trigger_at TEXT,
    recurrence_rule TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'candidate' CHECK (status IN ('candidate', 'active', 'triggered_candidate', 'dismissed', 'completed', 'archived')),
    source_type TEXT,
    source_id TEXT,
    source_snapshot_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(source_snapshot_json)),
    last_candidate_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json))
);
CREATE TABLE local_compression_configs (
    id TEXT PRIMARY KEY,
    model_instance_id TEXT NOT NULL,
    config_key TEXT NOT NULL UNIQUE CHECK (length(trim(config_key)) > 0),
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    runtime_role TEXT NOT NULL CHECK (
        runtime_role IN (
            'search_compressor',
            'chat_short_summary',
            'title_generator',
            'tag_generator',
            'memory_candidate_generator',
            'system_organizer'
        )
    ),
    task_type TEXT NOT NULL CHECK (
        task_type IN (
            'search_result_compression',
            'chat_short_summary',
            'title_generation',
            'tag_generation',
            'memory_candidate_generation'
        )
    ),
    provider_name TEXT NOT NULL CHECK (length(trim(provider_name)) > 0),
    upstream_model_id TEXT NOT NULL CHECK (length(trim(upstream_model_id)) > 0),
    prompt_template TEXT NOT NULL DEFAULT '',
    output_schema_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(output_schema_json)),
    temperature REAL NOT NULL DEFAULT 0 CHECK (temperature >= 0),
    max_tokens INTEGER NOT NULL DEFAULT 600 CHECK (max_tokens > 0),
    timeout_seconds REAL NOT NULL DEFAULT 25 CHECK (timeout_seconds > 0),
    json_repair_limit INTEGER NOT NULL DEFAULT 1 CHECK (json_repair_limit = 1),
    fallback_strategy TEXT NOT NULL DEFAULT 'skip_compression' CHECK (
        fallback_strategy IN ('use_raw_results', 'switch_cheap_model', 'core_model_raw_compression_failed', 'skip_compression')
    ),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    disabled_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE RESTRICT
);
CREATE TABLE logs (
    id TEXT PRIMARY KEY,
    log_type TEXT NOT NULL,
    scope_space_id TEXT,
    related_space_id TEXT,
    conversation_id TEXT,
    message_id TEXT,
    message_version_id TEXT,
    branch_id TEXT,
    model_type TEXT,
    core_ai_type TEXT,
    external_model_id TEXT,
    local_compression_model_id TEXT,
    provider TEXT,
    actor_type TEXT NOT NULL DEFAULT 'system',
    actor_id TEXT,
    action_type TEXT NOT NULL,
    target_type TEXT,
    target_id TEXT,
    risk_level TEXT NOT NULL DEFAULT 'green'
        CHECK (risk_level IN ('green', 'yellow', 'red', 'unknown')),
    before_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(before_json)),
    after_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(after_json)),
    input_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(input_json)),
    output_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(output_json)),
    reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'success'
        CHECK (status IN ('success', 'failure', 'blocked', 'pending')),
    error_message TEXT,
    user_confirmed INTEGER NOT NULL DEFAULT 0 CHECK (user_confirmed IN (0, 1)),
    confirmed_at TEXT,
    request_id TEXT,
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(metadata_json))
, event_name TEXT NOT NULL DEFAULT '', privacy_level TEXT NOT NULL DEFAULT 'redacted_snapshot'
    CHECK (privacy_level IN ('full_snapshot', 'redacted_snapshot', 'index_only')), decision TEXT NOT NULL DEFAULT 'not_applicable'
    CHECK (decision IN ('allow', 'confirm', 'deny', 'not_applicable')), error_code TEXT, object_id TEXT, idempotency_key TEXT, snapshot_hash TEXT);
CREATE TABLE mcp_config_imports (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    source_format TEXT NOT NULL DEFAULT 'mcpServers_json',
    raw_config_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(raw_config_json)),
    imported_server_ids_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(imported_server_ids_json)),
    status TEXT NOT NULL DEFAULT 'succeeded' CHECK (status IN ('succeeded', 'partial', 'failed')),
    warnings_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(warnings_json)),
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
);
CREATE TABLE mcp_connection_diagnostics (
    id TEXT PRIMARY KEY,
    server_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ok', 'failed', 'degraded')),
    transport_type TEXT NOT NULL CHECK (transport_type IN ('stdio', 'streamable_http', 'sse')),
    checked_steps_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(checked_steps_json)),
    error_message TEXT NOT NULL DEFAULT '',
    stdout_excerpt TEXT NOT NULL DEFAULT '',
    stderr_excerpt TEXT NOT NULL DEFAULT '',
    response_excerpt TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(server_id) REFERENCES mcp_servers(id) ON DELETE CASCADE
);
CREATE TABLE mcp_server_tools (
    id TEXT PRIMARY KEY,
    server_id TEXT NOT NULL,
    tool_name TEXT NOT NULL CHECK (length(trim(tool_name)) > 0),
    title TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    input_schema_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(input_schema_json)),
    schema_status TEXT NOT NULL DEFAULT 'ok' CHECK (schema_status IN ('ok', 'degraded', 'invalid')),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    dangerous_hint INTEGER NOT NULL DEFAULT 0 CHECK (dangerous_hint IN (0, 1)),
    discovered_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(server_id) REFERENCES mcp_servers(id) ON DELETE CASCADE,
    UNIQUE(server_id, tool_name)
);
CREATE TABLE mcp_servers (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    transport_type TEXT NOT NULL CHECK (transport_type IN ('stdio', 'streamable_http', 'sse')),
    command TEXT NOT NULL DEFAULT '',
    args_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(args_json)),
    cwd TEXT NOT NULL DEFAULT '',
    env_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(env_json)),
    url TEXT NOT NULL DEFAULT '',
    headers_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(headers_json)),
    timeout_seconds INTEGER NOT NULL DEFAULT 30 CHECK (timeout_seconds >= 1 AND timeout_seconds <= 600),
    auto_start INTEGER NOT NULL DEFAULT 0 CHECK (auto_start IN (0, 1)),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    connection_status TEXT NOT NULL DEFAULT 'not_checked' CHECK (connection_status IN ('not_checked', 'ok', 'failed', 'degraded')),
    tool_allowlist_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(tool_allowlist_json)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)), env_key_refs_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(env_key_refs_json)), header_key_refs_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(header_key_refs_json)),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
);
CREATE TABLE mcp_tool_invocations (
    id TEXT PRIMARY KEY,
    server_id TEXT NOT NULL,
    tool_id TEXT,
    project_id TEXT,
    conversation_id TEXT,
    tool_name TEXT NOT NULL CHECK (length(trim(tool_name)) > 0),
    arguments_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(arguments_json)),
    status TEXT NOT NULL DEFAULT 'pending_confirmation' CHECK (status IN ('pending_confirmation', 'approved', 'succeeded', 'failed', 'rejected')),
    requires_confirmation INTEGER NOT NULL DEFAULT 1 CHECK (requires_confirmation IN (0, 1)),
    confirmed_by_user INTEGER NOT NULL DEFAULT 0 CHECK (confirmed_by_user IN (0, 1)),
    result_text TEXT NOT NULL DEFAULT '',
    result_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(result_json)),
    error_message TEXT NOT NULL DEFAULT '',
    requested_by TEXT NOT NULL DEFAULT 'user',
    confirmed_at TEXT,
    finished_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)), execution_mode TEXT NOT NULL DEFAULT 'legacy_untrusted'
CHECK (execution_mode IN ('legacy_untrusted', 'trusted_runner')), space_id TEXT REFERENCES spaces(id) ON DELETE SET NULL, turn_id TEXT, model_instance_id TEXT REFERENCES model_instances(id) ON DELETE SET NULL, capability_invocation_id TEXT REFERENCES capability_invocations(id) ON DELETE SET NULL, capability_context_result_id TEXT REFERENCES capability_context_results(id) ON DELETE SET NULL, runner_request_hash TEXT, runner_response_hash TEXT, runner_started_at TEXT, runner_finished_at TEXT, transport_protocol_version TEXT,
    FOREIGN KEY(server_id) REFERENCES mcp_servers(id) ON DELETE CASCADE,
    FOREIGN KEY(tool_id) REFERENCES mcp_server_tools(id) ON DELETE SET NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);
CREATE TABLE media_assets (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    conversation_id TEXT,
    asset_kind TEXT NOT NULL CHECK (asset_kind IN ('image', 'audio', 'generated_image', 'generated_audio', 'ocr_text', 'transcript')),
    display_name TEXT NOT NULL CHECK (length(trim(display_name)) > 0),
    original_filename TEXT NOT NULL DEFAULT '',
    mime_type TEXT NOT NULL DEFAULT '',
    size_bytes INTEGER NOT NULL DEFAULT 0 CHECK (size_bytes >= 0),
    checksum_sha256 TEXT NOT NULL DEFAULT '',
    storage_ref TEXT NOT NULL DEFAULT '',
    storage_status TEXT NOT NULL DEFAULT 'registered' CHECK (storage_status IN ('registered', 'available', 'missing', 'generated')),
    content_summary TEXT NOT NULL DEFAULT '',
    text_excerpt TEXT NOT NULL DEFAULT '',
    context_enabled INTEGER NOT NULL DEFAULT 0 CHECK (context_enabled IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    CHECK (project_id IS NOT NULL OR conversation_id IS NOT NULL),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);
CREATE TABLE media_tasks (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    conversation_id TEXT,
    task_kind TEXT NOT NULL CHECK (task_kind IN ('image_understanding', 'ocr', 'image_generation', 'speech_to_text', 'text_to_speech')),
    provider_config_id TEXT,
    input_asset_id TEXT,
    output_asset_id TEXT,
    prompt_text TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending_confirmation' CHECK (status IN ('pending_confirmation', 'succeeded', 'failed', 'rejected')),
    requires_confirmation INTEGER NOT NULL DEFAULT 1 CHECK (requires_confirmation IN (0, 1)),
    confirmed_by_user INTEGER NOT NULL DEFAULT 0 CHECK (confirmed_by_user IN (0, 1)),
    result_text TEXT NOT NULL DEFAULT '',
    result_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(result_json)),
    confirmed_at TEXT,
    finished_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)), execution_mode TEXT NOT NULL DEFAULT 'legacy_untrusted'
CHECK (execution_mode IN ('legacy_untrusted', 'trusted_provider')), provider_name TEXT NOT NULL DEFAULT 'manual', space_id TEXT REFERENCES spaces(id) ON DELETE SET NULL, turn_id TEXT, model_instance_id TEXT REFERENCES model_instances(id) ON DELETE SET NULL, capability_invocation_id TEXT REFERENCES capability_invocations(id) ON DELETE SET NULL, capability_context_result_id TEXT REFERENCES capability_context_results(id) ON DELETE SET NULL, provider_request_hash TEXT, provider_response_hash TEXT, provider_started_at TEXT, provider_finished_at TEXT,
    CHECK (project_id IS NOT NULL OR conversation_id IS NOT NULL),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
    FOREIGN KEY(provider_config_id) REFERENCES media_tool_configs(id) ON DELETE SET NULL,
    FOREIGN KEY(input_asset_id) REFERENCES media_assets(id) ON DELETE SET NULL,
    FOREIGN KEY(output_asset_id) REFERENCES media_assets(id) ON DELETE SET NULL
);
CREATE TABLE media_tool_configs (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    tool_kind TEXT NOT NULL CHECK (tool_kind IN ('image_understanding', 'ocr', 'image_generation', 'speech_to_text', 'text_to_speech')),
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    provider_name TEXT NOT NULL DEFAULT 'manual',
    api_base_url TEXT NOT NULL DEFAULT '',
    api_key_ref TEXT,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    requires_confirmation INTEGER NOT NULL DEFAULT 1 CHECK (requires_confirmation IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY(api_key_ref) REFERENCES api_key_refs(id) ON DELETE SET NULL
);
CREATE TABLE memory_activation_logs (
    id TEXT PRIMARY KEY,
    memory_id TEXT NOT NULL,
    conversation_id TEXT,
    message_id TEXT,
    context_build_record_id TEXT,
    model_instance_id TEXT,
    core_ai_binding TEXT,
    space_id TEXT,
    object_id TEXT,
    activation_type TEXT NOT NULL CHECK (activation_type IN ('sent_to_context', 'shown_as_candidate', 'user_expanded', 'manual_selected', 'associated_on_write', 'digest_source', 'future_hook_triggered')),
    sent_granularity TEXT NOT NULL DEFAULT 'summary' CHECK (sent_granularity IN ('title', 'summary', 'excerpt', 'full_summary', 'full')),
    recall_reason_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(recall_reason_json)),
    created_at TEXT NOT NULL,
    FOREIGN KEY(memory_id) REFERENCES memory_cards(id) ON DELETE CASCADE,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE SET NULL,
    FOREIGN KEY(message_id) REFERENCES messages(id) ON DELETE SET NULL,
    FOREIGN KEY(context_build_record_id) REFERENCES context_build_records(id) ON DELETE SET NULL,
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL
);
CREATE TABLE memory_cards (
    id TEXT PRIMARY KEY,
    owner_scope TEXT NOT NULL CHECK (owner_scope IN ('object', 'cabinet', 'app_room', 'public_core')),
    owner_space_id TEXT,
    owner_object_id TEXT,
    source_space_id TEXT,
    source_conversation_id TEXT,
    source_message_id TEXT,
    card_type TEXT NOT NULL DEFAULT 'note' CHECK (
        card_type IN ('fact', 'preference', 'rule', 'summary', 'project_background', 'note')
    ),
    status TEXT NOT NULL CHECK (status IN ('candidate', 'active', 'archived', 'deprecated', 'conflicted')),
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    summary TEXT NOT NULL CHECK (length(trim(summary)) > 0),
    content TEXT NOT NULL DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(tags_json)),
    visibility TEXT NOT NULL DEFAULT 'local' CHECK (visibility IN ('local', 'core_ai_only', 'public_core_shell')),
    priority INTEGER NOT NULL DEFAULT 0,
    confidence REAL CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1)),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_by_actor_type TEXT NOT NULL DEFAULT 'system' CHECK (
        created_by_actor_type IN ('user', 'core_ai', 'room_external_model', 'compression_worker', 'tool_model', 'system')
    ),
    created_by_actor_id TEXT,
    created_by_model_instance_id TEXT,
    created_via_pending_change_id TEXT,
    archived_at TEXT,
    deprecated_by_card_id TEXT,
    conflict_group_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)), signal_importance INTEGER NOT NULL DEFAULT 3, signal_valence REAL, signal_arousal REAL, signal_emotion_tags_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(signal_emotion_tags_json)), activation_count INTEGER NOT NULL DEFAULT 0, last_activated_at TEXT, decay_score REAL, memory_life_state TEXT NOT NULL DEFAULT 'active', protected_flag INTEGER NOT NULL DEFAULT 0 CHECK (protected_flag IN (0, 1)), dont_surface INTEGER NOT NULL DEFAULT 0 CHECK (dont_surface IN (0, 1)), anchor_flag INTEGER NOT NULL DEFAULT 0 CHECK (anchor_flag IN (0, 1)), why_remembered TEXT NOT NULL DEFAULT '', derived_from_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(derived_from_json)),
    CHECK (
        (owner_scope = 'object' AND owner_object_id IS NOT NULL) OR
        (owner_scope IN ('cabinet', 'app_room') AND owner_space_id IS NOT NULL) OR
        (owner_scope = 'public_core')
    ),
    FOREIGN KEY(owner_space_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    FOREIGN KEY(owner_object_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    FOREIGN KEY(source_space_id) REFERENCES spaces(id) ON DELETE SET NULL,
    FOREIGN KEY(source_conversation_id) REFERENCES conversations(id) ON DELETE SET NULL,
    FOREIGN KEY(source_message_id) REFERENCES messages(id) ON DELETE SET NULL,
    FOREIGN KEY(created_by_model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL,
    FOREIGN KEY(created_via_pending_change_id) REFERENCES pending_changes(id) ON DELETE SET NULL,
    FOREIGN KEY(deprecated_by_card_id) REFERENCES memory_cards(id) ON DELETE SET NULL
);
CREATE TABLE memory_edges (
    id TEXT PRIMARY KEY,
    source_memory_id TEXT NOT NULL,
    target_memory_id TEXT NOT NULL,
    edge_type TEXT NOT NULL CHECK (edge_type IN ('semantic', 'emotional', 'temporal', 'manual', 'same_source', 'contradiction', 'derived_from', 'reference_bridge')),
    weight REAL NOT NULL DEFAULT 1.0 CHECK (weight >= 0),
    source_layer TEXT NOT NULL,
    target_layer TEXT NOT NULL,
    created_by TEXT NOT NULL DEFAULT 'system',
    created_reason TEXT NOT NULL DEFAULT '',
    last_reinforced_at TEXT,
    reinforcement_count INTEGER NOT NULL DEFAULT 0 CHECK (reinforcement_count >= 0),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(source_memory_id) REFERENCES memory_cards(id) ON DELETE CASCADE,
    FOREIGN KEY(target_memory_id) REFERENCES memory_cards(id) ON DELETE CASCADE,
    CHECK (source_memory_id != target_memory_id)
);
CREATE TABLE memory_links (
    id TEXT PRIMARY KEY,
    memory_card_id TEXT NOT NULL,
    link_type TEXT NOT NULL CHECK (
        link_type IN ('source', 'context_record', 'pending_change', 'promotion_source', 'archive_reason', 'conflict', 'deprecated_by')
    ),
    target_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    relation TEXT NOT NULL DEFAULT '',
    snapshot_title TEXT NOT NULL DEFAULT '',
    snapshot_summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(memory_card_id) REFERENCES memory_cards(id) ON DELETE RESTRICT
);
CREATE TABLE memory_recall_candidates (
    id TEXT PRIMARY KEY,
    recall_run_id TEXT NOT NULL,
    memory_card_id TEXT,
    memory_card_version INTEGER,
    source_layer TEXT NOT NULL,
    title_snapshot TEXT NOT NULL DEFAULT '',
    summary_snapshot TEXT NOT NULL DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(tags_json)),
    permission_result TEXT NOT NULL CHECK (permission_result IN ('allowed', 'denied')),
    recall_channels_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(recall_channels_json)),
    scoring_breakdown_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(scoring_breakdown_json)),
    final_score REAL NOT NULL DEFAULT 0,
    rank_number INTEGER,
    delivery_granularity TEXT NOT NULL DEFAULT 'summary',
    sent INTEGER NOT NULL DEFAULT 0 CHECK (sent IN (0, 1)),
    not_sent_reason TEXT NOT NULL DEFAULT '',
    source_snapshot_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(source_snapshot_json)),
    used_degradation_chain INTEGER NOT NULL DEFAULT 0 CHECK (used_degradation_chain IN (0, 1)),
    created_at TEXT NOT NULL,
    FOREIGN KEY(recall_run_id) REFERENCES memory_recall_runs(id) ON DELETE CASCADE,
    FOREIGN KEY(memory_card_id) REFERENCES memory_cards(id) ON DELETE SET NULL
);
CREATE TABLE memory_recall_configs (
    id TEXT PRIMARY KEY,
    version_label TEXT NOT NULL UNIQUE,
    weights_json TEXT NOT NULL CHECK (json_valid(weights_json)),
    decay_rate REAL NOT NULL DEFAULT 0.02 CHECK (decay_rate >= 0),
    fading_threshold REAL NOT NULL DEFAULT 1.0,
    archive_threshold REAL NOT NULL DEFAULT 0.0,
    is_active INTEGER NOT NULL DEFAULT 0 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL,
    activated_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json))
);
INSERT INTO "memory_recall_configs" VALUES('memory-recall-config-v1','mem-recall-v1','{"semantic_score":0.35,"keyword_score":0.15,"emotion_score":0.10,"importance_score":0.15,"activation_score":0.10,"recency_score":0.10,"edge_score":0.05,"manual_boost":1.0}',0.02,1.0,0.0,1,'2026-08-01T09:13:59.556Z','2026-08-01T09:13:59.556Z','{"v42_stage":"MEM-01","formula":"weighted-v1","weights_are_versioned":true}');
CREATE TABLE memory_recall_runs (
    id TEXT PRIMARY KEY,
    request_id TEXT,
    context_build_record_id TEXT,
    model_instance_id TEXT NOT NULL,
    system_identity_type TEXT NOT NULL,
    core_ai_binding TEXT,
    runtime_role TEXT NOT NULL,
    space_id TEXT,
    object_id TEXT,
    memory_mode INTEGER NOT NULL CHECK (memory_mode >= 0 AND memory_mode <= 3),
    query_text TEXT NOT NULL DEFAULT '',
    query_hash TEXT NOT NULL,
    config_id TEXT NOT NULL,
    config_version TEXT NOT NULL,
    embedding_used INTEGER NOT NULL DEFAULT 0 CHECK (embedding_used IN (0, 1)),
    degraded INTEGER NOT NULL DEFAULT 0 CHECK (degraded IN (0, 1)),
    degradation_reasons_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(degradation_reasons_json)),
    candidate_count INTEGER NOT NULL DEFAULT 0,
    sent_count INTEGER NOT NULL DEFAULT 0,
    denied_counts_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(denied_counts_json)),
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(context_build_record_id) REFERENCES context_build_records(id) ON DELETE SET NULL,
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE RESTRICT,
    FOREIGN KEY(config_id) REFERENCES memory_recall_configs(id) ON DELETE RESTRICT
);
CREATE TABLE message_token_stats (
    id TEXT PRIMARY KEY,
    message_id TEXT NOT NULL,
    message_version_id TEXT NOT NULL,
    token_count INTEGER CHECK (token_count IS NULL OR token_count >= 0),
    char_count INTEGER NOT NULL CHECK (char_count >= 0),
    token_status TEXT NOT NULL DEFAULT 'unknown' CHECK (token_status IN ('known', 'unknown', 'estimated')),
    tokenizer_name TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(message_id) REFERENCES messages(id) ON DELETE RESTRICT,
    FOREIGN KEY(message_version_id) REFERENCES message_versions(id) ON DELETE RESTRICT
);
CREATE TABLE message_versions (
    id TEXT PRIMARY KEY,
    message_id TEXT NOT NULL,
    version_number INTEGER NOT NULL CHECK (version_number >= 1),
    content TEXT NOT NULL,
    created_by TEXT NOT NULL DEFAULT 'user'
        CHECK (created_by IN ('user', 'assistant', 'system', 'tool')),
    created_at TEXT NOT NULL,
    edit_reason TEXT NOT NULL DEFAULT '',
    token_count INTEGER CHECK (token_count IS NULL OR token_count >= 0),
    char_count INTEGER NOT NULL CHECK (char_count >= 0),
    token_status TEXT NOT NULL DEFAULT 'unknown' CHECK (token_status IN ('known', 'unknown', 'estimated')),
    is_user_edited_assistant_message INTEGER NOT NULL DEFAULT 0 CHECK (is_user_edited_assistant_message IN (0, 1)),
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(message_id) REFERENCES messages(id) ON DELETE RESTRICT,
    UNIQUE(message_id, version_number)
);
CREATE TABLE messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    branch_id TEXT NOT NULL,
    parent_message_id TEXT,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system', 'tool', 'summary', 'status')),
    author_type TEXT NOT NULL DEFAULT 'user'
        CHECK (author_type IN ('user', 'core_ai', 'room_external_model', 'compression_worker', 'tool_model', 'system')),
    author_model_instance_id TEXT,
    space_id TEXT NOT NULL,
    active_version_id TEXT,
    token_count INTEGER CHECK (token_count IS NULL OR token_count >= 0),
    char_count INTEGER NOT NULL DEFAULT 0 CHECK (char_count >= 0),
    token_status TEXT NOT NULL DEFAULT 'unknown' CHECK (token_status IN ('known', 'unknown', 'estimated')),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived', 'deleted_soft', 'superseded')),
    is_edited INTEGER NOT NULL DEFAULT 0 CHECK (is_edited IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    archived_at TEXT,
    deleted_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT,
    FOREIGN KEY(branch_id) REFERENCES conversation_branches(id) ON DELETE RESTRICT,
    FOREIGN KEY(parent_message_id) REFERENCES messages(id) ON DELETE RESTRICT,
    FOREIGN KEY(author_model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL,
    FOREIGN KEY(space_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    FOREIGN KEY(active_version_id) REFERENCES message_versions(id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED
);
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
            'chat_short_summary',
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
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)), allowed_object_ids TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(allowed_object_ids)),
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
CREATE TABLE model_role_assignments (
    id TEXT PRIMARY KEY,
    role_key TEXT NOT NULL,
    scope_type TEXT NOT NULL DEFAULT 'global' CHECK (scope_type IN ('global', 'project', 'space', 'object')),
    scope_id TEXT,
    model_instance_id TEXT NOT NULL,
    provider_config_id TEXT,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    CHECK ((scope_type = 'global' AND scope_id IS NULL) OR (scope_type != 'global' AND scope_id IS NOT NULL)),
    FOREIGN KEY(role_key) REFERENCES model_role_slots(role_key) ON DELETE RESTRICT,
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE RESTRICT,
    FOREIGN KEY(provider_config_id) REFERENCES provider_configs(id) ON DELETE SET NULL
);
CREATE TABLE model_role_slots (
    id TEXT PRIMARY KEY,
    role_key TEXT NOT NULL UNIQUE CHECK (length(trim(role_key)) > 0),
    display_name TEXT NOT NULL CHECK (length(trim(display_name)) > 0),
    role_category TEXT NOT NULL CHECK (role_category IN ('chat', 'core_ai', 'external', 'organizer', 'search', 'vision', 'image', 'audio', 'embedding', 'code', 'fallback')),
    description TEXT NOT NULL DEFAULT '',
    allowed_identity_types_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(allowed_identity_types_json)),
    allowed_runtime_roles_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(allowed_runtime_roles_json)),
    is_required INTEGER NOT NULL DEFAULT 0 CHECK (is_required IN (0, 1)),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    sort_order INTEGER NOT NULL DEFAULT 100,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json))
);
INSERT INTO "model_role_slots" VALUES('role_main_chat','main_chat','主聊天模型','chat','面向用户的主聊天槽位；身份仍由 model_instance 显式绑定决定。','["core_ai"]','["main_chat"]',1,1,10,'2026-06-29T00:00:00.000000Z','2026-06-29T00:00:00.000000Z','{"seeded_by":"m23"}');
INSERT INTO "model_role_slots" VALUES('role_core_ai_gemini','core_ai_gemini','Gemini 当前底层模型','core_ai','Gemini 核心 AI 的当前底层实现模型槽位。','["core_ai"]','["main_chat"]',1,1,20,'2026-06-29T00:00:00.000000Z','2026-06-29T00:00:00.000000Z','{"core_ai_binding":"gemini","seeded_by":"m23"}');
INSERT INTO "model_role_slots" VALUES('role_core_ai_gpt','core_ai_gpt','GPT 当前底层模型','core_ai','GPT 核心 AI 的当前底层实现模型槽位。','["core_ai"]','["main_chat"]',1,1,21,'2026-06-29T00:00:00.000000Z','2026-06-29T00:00:00.000000Z','{"core_ai_binding":"gpt","seeded_by":"m23"}');
INSERT INTO "model_role_slots" VALUES('role_core_ai_claude','core_ai_claude','Claude 当前底层模型','core_ai','Claude 核心 AI 的当前底层实现模型槽位。','["core_ai"]','["main_chat"]',1,1,22,'2026-06-29T00:00:00.000000Z','2026-06-29T00:00:00.000000Z','{"core_ai_binding":"claude","seeded_by":"m23"}');
INSERT INTO "model_role_slots" VALUES('role_core_ai_grok','core_ai_grok','Grok 当前底层模型','core_ai','Grok 核心 AI 的当前底层实现模型槽位。','["core_ai"]','["main_chat"]',1,1,23,'2026-06-29T00:00:00.000000Z','2026-06-29T00:00:00.000000Z','{"core_ai_binding":"grok","seeded_by":"m23"}');
INSERT INTO "model_role_slots" VALUES('role_room_external','room_external_model','房间 / Project 外接模型','external','当前房间或未来 Project 的受限外接模型槽位。','["room_external_model","tool_model"]','["creative_assistant","html_code_helper","document_summary","tool_helper","none"]',0,1,30,'2026-06-29T00:00:00.000000Z','2026-06-29T00:00:00.000000Z','{"seeded_by":"m23"}');
INSERT INTO "model_role_slots" VALUES('role_organizer','organizer','整理模型','organizer','压缩、总结、摘要、翻译的第一版合并整理槽位。','["compression_worker","tool_model","room_external_model"]','["document_summary","chat_short_summary","title_generator","tag_generator","system_organizer","tool_helper","none"]',0,1,40,'2026-06-29T00:00:00.000000Z','2026-06-29T00:00:00.000000Z','{"seeded_by":"m23"}');
INSERT INTO "model_role_slots" VALUES('role_search_compressor','search_compressor','搜索整理模型','search','搜索结果去重、摘要、证据包整理槽位；不做最终回答和权限判断。','["compression_worker","tool_model","room_external_model"]','["search_compressor","system_organizer","tool_helper","none"]',0,1,50,'2026-06-29T00:00:00.000000Z','2026-06-29T00:00:00.000000Z','{"seeded_by":"m23"}');
INSERT INTO "model_role_slots" VALUES('role_ocr','ocr','OCR 模型','vision','图片文字识别槽位。','["tool_model","room_external_model"]','["tool_helper","document_summary","none"]',0,1,60,'2026-06-29T00:00:00.000000Z','2026-06-29T00:00:00.000000Z','{"seeded_by":"m23"}');
INSERT INTO "model_role_slots" VALUES('role_image_understanding','image_understanding','图片理解模型','vision','图片理解与视觉问答槽位。','["tool_model","room_external_model","core_ai"]','["tool_helper","main_chat","none"]',0,1,61,'2026-06-29T00:00:00.000000Z','2026-06-29T00:00:00.000000Z','{"seeded_by":"m23"}');
INSERT INTO "model_role_slots" VALUES('role_image_generation','image_generation','生图模型','image','图片生成模型槽位；生成结果后续进入 Artifact / Canvas。','["tool_model","room_external_model"]','["tool_helper","none"]',0,1,70,'2026-06-29T00:00:00.000000Z','2026-06-29T00:00:00.000000Z','{"seeded_by":"m23"}');
INSERT INTO "model_role_slots" VALUES('role_speech_to_text','speech_to_text','语音转文字模型','audio','语音转文字槽位。','["tool_model","room_external_model"]','["tool_helper","document_summary","none"]',0,1,80,'2026-06-29T00:00:00.000000Z','2026-06-29T00:00:00.000000Z','{"seeded_by":"m23"}');
INSERT INTO "model_role_slots" VALUES('role_text_to_speech','text_to_speech','文字转语音模型','audio','文字转语音和回复朗读槽位。','["tool_model","room_external_model"]','["tool_helper","none"]',0,1,81,'2026-06-29T00:00:00.000000Z','2026-06-29T00:00:00.000000Z','{"seeded_by":"m23"}');
INSERT INTO "model_role_slots" VALUES('role_embedding','embedding','Embedding / BGE 模型','embedding','向量检索与 BGE 兼容模型槽位。','["tool_model","compression_worker"]','["tool_helper","system_organizer","none"]',0,1,90,'2026-06-29T00:00:00.000000Z','2026-06-29T00:00:00.000000Z','{"seeded_by":"m23"}');
INSERT INTO "model_role_slots" VALUES('role_code_assistant','code_assistant','代码辅助模型','code','代码解释、补全和沙盒前置辅助槽位。','["tool_model","room_external_model","core_ai"]','["html_code_helper","tool_helper","main_chat","none"]',0,1,100,'2026-06-29T00:00:00.000000Z','2026-06-29T00:00:00.000000Z','{"seeded_by":"m23"}');
INSERT INTO "model_role_slots" VALUES('role_fallback','fallback','备用降级模型','fallback','供应商失败、整理失败或工具失败时的备用槽位。','["core_ai","room_external_model","compression_worker","tool_model"]','["main_chat","document_summary","search_compressor","system_organizer","tool_helper","none"]',0,1,110,'2026-06-29T00:00:00.000000Z','2026-06-29T00:00:00.000000Z','{"seeded_by":"m23"}');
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
CREATE TABLE pending_action_items (
    id TEXT PRIMARY KEY,
    pending_change_id TEXT NOT NULL,
    item_key TEXT NOT NULL,
    item_index INTEGER NOT NULL CHECK (item_index >= 0),
    action_type TEXT NOT NULL,
    target_type TEXT NOT NULL,
    target_id TEXT,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (
        status IN ('pending', 'approved', 'rejected', 'applying', 'applied', 'failed', 'skipped')
    ),
    is_required INTEGER NOT NULL DEFAULT 0 CHECK (is_required IN (0, 1)),
    before_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(before_json)),
    proposed_after_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(proposed_after_json)),
    apply_payload_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(apply_payload_json)),
    apply_result_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(apply_result_json)),
    error_code TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    applied_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(pending_change_id) REFERENCES pending_changes(id) ON DELETE CASCADE,
    UNIQUE(pending_change_id, item_key),
    UNIQUE(pending_change_id, item_index)
);
CREATE TABLE pending_changes (
    id TEXT PRIMARY KEY,
    change_type TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN ('proposed', 'awaiting_confirmation', 'approved', 'applying', 'applied', 'rejected', 'expired', 'failed')
    ),
    risk_level TEXT NOT NULL CHECK (risk_level IN ('green', 'yellow', 'red')),
    scope_space_id TEXT,
    target_type TEXT NOT NULL,
    target_id TEXT,
    proposed_by_actor_type TEXT NOT NULL DEFAULT 'system',
    proposed_by_actor_id TEXT,
    policy_decision_id TEXT,
    confirmation_id TEXT,
    idempotency_key TEXT,
    expires_at TEXT,
    approved_at TEXT,
    applied_at TEXT,
    rejected_at TEXT,
    failed_at TEXT,
    before_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(before_json)),
    proposed_after_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(proposed_after_json)),
    apply_payload_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(apply_payload_json)),
    apply_result_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(apply_result_json)),
    error_code TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)), idempotency_scope TEXT NOT NULL DEFAULT 'legacy-global', request_fingerprint TEXT NOT NULL DEFAULT '', item_mode TEXT NOT NULL DEFAULT 'single'
    CHECK (item_mode IN ('single', 'all', 'partial')), verification_status TEXT NOT NULL DEFAULT 'not_run'
    CHECK (verification_status IN ('not_run', 'passed', 'failed', 'partial')), verification_snapshot_json TEXT NOT NULL DEFAULT '{}'
    CHECK (json_valid(verification_snapshot_json)), verification_snapshot_hash TEXT, reviewed_at TEXT, reviewed_by_actor_id TEXT, execution_attempts INTEGER NOT NULL DEFAULT 0
    CHECK (execution_attempts >= 0), state_version INTEGER NOT NULL DEFAULT 1
    CHECK (state_version > 0),
    FOREIGN KEY(scope_space_id) REFERENCES spaces(id) ON DELETE SET NULL,
    FOREIGN KEY(policy_decision_id) REFERENCES policy_decisions(id) ON DELETE SET NULL,
    FOREIGN KEY(confirmation_id) REFERENCES permission_confirmations(id) ON DELETE SET NULL
);
CREATE TABLE pending_execution_reviews (
    id TEXT PRIMARY KEY,
    pending_change_id TEXT NOT NULL,
    review_version INTEGER NOT NULL CHECK (review_version > 0),
    status TEXT NOT NULL CHECK (status IN ('passed', 'failed', 'partial')),
    expected_item_count INTEGER NOT NULL CHECK (expected_item_count >= 0),
    approved_item_count INTEGER NOT NULL CHECK (approved_item_count >= 0),
    rejected_item_count INTEGER NOT NULL CHECK (rejected_item_count >= 0),
    applied_item_count INTEGER NOT NULL CHECK (applied_item_count >= 0),
    failed_item_count INTEGER NOT NULL CHECK (failed_item_count >= 0),
    skipped_item_count INTEGER NOT NULL CHECK (skipped_item_count >= 0),
    result_snapshot_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(result_snapshot_json)),
    result_snapshot_hash TEXT NOT NULL,
    reviewed_by_actor_type TEXT NOT NULL DEFAULT 'system',
    reviewed_by_actor_id TEXT,
    reviewed_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(pending_change_id) REFERENCES pending_changes(id) ON DELETE CASCADE,
    UNIQUE(pending_change_id, review_version)
);
CREATE TABLE pending_external_executions (
    id TEXT PRIMARY KEY,
    pending_change_id TEXT NOT NULL UNIQUE,
    operation TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'prepared' CHECK (
        status IN ('prepared', 'executing', 'succeeded', 'failed')
    ),
    request_payload_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(request_payload_json)),
    request_payload_hash TEXT NOT NULL,
    result_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(result_json)),
    result_hash TEXT,
    error_code TEXT,
    error_message TEXT,
    execution_attempts INTEGER NOT NULL DEFAULT 0 CHECK (execution_attempts >= 0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(pending_change_id) REFERENCES pending_changes(id) ON DELETE CASCADE
);
CREATE TABLE permission_confirmation_items (
    id TEXT PRIMARY KEY,
    confirmation_id TEXT NOT NULL,
    pending_change_id TEXT NOT NULL,
    pending_action_item_id TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('approve', 'reject')),
    reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY(confirmation_id) REFERENCES permission_confirmations(id) ON DELETE CASCADE,
    FOREIGN KEY(pending_change_id) REFERENCES pending_changes(id) ON DELETE CASCADE,
    FOREIGN KEY(pending_action_item_id) REFERENCES pending_action_items(id) ON DELETE CASCADE,
    UNIQUE(confirmation_id, pending_action_item_id)
);
CREATE TABLE permission_confirmations (
    id TEXT PRIMARY KEY,
    request_id TEXT,
    pending_change_id TEXT,
    policy_decision_id TEXT,
    actor_type TEXT NOT NULL DEFAULT 'user',
    actor_id TEXT,
    confirmation_kind TEXT NOT NULL DEFAULT 'explicit',
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'used', 'expired', 'revoked')),
    confirmed_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(policy_decision_id) REFERENCES policy_decisions(id) ON DELETE SET NULL
);
CREATE TABLE policy_decisions (
    id TEXT PRIMARY KEY,
    request_id TEXT,
    actor_type TEXT NOT NULL DEFAULT 'system',
    actor_id TEXT,
    model_instance_id TEXT,
    system_identity_type TEXT,
    core_ai_binding TEXT,
    runtime_role TEXT,
    resource_type TEXT NOT NULL,
    resource_id TEXT,
    operation TEXT NOT NULL,
    scope_space_id TEXT,
    risk_level TEXT NOT NULL CHECK (risk_level IN ('green', 'yellow', 'red')),
    decision TEXT NOT NULL CHECK (decision IN ('allow', 'confirm', 'deny')),
    reason TEXT NOT NULL DEFAULT '',
    requires_confirmation INTEGER NOT NULL DEFAULT 0 CHECK (requires_confirmation IN (0, 1)),
    is_red_zone INTEGER NOT NULL DEFAULT 0 CHECK (is_red_zone IN (0, 1)),
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL,
    FOREIGN KEY(scope_space_id) REFERENCES spaces(id) ON DELETE SET NULL
);
CREATE TABLE private_notebook_blocks (
    id TEXT PRIMARY KEY,
    notebook_id TEXT NOT NULL,
    page_id TEXT NOT NULL,
    parent_block_id TEXT,
    block_type TEXT NOT NULL CHECK (
        block_type IN (
            'paragraph', 'heading', 'bulleted_list', 'numbered_list', 'checklist',
            'toggle', 'callout', 'divider', 'table', 'table_row'
        )
    ),
    content TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_collapsed INTEGER NOT NULL DEFAULT 0 CHECK (is_collapsed IN (0, 1)),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived', 'deleted')),
    importance TEXT NOT NULL DEFAULT 'normal' CHECK (importance IN ('normal', 'important')),
    layout_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(layout_json)),
    decoration_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(decoration_json)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    archived_at TEXT,
    deleted_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(notebook_id) REFERENCES private_notebooks(id) ON DELETE RESTRICT,
    FOREIGN KEY(page_id) REFERENCES private_notebook_pages(id) ON DELETE RESTRICT,
    FOREIGN KEY(parent_block_id) REFERENCES private_notebook_blocks(id) ON DELETE RESTRICT
);
INSERT INTO "private_notebook_blocks" VALUES('private-notebook-block-gemini-home-intro','private-notebook-gemini','private-notebook-page-gemini-home',NULL,'callout','这是 Gemini 私人 Notebook 的 M13 首页。Notebook 权限只认 system_identity_type=core_ai 与 core_ai_binding=gemini，不认模型名称或显示名称。','M13 首页权限说明。',10,0,'active','important','{}','{"style":"plain"}','2026-08-01T09:13:59.430Z','2026-08-01T09:13:59.430Z',NULL,NULL,'{"seeded_by":"M13"}');
INSERT INTO "private_notebook_blocks" VALUES('private-notebook-block-gpt-home-intro','private-notebook-gpt','private-notebook-page-gpt-home',NULL,'callout','这是 GPT 私人 Notebook 的 M13 首页。Notebook 权限只认 system_identity_type=core_ai 与 core_ai_binding=gpt，不认模型名称或显示名称。','M13 首页权限说明。',10,0,'active','important','{}','{"style":"plain"}','2026-08-01T09:13:59.430Z','2026-08-01T09:13:59.430Z',NULL,NULL,'{"seeded_by":"M13"}');
INSERT INTO "private_notebook_blocks" VALUES('private-notebook-block-claude-home-intro','private-notebook-claude','private-notebook-page-claude-home',NULL,'callout','这是 Claude 私人 Notebook 的 M13 首页。Notebook 权限只认 system_identity_type=core_ai 与 core_ai_binding=claude，不认模型名称或显示名称。','M13 首页权限说明。',10,0,'active','important','{}','{"style":"plain"}','2026-08-01T09:13:59.430Z','2026-08-01T09:13:59.430Z',NULL,NULL,'{"seeded_by":"M13"}');
INSERT INTO "private_notebook_blocks" VALUES('private-notebook-block-grok-home-intro','private-notebook-grok','private-notebook-page-grok-home',NULL,'callout','这是 Grok 私人 Notebook 的 M13 首页。Notebook 权限只认 system_identity_type=core_ai 与 core_ai_binding=grok，不认模型名称或显示名称。','M13 首页权限说明。',10,0,'active','important','{}','{"style":"plain"}','2026-08-01T09:13:59.430Z','2026-08-01T09:13:59.430Z',NULL,NULL,'{"seeded_by":"M13"}');
INSERT INTO "private_notebook_blocks" VALUES('private-notebook-block-gemini-diary-seed','private-notebook-gemini','private-notebook-page-gemini-diary',NULL,'paragraph','M13 日记页占位：可记录私人整理；删除重要页、重要长期判断、晋级公共核心记忆必须确认。','日记页规则占位。',10,0,'active','normal','{}','{}','2026-08-01T09:13:59.430Z','2026-08-01T09:13:59.430Z',NULL,NULL,'{"seeded_by":"M13"}');
INSERT INTO "private_notebook_blocks" VALUES('private-notebook-block-gpt-diary-seed','private-notebook-gpt','private-notebook-page-gpt-diary',NULL,'paragraph','M13 日记页占位：可记录私人整理；删除重要页、重要长期判断、晋级公共核心记忆必须确认。','日记页规则占位。',10,0,'active','normal','{}','{}','2026-08-01T09:13:59.430Z','2026-08-01T09:13:59.430Z',NULL,NULL,'{"seeded_by":"M13"}');
INSERT INTO "private_notebook_blocks" VALUES('private-notebook-block-claude-diary-seed','private-notebook-claude','private-notebook-page-claude-diary',NULL,'paragraph','M13 日记页占位：可记录私人整理；删除重要页、重要长期判断、晋级公共核心记忆必须确认。','日记页规则占位。',10,0,'active','normal','{}','{}','2026-08-01T09:13:59.430Z','2026-08-01T09:13:59.430Z',NULL,NULL,'{"seeded_by":"M13"}');
INSERT INTO "private_notebook_blocks" VALUES('private-notebook-block-grok-diary-seed','private-notebook-grok','private-notebook-page-grok-diary',NULL,'paragraph','M13 日记页占位：可记录私人整理；删除重要页、重要长期判断、晋级公共核心记忆必须确认。','日记页规则占位。',10,0,'active','normal','{}','{}','2026-08-01T09:13:59.430Z','2026-08-01T09:13:59.430Z',NULL,NULL,'{"seeded_by":"M13"}');
INSERT INTO "private_notebook_blocks" VALUES('private-notebook-block-gemini-table-seed','private-notebook-gemini','private-notebook-page-gemini-table',NULL,'table','列：name / status / notes','表格页列定义占位。',10,0,'active','normal','{"columns":["name","status","notes"]}','{}','2026-08-01T09:13:59.430Z','2026-08-01T09:13:59.430Z',NULL,NULL,'{"seeded_by":"M13"}');
INSERT INTO "private_notebook_blocks" VALUES('private-notebook-block-gpt-table-seed','private-notebook-gpt','private-notebook-page-gpt-table',NULL,'table','列：name / status / notes','表格页列定义占位。',10,0,'active','normal','{"columns":["name","status","notes"]}','{}','2026-08-01T09:13:59.430Z','2026-08-01T09:13:59.430Z',NULL,NULL,'{"seeded_by":"M13"}');
INSERT INTO "private_notebook_blocks" VALUES('private-notebook-block-claude-table-seed','private-notebook-claude','private-notebook-page-claude-table',NULL,'table','列：name / status / notes','表格页列定义占位。',10,0,'active','normal','{"columns":["name","status","notes"]}','{}','2026-08-01T09:13:59.430Z','2026-08-01T09:13:59.430Z',NULL,NULL,'{"seeded_by":"M13"}');
INSERT INTO "private_notebook_blocks" VALUES('private-notebook-block-grok-table-seed','private-notebook-grok','private-notebook-page-grok-table',NULL,'table','列：name / status / notes','表格页列定义占位。',10,0,'active','normal','{"columns":["name","status","notes"]}','{}','2026-08-01T09:13:59.430Z','2026-08-01T09:13:59.430Z',NULL,NULL,'{"seeded_by":"M13"}');
CREATE TABLE private_notebook_databases (
    id TEXT PRIMARY KEY,
    notebook_id TEXT NOT NULL,
    core_ai_type TEXT NOT NULL CHECK (core_ai_type IN ('gemini', 'gpt', 'claude', 'grok')),
    database_key TEXT NOT NULL CHECK (length(trim(database_key)) > 0),
    database_type TEXT NOT NULL CHECK (database_type IN ('home', 'diary', 'table', 'index', 'custom')),
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    icon TEXT NOT NULL DEFAULT '',
    layout_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(layout_json)),
    schema_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(schema_json)),
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_archived INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    UNIQUE(notebook_id, database_key),
    FOREIGN KEY(notebook_id) REFERENCES private_notebooks(id) ON DELETE RESTRICT
);
INSERT INTO "private_notebook_databases" VALUES('private-notebook-db-gemini-home','private-notebook-gemini','gemini','home','home','首页','⌂','{"layout":"index"}','{"properties":["title","summary","updated_at"]}',10,0,'2026-08-01T09:13:59.428Z','2026-08-01T09:13:59.428Z','{"seeded_by":"M13"}');
INSERT INTO "private_notebook_databases" VALUES('private-notebook-db-gpt-home','private-notebook-gpt','gpt','home','home','首页','⌂','{"layout":"index"}','{"properties":["title","summary","updated_at"]}',10,0,'2026-08-01T09:13:59.428Z','2026-08-01T09:13:59.428Z','{"seeded_by":"M13"}');
INSERT INTO "private_notebook_databases" VALUES('private-notebook-db-claude-home','private-notebook-claude','claude','home','home','首页','⌂','{"layout":"index"}','{"properties":["title","summary","updated_at"]}',10,0,'2026-08-01T09:13:59.428Z','2026-08-01T09:13:59.428Z','{"seeded_by":"M13"}');
INSERT INTO "private_notebook_databases" VALUES('private-notebook-db-grok-home','private-notebook-grok','grok','home','home','首页','⌂','{"layout":"index"}','{"properties":["title","summary","updated_at"]}',10,0,'2026-08-01T09:13:59.428Z','2026-08-01T09:13:59.428Z','{"seeded_by":"M13"}');
INSERT INTO "private_notebook_databases" VALUES('private-notebook-db-gemini-diary','private-notebook-gemini','gemini','diary','diary','日记数据库','☰','{"layout":"timeline"}','{"properties":["date","mood","importance","tags"]}',20,0,'2026-08-01T09:13:59.429Z','2026-08-01T09:13:59.429Z','{"seeded_by":"M13"}');
INSERT INTO "private_notebook_databases" VALUES('private-notebook-db-gpt-diary','private-notebook-gpt','gpt','diary','diary','日记数据库','☰','{"layout":"timeline"}','{"properties":["date","mood","importance","tags"]}',20,0,'2026-08-01T09:13:59.429Z','2026-08-01T09:13:59.429Z','{"seeded_by":"M13"}');
INSERT INTO "private_notebook_databases" VALUES('private-notebook-db-claude-diary','private-notebook-claude','claude','diary','diary','日记数据库','☰','{"layout":"timeline"}','{"properties":["date","mood","importance","tags"]}',20,0,'2026-08-01T09:13:59.429Z','2026-08-01T09:13:59.429Z','{"seeded_by":"M13"}');
INSERT INTO "private_notebook_databases" VALUES('private-notebook-db-grok-diary','private-notebook-grok','grok','diary','diary','日记数据库','☰','{"layout":"timeline"}','{"properties":["date","mood","importance","tags"]}',20,0,'2026-08-01T09:13:59.429Z','2026-08-01T09:13:59.429Z','{"seeded_by":"M13"}');
INSERT INTO "private_notebook_databases" VALUES('private-notebook-db-gemini-table','private-notebook-gemini','gemini','table','table','表格页','▦','{"layout":"table"}','{"properties":["name","status","notes"]}',30,0,'2026-08-01T09:13:59.429Z','2026-08-01T09:13:59.429Z','{"seeded_by":"M13"}');
INSERT INTO "private_notebook_databases" VALUES('private-notebook-db-gpt-table','private-notebook-gpt','gpt','table','table','表格页','▦','{"layout":"table"}','{"properties":["name","status","notes"]}',30,0,'2026-08-01T09:13:59.429Z','2026-08-01T09:13:59.429Z','{"seeded_by":"M13"}');
INSERT INTO "private_notebook_databases" VALUES('private-notebook-db-claude-table','private-notebook-claude','claude','table','table','表格页','▦','{"layout":"table"}','{"properties":["name","status","notes"]}',30,0,'2026-08-01T09:13:59.429Z','2026-08-01T09:13:59.429Z','{"seeded_by":"M13"}');
INSERT INTO "private_notebook_databases" VALUES('private-notebook-db-grok-table','private-notebook-grok','grok','table','table','表格页','▦','{"layout":"table"}','{"properties":["name","status","notes"]}',30,0,'2026-08-01T09:13:59.429Z','2026-08-01T09:13:59.429Z','{"seeded_by":"M13"}');
CREATE TABLE private_notebook_decorations (
    id TEXT PRIMARY KEY,
    notebook_id TEXT NOT NULL,
    page_id TEXT,
    block_id TEXT,
    target_type TEXT NOT NULL CHECK (target_type IN ('notebook', 'page', 'block')),
    target_id TEXT NOT NULL,
    decoration_type TEXT NOT NULL CHECK (
        decoration_type IN ('icon', 'cover', 'layout', 'fold', 'sort', 'theme', 'callout_style')
    ),
    value_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(value_json)),
    status TEXT NOT NULL DEFAULT 'applied' CHECK (status IN ('applied', 'archived')),
    applied_by_actor_type TEXT NOT NULL DEFAULT 'system',
    applied_by_model_instance_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(notebook_id) REFERENCES private_notebooks(id) ON DELETE RESTRICT,
    FOREIGN KEY(page_id) REFERENCES private_notebook_pages(id) ON DELETE SET NULL,
    FOREIGN KEY(block_id) REFERENCES private_notebook_blocks(id) ON DELETE SET NULL,
    FOREIGN KEY(applied_by_model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL
);
CREATE TABLE private_notebook_pages (
    id TEXT PRIMARY KEY,
    notebook_id TEXT NOT NULL,
    database_id TEXT,
    parent_page_id TEXT,
    page_key TEXT NOT NULL DEFAULT '',
    page_type TEXT NOT NULL CHECK (page_type IN ('home', 'diary', 'table', 'note', 'index')),
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    summary TEXT NOT NULL DEFAULT '',
    importance TEXT NOT NULL DEFAULT 'normal' CHECK (importance IN ('normal', 'important')),
    visibility TEXT NOT NULL DEFAULT 'private' CHECK (visibility IN ('private', 'user_visible', 'public_core_candidate')),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived', 'deleted')),
    icon TEXT NOT NULL DEFAULT '',
    cover TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_collapsed INTEGER NOT NULL DEFAULT 0 CHECK (is_collapsed IN (0, 1)),
    layout_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(layout_json)),
    decoration_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(decoration_json)),
    created_by_actor_type TEXT NOT NULL DEFAULT 'system',
    created_by_model_instance_id TEXT,
    last_modified_by_actor_type TEXT NOT NULL DEFAULT 'system',
    last_modified_by_model_instance_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    archived_at TEXT,
    deleted_at TEXT,
    created_via_pending_change_id TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    UNIQUE(notebook_id, page_key),
    FOREIGN KEY(notebook_id) REFERENCES private_notebooks(id) ON DELETE RESTRICT,
    FOREIGN KEY(database_id) REFERENCES private_notebook_databases(id) ON DELETE SET NULL,
    FOREIGN KEY(parent_page_id) REFERENCES private_notebook_pages(id) ON DELETE RESTRICT,
    FOREIGN KEY(created_by_model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL,
    FOREIGN KEY(last_modified_by_model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL,
    FOREIGN KEY(created_via_pending_change_id) REFERENCES pending_changes(id) ON DELETE SET NULL
);
INSERT INTO "private_notebook_pages" VALUES('private-notebook-page-gemini-home','private-notebook-gemini','private-notebook-db-gemini-home',NULL,'home','home','Gemini 私人 Notebook 首页','M13 初始化首页；只向所属核心 AI 提供摘要或块引用，不默认发送整本 Notebook。','important','private','active','⌂','m13-home-cover',10,0,'{"layout":"index","columns":1}','{"seed_theme":"plain"}','system',NULL,'system',NULL,'2026-08-01T09:13:59.429Z','2026-08-01T09:13:59.429Z',NULL,NULL,NULL,'{"seeded_by":"M13","seed_page":"home"}');
INSERT INTO "private_notebook_pages" VALUES('private-notebook-page-gpt-home','private-notebook-gpt','private-notebook-db-gpt-home',NULL,'home','home','GPT 私人 Notebook 首页','M13 初始化首页；只向所属核心 AI 提供摘要或块引用，不默认发送整本 Notebook。','important','private','active','⌂','m13-home-cover',10,0,'{"layout":"index","columns":1}','{"seed_theme":"plain"}','system',NULL,'system',NULL,'2026-08-01T09:13:59.429Z','2026-08-01T09:13:59.429Z',NULL,NULL,NULL,'{"seeded_by":"M13","seed_page":"home"}');
INSERT INTO "private_notebook_pages" VALUES('private-notebook-page-claude-home','private-notebook-claude','private-notebook-db-claude-home',NULL,'home','home','Claude 私人 Notebook 首页','M13 初始化首页；只向所属核心 AI 提供摘要或块引用，不默认发送整本 Notebook。','important','private','active','⌂','m13-home-cover',10,0,'{"layout":"index","columns":1}','{"seed_theme":"plain"}','system',NULL,'system',NULL,'2026-08-01T09:13:59.429Z','2026-08-01T09:13:59.429Z',NULL,NULL,NULL,'{"seeded_by":"M13","seed_page":"home"}');
INSERT INTO "private_notebook_pages" VALUES('private-notebook-page-grok-home','private-notebook-grok','private-notebook-db-grok-home',NULL,'home','home','Grok 私人 Notebook 首页','M13 初始化首页；只向所属核心 AI 提供摘要或块引用，不默认发送整本 Notebook。','important','private','active','⌂','m13-home-cover',10,0,'{"layout":"index","columns":1}','{"seed_theme":"plain"}','system',NULL,'system',NULL,'2026-08-01T09:13:59.429Z','2026-08-01T09:13:59.429Z',NULL,NULL,NULL,'{"seeded_by":"M13","seed_page":"home"}');
INSERT INTO "private_notebook_pages" VALUES('private-notebook-page-gemini-diary','private-notebook-gemini','private-notebook-db-gemini-diary','private-notebook-page-gemini-home','diary','diary','日记页','用于记录该核心 AI 对长期协作的私人整理；重要长期判断需走 pending_changes。','normal','private','active','☰','',20,0,'{"layout":"diary"}','{}','system',NULL,'system',NULL,'2026-08-01T09:13:59.430Z','2026-08-01T09:13:59.430Z',NULL,NULL,NULL,'{"seeded_by":"M13","seed_page":"diary"}');
INSERT INTO "private_notebook_pages" VALUES('private-notebook-page-gpt-diary','private-notebook-gpt','private-notebook-db-gpt-diary','private-notebook-page-gpt-home','diary','diary','日记页','用于记录该核心 AI 对长期协作的私人整理；重要长期判断需走 pending_changes。','normal','private','active','☰','',20,0,'{"layout":"diary"}','{}','system',NULL,'system',NULL,'2026-08-01T09:13:59.430Z','2026-08-01T09:13:59.430Z',NULL,NULL,NULL,'{"seeded_by":"M13","seed_page":"diary"}');
INSERT INTO "private_notebook_pages" VALUES('private-notebook-page-claude-diary','private-notebook-claude','private-notebook-db-claude-diary','private-notebook-page-claude-home','diary','diary','日记页','用于记录该核心 AI 对长期协作的私人整理；重要长期判断需走 pending_changes。','normal','private','active','☰','',20,0,'{"layout":"diary"}','{}','system',NULL,'system',NULL,'2026-08-01T09:13:59.430Z','2026-08-01T09:13:59.430Z',NULL,NULL,NULL,'{"seeded_by":"M13","seed_page":"diary"}');
INSERT INTO "private_notebook_pages" VALUES('private-notebook-page-grok-diary','private-notebook-grok','private-notebook-db-grok-diary','private-notebook-page-grok-home','diary','diary','日记页','用于记录该核心 AI 对长期协作的私人整理；重要长期判断需走 pending_changes。','normal','private','active','☰','',20,0,'{"layout":"diary"}','{}','system',NULL,'system',NULL,'2026-08-01T09:13:59.430Z','2026-08-01T09:13:59.430Z',NULL,NULL,NULL,'{"seeded_by":"M13","seed_page":"diary"}');
INSERT INTO "private_notebook_pages" VALUES('private-notebook-page-gemini-table','private-notebook-gemini','private-notebook-db-gemini-table','private-notebook-page-gemini-home','table','table','表格页','M13 表格雏形页；用于后续整理轻量属性，不实现复杂 Notion 数据库。','normal','private','active','▦','',30,0,'{"layout":"table"}','{}','system',NULL,'system',NULL,'2026-08-01T09:13:59.430Z','2026-08-01T09:13:59.430Z',NULL,NULL,NULL,'{"seeded_by":"M13","seed_page":"table"}');
INSERT INTO "private_notebook_pages" VALUES('private-notebook-page-gpt-table','private-notebook-gpt','private-notebook-db-gpt-table','private-notebook-page-gpt-home','table','table','表格页','M13 表格雏形页；用于后续整理轻量属性，不实现复杂 Notion 数据库。','normal','private','active','▦','',30,0,'{"layout":"table"}','{}','system',NULL,'system',NULL,'2026-08-01T09:13:59.430Z','2026-08-01T09:13:59.430Z',NULL,NULL,NULL,'{"seeded_by":"M13","seed_page":"table"}');
INSERT INTO "private_notebook_pages" VALUES('private-notebook-page-claude-table','private-notebook-claude','private-notebook-db-claude-table','private-notebook-page-claude-home','table','table','表格页','M13 表格雏形页；用于后续整理轻量属性，不实现复杂 Notion 数据库。','normal','private','active','▦','',30,0,'{"layout":"table"}','{}','system',NULL,'system',NULL,'2026-08-01T09:13:59.430Z','2026-08-01T09:13:59.430Z',NULL,NULL,NULL,'{"seeded_by":"M13","seed_page":"table"}');
INSERT INTO "private_notebook_pages" VALUES('private-notebook-page-grok-table','private-notebook-grok','private-notebook-db-grok-table','private-notebook-page-grok-home','table','table','表格页','M13 表格雏形页；用于后续整理轻量属性，不实现复杂 Notion 数据库。','normal','private','active','▦','',30,0,'{"layout":"table"}','{}','system',NULL,'system',NULL,'2026-08-01T09:13:59.430Z','2026-08-01T09:13:59.430Z',NULL,NULL,NULL,'{"seeded_by":"M13","seed_page":"table"}');
CREATE TABLE private_notebooks (
    id TEXT PRIMARY KEY,
    core_ai_type TEXT NOT NULL UNIQUE CHECK (core_ai_type IN ('gemini', 'gpt', 'claude', 'grok')),
    core_ai_identity_id TEXT NOT NULL UNIQUE,
    space_id TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    icon TEXT NOT NULL DEFAULT '',
    cover TEXT NOT NULL DEFAULT '',
    root_page_id TEXT,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived')),
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(core_ai_identity_id) REFERENCES core_ai_identities(id) ON DELETE RESTRICT,
    FOREIGN KEY(space_id) REFERENCES spaces(id) ON DELETE RESTRICT
);
INSERT INTO "private_notebooks" VALUES('private-notebook-gemini','gemini','core-ai-gemini','space-core-gemini-notebook','Gemini 私人 Notebook','◇','m13-default-cover','private-notebook-page-gemini-home','active',10,'2026-08-01T09:13:59.428Z','2026-08-01T09:13:59.428Z','{"seeded_by":"M13","not_memory_cards":true,"identity_gate":"explicit_core_ai_binding"}');
INSERT INTO "private_notebooks" VALUES('private-notebook-gpt','gpt','core-ai-gpt','space-core-gpt-notebook','GPT 私人 Notebook','◆','m13-default-cover','private-notebook-page-gpt-home','active',20,'2026-08-01T09:13:59.428Z','2026-08-01T09:13:59.428Z','{"seeded_by":"M13","not_memory_cards":true,"identity_gate":"explicit_core_ai_binding"}');
INSERT INTO "private_notebooks" VALUES('private-notebook-claude','claude','core-ai-claude','space-core-claude-notebook','Claude 私人 Notebook','◈','m13-default-cover','private-notebook-page-claude-home','active',30,'2026-08-01T09:13:59.428Z','2026-08-01T09:13:59.428Z','{"seeded_by":"M13","not_memory_cards":true,"identity_gate":"explicit_core_ai_binding"}');
INSERT INTO "private_notebooks" VALUES('private-notebook-grok','grok','core-ai-grok','space-core-grok-notebook','Grok 私人 Notebook','◉','m13-default-cover','private-notebook-page-grok-home','active',40,'2026-08-01T09:13:59.428Z','2026-08-01T09:13:59.428Z','{"seeded_by":"M13","not_memory_cards":true,"identity_gate":"explicit_core_ai_binding"}');
CREATE TABLE project_conversation_links (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    conversation_id TEXT NOT NULL UNIQUE,
    link_type TEXT NOT NULL DEFAULT 'project_chat' CHECK (link_type IN ('project_chat', 'imported_chat', 'reference_chat')),
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);
CREATE TABLE project_files (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    conversation_id TEXT,
    display_name TEXT NOT NULL CHECK (length(trim(display_name)) > 0),
    original_filename TEXT NOT NULL DEFAULT '',
    file_kind TEXT NOT NULL DEFAULT 'document' CHECK (file_kind IN ('image', 'audio', 'document', 'pdf', 'spreadsheet', 'code', 'archive', 'artifact', 'sandbox_output', 'search_report', 'canvas_content', 'other')),
    mime_type TEXT NOT NULL DEFAULT '',
    size_bytes INTEGER NOT NULL DEFAULT 0 CHECK (size_bytes >= 0),
    checksum_sha256 TEXT NOT NULL DEFAULT '',
    storage_ref TEXT NOT NULL DEFAULT '',
    storage_status TEXT NOT NULL DEFAULT 'registered' CHECK (storage_status IN ('registered', 'stored', 'indexed', 'archived', 'failed')),
    content_summary TEXT NOT NULL DEFAULT '',
    text_excerpt TEXT NOT NULL DEFAULT '',
    context_enabled INTEGER NOT NULL DEFAULT 0 CHECK (context_enabled IN (0, 1)),
    indexed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    CHECK (project_id IS NOT NULL OR conversation_id IS NOT NULL),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);
CREATE TABLE projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived', 'deleted_soft')),
    default_space_id TEXT,
    default_model_instance_id TEXT,
    default_context_limit INTEGER NOT NULL DEFAULT 40 CHECK (default_context_limit >= 0 AND default_context_limit <= 500),
    default_memory_mode INTEGER NOT NULL DEFAULT 1 CHECK (default_memory_mode >= 0 AND default_memory_mode <= 3),
    tool_settings_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(tool_settings_json)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(default_space_id) REFERENCES spaces(id) ON DELETE SET NULL,
    FOREIGN KEY(default_model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL
);
CREATE TABLE prompt_versions (
    id TEXT PRIMARY KEY,
    prompt_id TEXT NOT NULL,
    version_number INTEGER NOT NULL CHECK (version_number >= 1),
    content TEXT NOT NULL,
    content_text_count INTEGER NOT NULL CHECK (content_text_count >= 0),
    change_reason TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL DEFAULT 'system',
    is_current INTEGER NOT NULL DEFAULT 0 CHECK (is_current IN (0, 1)),
    is_archived INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1)),
    archived_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(metadata_json)),
    FOREIGN KEY(prompt_id) REFERENCES prompts(id) ON DELETE RESTRICT
);
CREATE TABLE prompts (
    id TEXT PRIMARY KEY,
    prompt_key TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    current_version_id TEXT,
    is_archived INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1)),
    archived_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(metadata_json)),
    FOREIGN KEY(current_version_id) REFERENCES prompt_versions(id)
        ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED
);
CREATE TABLE provider_configs (
    id TEXT PRIMARY KEY,
    provider_group_id TEXT NOT NULL,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    provider_name TEXT NOT NULL CHECK (length(trim(provider_name)) > 0),
    api_base_url TEXT NOT NULL DEFAULT '',
    api_path TEXT NOT NULL DEFAULT '',
    api_mode TEXT NOT NULL DEFAULT 'chat_completions' CHECK (api_mode IN ('chat_completions', 'responses_api', 'ollama', 'custom')),
    network_proxy TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    supports_multiple_keys INTEGER NOT NULL DEFAULT 0 CHECK (supports_multiple_keys IN (0, 1)),
    model_list_cache_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(model_list_cache_json)),
    model_list_fetched_at TEXT,
    account_balance_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(account_balance_json)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(provider_group_id) REFERENCES provider_groups(id) ON DELETE RESTRICT
);
CREATE TABLE provider_groups (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE CHECK (length(trim(name)) > 0),
    sort_order INTEGER NOT NULL DEFAULT 100,
    is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json))
);
INSERT INTO "provider_groups" VALUES('provider_group_default','默认组',0,1,'2026-06-29T00:00:00.000000Z','2026-06-29T00:00:00.000000Z','{"seeded_by":"m23"}');
CREATE TABLE provider_invocation_records (
    id TEXT PRIMARY KEY,
    model_instance_id TEXT NOT NULL,
    provider_name TEXT NOT NULL,
    api_key_ref_id TEXT,
    upstream_model_id TEXT NOT NULL,
    request_kind TEXT NOT NULL CHECK (request_kind IN ('chat', 'list_models')),
    stream INTEGER NOT NULL DEFAULT 0 CHECK (stream IN (0, 1)),
    timeout_seconds REAL NOT NULL CHECK (timeout_seconds > 0),
    retry_count INTEGER NOT NULL DEFAULT 0 CHECK (retry_count >= 0),
    status TEXT NOT NULL CHECK (status IN ('success', 'failure', 'cancelled', 'timeout')),
    error_code TEXT,
    request_metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(request_metadata_json)),
    response_metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(response_metadata_json)),
    token_usage_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(token_usage_json)),
    started_at TEXT NOT NULL,
    completed_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(model_instance_id) REFERENCES model_instances(id) ON DELETE RESTRICT,
    FOREIGN KEY(api_key_ref_id) REFERENCES api_key_refs(id) ON DELETE SET NULL
);
CREATE TABLE public_memory_chunks (
    id TEXT PRIMARY KEY,
    memory_card_id TEXT NOT NULL,
    memory_card_version INTEGER NOT NULL CHECK (memory_card_version >= 1),
    chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),
    chunk_type TEXT NOT NULL CHECK (chunk_type IN ('title_summary', 'summary', 'content', 'source_note')),
    title_snapshot TEXT NOT NULL DEFAULT '',
    summary_snapshot TEXT NOT NULL DEFAULT '',
    content_snapshot TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    token_estimate INTEGER NOT NULL DEFAULT 0 CHECK (token_estimate >= 0),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived', 'stale')),
    source_snapshot_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(source_snapshot_json)),
    created_via_pending_change_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    archived_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    UNIQUE(memory_card_id, memory_card_version, chunk_index),
    FOREIGN KEY(memory_card_id) REFERENCES memory_cards(id) ON DELETE RESTRICT,
    FOREIGN KEY(created_via_pending_change_id) REFERENCES pending_changes(id) ON DELETE SET NULL
);
CREATE TABLE public_memory_embeddings (
    id TEXT PRIMARY KEY,
    chunk_id TEXT NOT NULL,
    memory_card_id TEXT NOT NULL,
    embedding_model_id TEXT NOT NULL,
    embedding_model_key TEXT NOT NULL,
    embedding_model_version TEXT NOT NULL,
    dimension INTEGER CHECK (dimension IS NULL OR dimension > 0),
    vector_json TEXT CHECK (vector_json IS NULL OR json_valid(vector_json)),
    vector_hash TEXT NOT NULL DEFAULT '',
    content_hash TEXT NOT NULL,
    score_norm TEXT NOT NULL DEFAULT 'cosine',
    status TEXT NOT NULL DEFAULT 'unavailable' CHECK (status IN ('ready', 'stale', 'failed', 'unavailable')),
    is_current INTEGER NOT NULL DEFAULT 1 CHECK (is_current IN (0, 1)),
    generated_at TEXT,
    error_code TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(chunk_id) REFERENCES public_memory_chunks(id) ON DELETE RESTRICT,
    FOREIGN KEY(memory_card_id) REFERENCES memory_cards(id) ON DELETE RESTRICT,
    FOREIGN KEY(embedding_model_id) REFERENCES embedding_models(id) ON DELETE RESTRICT
);
CREATE TABLE purge_transaction_items (
    id TEXT PRIMARY KEY,
    purge_transaction_id TEXT NOT NULL,
    item_type TEXT NOT NULL CHECK (item_type IN ('artifact', 'artifact_version', 'file')),
    item_id TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('redact_content', 'mark_purged')),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (
        status IN ('pending', 'completed', 'failed', 'skipped')
    ),
    before_hash TEXT NOT NULL DEFAULT '',
    after_hash TEXT NOT NULL DEFAULT '',
    error_summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    completed_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(purge_transaction_id) REFERENCES purge_transactions(id) ON DELETE RESTRICT,
    UNIQUE(purge_transaction_id, item_type, item_id, action)
);
CREATE TABLE purge_transactions (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    retention_review_job_id TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'prepared' CHECK (
        status IN ('prepared', 'completed', 'failed', 'cancelled')
    ),
    review_snapshot_hash TEXT NOT NULL,
    artifact_count INTEGER NOT NULL DEFAULT 0 CHECK (artifact_count >= 0),
    total_size_bytes INTEGER NOT NULL DEFAULT 0 CHECK (total_size_bytes >= 0),
    purge_summary_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(purge_summary_json)),
    error_summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    approved_at TEXT,
    completed_at TEXT,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(retention_review_job_id) REFERENCES retention_review_jobs(id) ON DELETE RESTRICT,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT
);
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
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)), capability_invocation_id TEXT REFERENCES capability_invocations(id) ON DELETE SET NULL, capability_context_result_id TEXT REFERENCES capability_context_results(id) ON DELETE SET NULL,
    CHECK (project_id IS NOT NULL OR conversation_id IS NOT NULL),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);
CREATE TABLE reference_bridge_package_items (
    id TEXT PRIMARY KEY,
    package_id TEXT NOT NULL,
    selection_id TEXT NOT NULL,
    item_order INTEGER NOT NULL CHECK (item_order >= 1),
    selection_type TEXT NOT NULL CHECK (selection_type IN ('message_body', 'memory_text')),
    source_id TEXT NOT NULL,
    source_version_id TEXT NOT NULL DEFAULT '',
    source_conversation_id TEXT,
    source_space_id TEXT,
    snapshot_hash TEXT NOT NULL,
    char_count INTEGER NOT NULL CHECK (char_count >= 0),
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(package_id) REFERENCES reference_bridge_packages(id) ON DELETE RESTRICT,
    FOREIGN KEY(selection_id) REFERENCES reference_bridge_selections(id) ON DELETE RESTRICT,
    FOREIGN KEY(source_conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT,
    FOREIGN KEY(source_space_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    UNIQUE(package_id, item_order),
    UNIQUE(package_id, selection_id)
);
CREATE TABLE reference_bridge_packages (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    session_id TEXT NOT NULL UNIQUE,
    target_conversation_id TEXT NOT NULL,
    target_space_id TEXT NOT NULL,
    artifact_id TEXT NOT NULL,
    artifact_version_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'frozen' CHECK (status IN ('frozen', 'attached')),
    txt_hash TEXT NOT NULL,
    item_count INTEGER NOT NULL CHECK (item_count >= 1),
    created_at TEXT NOT NULL,
    attached_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(session_id) REFERENCES reference_bridge_sessions(id) ON DELETE RESTRICT,
    FOREIGN KEY(target_conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT,
    FOREIGN KEY(target_space_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    FOREIGN KEY(artifact_id) REFERENCES conversation_artifacts(id) ON DELETE RESTRICT,
    FOREIGN KEY(artifact_version_id) REFERENCES artifact_versions(id) ON DELETE RESTRICT
);
CREATE TABLE reference_bridge_selections (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    selection_type TEXT NOT NULL CHECK (selection_type IN ('message_body', 'memory_text')),
    source_id TEXT NOT NULL,
    source_version_id TEXT NOT NULL DEFAULT '',
    source_conversation_id TEXT,
    source_space_id TEXT,
    source_role TEXT NOT NULL DEFAULT '',
    display_order INTEGER NOT NULL CHECK (display_order >= 1),
    snapshot_title TEXT NOT NULL,
    snapshot_text TEXT NOT NULL,
    snapshot_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(session_id) REFERENCES reference_bridge_sessions(id) ON DELETE RESTRICT,
    FOREIGN KEY(source_conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT,
    FOREIGN KEY(source_space_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    UNIQUE(session_id, selection_type, source_id, source_version_id)
);
CREATE TABLE reference_bridge_sessions (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    source_conversation_id TEXT,
    target_conversation_id TEXT NOT NULL,
    source_space_id TEXT,
    target_space_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'selecting' CHECK (
        status IN ('selecting', 'confirmed', 'attached', 'cancelled')
    ),
    created_by_actor_type TEXT NOT NULL DEFAULT 'user',
    created_by_actor_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    confirmed_at TEXT,
    attached_at TEXT,
    cancelled_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(source_conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT,
    FOREIGN KEY(target_conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT,
    FOREIGN KEY(source_space_id) REFERENCES spaces(id) ON DELETE RESTRICT,
    FOREIGN KEY(target_space_id) REFERENCES spaces(id) ON DELETE RESTRICT
);
CREATE TABLE reference_bridges (
    id TEXT PRIMARY KEY,
    source_type TEXT NOT NULL CHECK (length(trim(source_type)) > 0),
    source_id TEXT,
    source_locator_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(source_locator_json)),
    target_type TEXT NOT NULL CHECK (length(trim(target_type)) > 0),
    target_id TEXT,
    target_locator_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(target_locator_json)),
    direction TEXT NOT NULL DEFAULT 'source_to_target' CHECK (direction IN ('source_to_target', 'target_to_source', 'bidirectional')),
    granularity TEXT NOT NULL CHECK (
        granularity IN (
            'title_only', 'summary', 'selected_cards', 'selected_messages', 'selected_segments',
            'document_excerpt', 'full_summary', 'profile'
        )
    ),
    snapshot_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(snapshot_json)),
    snapshot_hash TEXT NOT NULL CHECK (length(trim(snapshot_hash)) > 0),
    snapshot_created_at TEXT NOT NULL,
    snapshot_source_version TEXT,
    allowed_core_ai_bindings_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(allowed_core_ai_bindings_json)),
    allowed_model_instance_ids_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(allowed_model_instance_ids_json)),
    lifecycle TEXT NOT NULL CHECK (lifecycle IN ('one_turn', 'session', 'persistent')),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'pending', 'revoked', 'expired', 'archived')),
    auto_update INTEGER NOT NULL DEFAULT 0 CHECK (auto_update IN (0, 1)),
    writeback_policy TEXT NOT NULL DEFAULT 'suggest_only' CHECK (writeback_policy IN ('suggest_only', 'pending_change_only', 'disabled')),
    expires_at TEXT,
    revoked_at TEXT,
    revoked_by_actor_type TEXT,
    revoked_by_actor_id TEXT,
    revoke_reason TEXT NOT NULL DEFAULT '',
    created_by_actor_type TEXT NOT NULL DEFAULT 'user',
    created_by_actor_id TEXT,
    created_by_model_instance_id TEXT,
    created_via_pending_change_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(created_by_model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL,
    FOREIGN KEY(created_via_pending_change_id) REFERENCES pending_changes(id) ON DELETE SET NULL
);
CREATE TABLE retention_review_jobs (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'prepared' CHECK (
        status IN ('prepared', 'reviewed', 'cancelled', 'purge_pending', 'completed', 'failed')
    ),
    artifact_count INTEGER NOT NULL DEFAULT 0 CHECK (artifact_count >= 0),
    total_size_bytes INTEGER NOT NULL DEFAULT 0 CHECK (total_size_bytes >= 0),
    review_snapshot_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(review_snapshot_json)),
    review_snapshot_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    reviewed_at TEXT,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE RESTRICT
);
CREATE TABLE schema_migrations (
    version TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    checksum TEXT NOT NULL,
    applied_at TEXT NOT NULL,
    execution_ms INTEGER NOT NULL CHECK (execution_ms >= 0),
    success INTEGER NOT NULL DEFAULT 1 CHECK (success IN (0, 1))
);
INSERT INTO "schema_migrations" VALUES('20260625_0001_m02_base_persistence','M02 base persistence tables','15885c56bd00aa7773ee24abca01e95810fb5c27f7a071f54fdaad081f48484b','2026-08-01T09:13:59.392198Z',1,1);
INSERT INTO "schema_migrations" VALUES('20260625_0002_m03_space_tree_settings_prompts','M03 space tree settings prompt APIs','6107eb4de4930d7492f25572d09ee2befb1654854117f7522e09dbe7de4d5615','2026-08-01T09:13:59.395774Z',2,1);
INSERT INTO "schema_migrations" VALUES('20260625_0003_m04_model_instances_core_ai_identities','M04 model instances and Core AI identity bindings','535ce0351608512fef8dc36836a0b4f86e81bb9bc3b6d6855693881901a681ed','2026-08-01T09:13:59.398231Z',1,1);
INSERT INTO "schema_migrations" VALUES('20260625_0004_m05_provider_gateway_api_keys','M05 API Key references and Provider gateway','e47d7d0251938c9450c1ba5bed186444debc1b2022249937d953fe403ecda779','2026-08-01T09:13:59.400075Z',0,1);
INSERT INTO "schema_migrations" VALUES('20260625_0005_m06_conversations_messages_versions_branches','M06 conversations messages versions and branches','6ba6f8c34d01d709c9cbfdd6ccf4942523dee39243a18a6748cf4760c84bb839','2026-08-01T09:13:59.402317Z',1,1);
INSERT INTO "schema_migrations" VALUES('20260625_0006_m07_audit_policy_pending_changes','M07 audit logs policy decisions and pending changes','2c2f471c620252b018243a222b2803eb0f58390601f44bab14032c84041d4962','2026-08-01T09:13:59.409719Z',6,1);
INSERT INTO "schema_migrations" VALUES('20260625_0007_m08_core_ai_invocation_isolation','M08 core AI invocation lifecycle and mainline isolation','d6feedc422b02834a682e38261380aa5bcea2c128749e68b842aff1e9b3c9ebc','2026-08-01T09:13:59.412490Z',0,1);
INSERT INTO "schema_migrations" VALUES('20260625_0008_m09_context_builder_records','M09 context builder immutable records','d1db7bfe1cab0384fc73531e13a54316e4892cf18791f54737de61e0bb0275de','2026-08-01T09:13:59.420068Z',1,1);
INSERT INTO "schema_migrations" VALUES('20260625_0009_m11_space_object_memory_cards','M11 Space Object memory cards and links','f7c3bc7b73077e1f4da8d98f79f145d6d948b507c862d308858513d9efdd371d','2026-08-01T09:13:59.422543Z',1,1);
INSERT INTO "schema_migrations" VALUES('20260626_0010_m12_public_core_memory','M12 Public Core long-term memory chunks and embedding metadata','f8fdc2860fc6cff2cb1ac6119078cbc3c87835a1552fae89b61bc23e3e08090b','2026-08-01T09:13:59.425591Z',1,1);
INSERT INTO "schema_migrations" VALUES('20260626_0011_m13_private_notebooks','M13 Core AI private notebooks','631fc8083c58f92e5e5f84d57915f3f401c7a8e9061d968a65b6414125f39626','2026-08-01T09:13:59.430959Z',3,1);
INSERT INTO "schema_migrations" VALUES('20260626_0012_m14_reference_bridges','M14 Reference Bridge authorization snapshots','80ee4ce1284e4f787257a07e053137491448a9dc49bc217ff728bf690cede7ef','2026-08-01T09:13:59.433284Z',0,1);
INSERT INTO "schema_migrations" VALUES('20260626_0013_m15_external_api_scopes','M15 room-level external API scopes and output isolation','882f6110cd43bc532ff0abdf02879d9a962e3d48dfb1dc4ce8a92359dff93be4','2026-08-01T09:13:59.437146Z',2,1);
INSERT INTO "schema_migrations" VALUES('20260626_0014_m16_compression_workers','M16 compression workers and safe downgrade records','6060126a1ee55010dbae64689895e9de6e1a83ce21e0b264e202977d617abbd3','2026-08-01T09:13:59.440873Z',2,1);
INSERT INTO "schema_migrations" VALUES('20260626_0015_m20_backup_import_export','M20 backup import export and restore records','318fc2d47dcd73f12e5bd66587c6222615502addd2a9249d66de02d3299eab18','2026-08-01T09:13:59.442840Z',0,1);
INSERT INTO "schema_migrations" VALUES('20260629_0016_m23_provider_role_registry','M23 provider registry and model role slots','815486cbaa676ef5042e4eede3ac1b80a702fd33a31c8f4bc750bb1b75dc7a84','2026-08-01T09:13:59.446334Z',1,1);
INSERT INTO "schema_migrations" VALUES('20260629_0017_m25_projects_files_canvas','M25 Project file registry and Canvas state','b982a9ed91f0fed303517078c770526e0c43bb333c075b7f6be9038571fe292c','2026-08-01T09:13:59.448849Z',1,1);
INSERT INTO "schema_migrations" VALUES('20260629_0018_m26_python_sandbox','M26 Python sandbox jobs and generated file metadata','e0472fafb6582c4a15f205c597343c14bee449cb88eb8f842853c21ce191ea8e','2026-08-01T09:13:59.451177Z',0,1);
INSERT INTO "schema_migrations" VALUES('20260629_0019_m27_search_evidence','M27 search configuration runs and evidence packs','dfa3e54cc902560cf7eeffb0c03abe10610bccfe31beb336262576656c89603d','2026-08-01T09:13:59.453250Z',0,1);
INSERT INTO "schema_migrations" VALUES('20260629_0020_m28_media_voice','M28 image and voice task registry','8ce1749d45d204497b37eebb78d5a12fc4ed44823108e3d90b16afda7cda4a77','2026-08-01T09:13:59.455408Z',0,1);
INSERT INTO "schema_migrations" VALUES('20260629_0021_m30_alive_memory','M30 minimal alive memory primitives','a7bc77f6e1ae09553264562b2863b824f51652782731ae18a67fe2fb2d4a2068','2026-08-01T09:13:59.486550Z',29,1);
INSERT INTO "schema_migrations" VALUES('20260629_0022_m29_mcp_compat','M29 MCP compatibility registry and invocation records','01932a2e52ce9a4a19d0fdf259bc1b66699707a4808f5b876f7455c62847349d','2026-08-01T09:13:59.489697Z',1,1);
INSERT INTO "schema_migrations" VALUES('20260723_0023_m31_cli_runtime','M31 controlled CLI sessions, runs, events, and change sets','969960e121fd1756b34828c8557d39d566739bd9d7bc97fe08c066e34123a1fd','2026-08-01T09:13:59.492936Z',1,1);
INSERT INTO "schema_migrations" VALUES('20260723_0024_m35_cli_orchestrator','M35 Chat Orchestrator controlled CLI tasks and context grants','8a6cc4ca700bf985235f0209103528d20d8c37118795b11c910155c083c78405','2026-08-01T09:13:59.495614Z',0,1);
INSERT INTO "schema_migrations" VALUES('20260728_0025_v42_artifact_archive','V42 Artifact Kernel and conversation archive foundation','955fa1e7ded80ee69ab773afa89038ccbca7fcd6167dcb484c08d63dc9372b02','2026-08-01T09:13:59.501210Z',3,1);
INSERT INTO "schema_migrations" VALUES('20260728_0026_v42_reference_bridge_packages','V42 Reference Bridge selection sessions and frozen TXT packages','5705279eeda347a2a6931eb29988f578d3ee9614be7567ad2ea149552ab3e228','2026-08-01T09:13:59.508602Z',1,1);
INSERT INTO "schema_migrations" VALUES('20260728_0027_v42_retention_purge','V42 retention review and transactional Artifact purge','81951a3305238a830543d15193cf6e2c817120e68e22baef942e10e48d2a2875','2026-08-01T09:13:59.511696Z',1,1);
INSERT INTO "schema_migrations" VALUES('20260730_0028_v42_notebook_access','V42 controlled private Notebook access','775ecf2d81fad53e2ae378b321d3297b5089d732cc907bea132271cbf442c46d','2026-08-01T09:13:59.514264Z',1,1);
INSERT INTO "schema_migrations" VALUES('20260730_0029_v42_permission_kernel','V42 unified permission kernel pending actions and execution review','7aedd4a2ceff59d415eb2a0a97fbbec34f1973c4725c6f7bc9e8147cc483bf11','2026-08-01T09:13:59.550246Z',33,1);
INSERT INTO "schema_migrations" VALUES('20260730_0030_v42_capability_registry','V42 capability registry, explicit mounts, turn enablement, and invocation receipts','82d682dea956e90672f9426fe4f525755e9c022b4397a1af17d457e602e98084','2026-08-01T09:13:59.554216Z',2,1);
INSERT INTO "schema_migrations" VALUES('20260731_0031_v42_memory_recall','V42 MEM-01 hybrid recall and memory debug','ac85a5487b854691d1a67b2f1cad27de6d95ec980de397da5fa5943d3cb0cb04','2026-08-01T09:13:59.556828Z',1,1);
INSERT INTO "schema_migrations" VALUES('20260731_0032_v42_capability_context_results','V42 unified capability result receipts and explicit context grants','a7c2ff7692fefea0b6b4be767daa06382a3bec1c4bc0ca9023ed6d51f2860bd3','2026-08-01T09:13:59.558758Z',0,1);
INSERT INTO "schema_migrations" VALUES('20260731_0033_v42_trusted_runtime_results','V42 trusted Python Sandbox and CLI runtime receipt links','30d66f080e657c729218d4e866f0b7d39345a645dca653e1e2d941ac8ee8244e','2026-08-01T09:13:59.574108Z',14,1);
INSERT INTO "schema_migrations" VALUES('20260731_0034_v42_cli_runtime_readiness','V42 CLI Sidecar readiness attestations and session binding','9f76982401fea228a84a9ceb82f0ef5481df1f4561f2bd477b986956cf256f1b','2026-08-01T09:13:59.582245Z',4,1);
INSERT INTO "schema_migrations" VALUES('20260731_0035_v42_trusted_search_provider','V42 trusted Search Provider execution and receipt links','18435936c01fd82af8d13d4e8a2c4d2c3912b9359259a19cbeda276928651f2f','2026-08-01T09:13:59.610950Z',27,1);
INSERT INTO "schema_migrations" VALUES('20260731_0036_v42_trusted_mcp_runner','V42 trusted MCP runner execution and context receipts','22f727e5e0a482dea98113fe23b64fa18aabf4bb5b3133f924792ec9e6d7ff09','2026-08-01T09:13:59.656881Z',44,1);
INSERT INTO "schema_migrations" VALUES('20260731_0037_v42_trusted_media_provider','V42 trusted Media Provider execution and context receipts','597777916ab31bb77acbc54a52ed6a9fe2da5350cd02158614907527c36368fe','2026-08-01T09:13:59.696926Z',37,1);
INSERT INTO "schema_migrations" VALUES('20260801_0038_v42_skill_contracts','V42 Skill workflow contracts, Space bindings, and frozen contract-only plans','4151aa8874b7371f094bc4676655755bd8c595b5b36bb030fef36776a5ad9786','2026-08-01T09:13:59.699920Z',1,1);
INSERT INTO "schema_migrations" VALUES('20260801_0039_v42_worldbook_contracts','V42 versioned worldbook entries, deterministic triggers, and CTX provenance','8e8e39c52b5d3afb5129a709af0d955db88fe8a087308bf6264f40b881cf1c15','2026-08-01T09:13:59.702168Z',0,1);
CREATE TABLE search_evidence_items (
    id TEXT PRIMARY KEY,
    search_run_id TEXT NOT NULL,
    rank INTEGER NOT NULL DEFAULT 1 CHECK (rank >= 1),
    title TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    source_name TEXT NOT NULL DEFAULT '',
    snippet TEXT NOT NULL DEFAULT '',
    published_at TEXT,
    credibility_label TEXT NOT NULL DEFAULT 'unverified',
    used_in_answer INTEGER NOT NULL DEFAULT 1 CHECK (used_in_answer IN (0, 1)),
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(search_run_id) REFERENCES search_runs(id) ON DELETE CASCADE
);
CREATE TABLE search_runs (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    conversation_id TEXT,
    provider_config_id TEXT,
    query_text TEXT NOT NULL CHECK (length(trim(query_text)) > 0),
    requested_by TEXT NOT NULL DEFAULT 'user',
    status TEXT NOT NULL DEFAULT 'pending_confirmation' CHECK (status IN ('pending_confirmation', 'succeeded', 'failed', 'rejected')),
    requires_confirmation INTEGER NOT NULL DEFAULT 1 CHECK (requires_confirmation IN (0, 1)),
    confirmed_by_user INTEGER NOT NULL DEFAULT 0 CHECK (confirmed_by_user IN (0, 1)),
    raw_results_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(raw_results_json)),
    evidence_pack_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(evidence_pack_json)),
    summary_text TEXT NOT NULL DEFAULT '',
    conflicts_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(conflicts_json)),
    missing_info_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(missing_info_json)),
    source_count INTEGER NOT NULL DEFAULT 0 CHECK (source_count >= 0),
    confirmed_at TEXT,
    finished_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)), execution_mode TEXT NOT NULL DEFAULT 'legacy_untrusted'
CHECK (execution_mode IN ('legacy_untrusted', 'trusted_provider')), provider_name TEXT NOT NULL DEFAULT 'manual', capability_invocation_id TEXT
REFERENCES capability_invocations(id) ON DELETE SET NULL, capability_context_result_id TEXT
REFERENCES capability_context_results(id) ON DELETE SET NULL, provider_request_hash TEXT, provider_response_hash TEXT, provider_started_at TEXT, provider_finished_at TEXT,
    CHECK (project_id IS NOT NULL OR conversation_id IS NOT NULL),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
    FOREIGN KEY(provider_config_id) REFERENCES search_tool_configs(id) ON DELETE SET NULL
);
CREATE TABLE search_tool_configs (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    provider_name TEXT NOT NULL DEFAULT 'manual',
    api_base_url TEXT NOT NULL DEFAULT '',
    api_key_ref TEXT,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    auto_allow_in_project INTEGER NOT NULL DEFAULT 0 CHECK (auto_allow_in_project IN (0, 1)),
    default_result_limit INTEGER NOT NULL DEFAULT 5 CHECK (default_result_limit >= 1 AND default_result_limit <= 20),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY(api_key_ref) REFERENCES api_key_refs(id) ON DELETE SET NULL
);
CREATE TABLE settings (
    id TEXT PRIMARY KEY,
    scope_type TEXT NOT NULL DEFAULT 'global'
        CHECK (scope_type IN ('global', 'system', 'space', 'object')),
    scope_id TEXT,
    key TEXT NOT NULL,
    value_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(value_json)),
    value_type TEXT NOT NULL DEFAULT 'object'
        CHECK (value_type IN ('object', 'array', 'string', 'number', 'boolean', 'null')),
    is_secret INTEGER NOT NULL DEFAULT 0 CHECK (is_secret IN (0, 1)),
    is_archived INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1)),
    archived_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(metadata_json))
);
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
CREATE TABLE spaces (
    id TEXT PRIMARY KEY,
    parent_id TEXT,
    space_type TEXT NOT NULL CHECK (
        space_type IN (
            'root',
            'core_ai_area',
            'core_ai_mainline',
            'core_ai_private_notebook',
            'public_core_memory_space',
            'app_room',
            'cabinet',
            'object',
            'document',
            'character',
            'world',
            'html_project',
            'task_group',
            'external_api_config_space',
            'local_compression_config_space',
            'system_memory_space'
        )
    ),
    app_type TEXT,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    icon TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    default_memory_mode INTEGER NOT NULL DEFAULT 0 CHECK (default_memory_mode IN (0, 1, 2, 3)),
    default_context_limit INTEGER NOT NULL DEFAULT 40 CHECK (default_context_limit BETWEEN 1 AND 500),
    default_core_ai_policy TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(default_core_ai_policy)),
    default_external_api_policy TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(default_external_api_policy)),
    default_local_compression_policy TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(default_local_compression_policy)),
    sort_order INTEGER NOT NULL DEFAULT 0 CHECK (sort_order >= 0),
    is_archived INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1)),
    archived_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(metadata_json)),
    CHECK ((space_type = 'root' AND parent_id IS NULL) OR (space_type != 'root' AND parent_id IS NOT NULL)),
    FOREIGN KEY(parent_id) REFERENCES spaces(id) ON DELETE RESTRICT
);
INSERT INTO "spaces" VALUES('space-root',NULL,'root','system_root','全局系统','◎','系统唯一根空间。',0,40,'{"allowed_core_ai_types":["gemini","gpt","claude","grok"]}','{}','{}',0,0,NULL,'2026-06-25T00:00:00.000000Z','2026-06-25T00:00:00.000000Z','{"seeded_by":"M03"}');
INSERT INTO "spaces" VALUES('space-core-ai-area','space-root','core_ai_area','core_ai','核心 AI 区','◇','四类核心 AI 主线与私人 Notebook 的父空间。',0,40,'{"allowed_core_ai_types":["gemini","gpt","claude","grok"]}','{}','{}',10,0,NULL,'2026-06-25T00:00:00.000000Z','2026-06-25T00:00:00.000000Z','{"seeded_by":"M03"}');
INSERT INTO "spaces" VALUES('space-public-core-memory','space-root','public_core_memory_space','public_core_memory','公共核心长期记忆','□','默认仅核心 AI 可读的公共长期记忆入口。',0,40,'{"read":"core_ai_only"}','{"read":"denied"}','{"read":"denied"}',20,0,NULL,'2026-06-25T00:00:00.000000Z','2026-06-25T00:00:00.000000Z','{"seeded_by":"M03","embedding_model":"bge-v1.5"}');
INSERT INTO "spaces" VALUES('space-app-room-area','space-root','system_memory_space','app_room_area','应用房间区','▣','承载后续应用房间的统一父空间；M03 不实现具体房间业务。',0,40,'{}','{}','{}',30,0,NULL,'2026-06-25T00:00:00.000000Z','2026-06-25T00:00:00.000000Z','{"seeded_by":"M03"}');
INSERT INTO "spaces" VALUES('space-local-compression-config','space-root','local_compression_config_space','local_compression','本地压缩层配置','△','本地小模型压缩层配置入口；M03 不调用模型。',0,40,'{"read":"denied"}','{"read":"denied"}','{"role":"compression_worker_only"}',40,0,NULL,'2026-06-25T00:00:00.000000Z','2026-06-25T00:00:00.000000Z','{"seeded_by":"M03"}');
INSERT INTO "spaces" VALUES('space-core-gemini-mainline','space-core-ai-area','core_ai_mainline','core_ai_mainline','Gemini 主线','◇','Gemini 核心 AI 主线占位空间。',0,40,'{"core_ai_binding":"gemini"}','{}','{}',10,0,NULL,'2026-06-25T00:00:00.000000Z','2026-06-25T00:00:00.000000Z','{"core_ai_type":"gemini","seeded_by":"M03"}');
INSERT INTO "spaces" VALUES('space-core-gemini-notebook','space-core-ai-area','core_ai_private_notebook','core_ai_private_notebook','Gemini 私人 Notebook','◇','Gemini 私人 Notebook 占位空间；外接模型不可读。',0,40,'{"core_ai_binding":"gemini"}','{"read":"denied"}','{"read":"denied"}',11,0,NULL,'2026-06-25T00:00:00.000000Z','2026-06-25T00:00:00.000000Z','{"core_ai_type":"gemini","seeded_by":"M03"}');
INSERT INTO "spaces" VALUES('space-core-gpt-mainline','space-core-ai-area','core_ai_mainline','core_ai_mainline','GPT 主线','◇','GPT 核心 AI 主线占位空间。',0,40,'{"core_ai_binding":"gpt"}','{}','{}',20,0,NULL,'2026-06-25T00:00:00.000000Z','2026-06-25T00:00:00.000000Z','{"core_ai_type":"gpt","seeded_by":"M03"}');
INSERT INTO "spaces" VALUES('space-core-gpt-notebook','space-core-ai-area','core_ai_private_notebook','core_ai_private_notebook','GPT 私人 Notebook','◇','GPT 私人 Notebook 占位空间；外接模型不可读。',0,40,'{"core_ai_binding":"gpt"}','{"read":"denied"}','{"read":"denied"}',21,0,NULL,'2026-06-25T00:00:00.000000Z','2026-06-25T00:00:00.000000Z','{"core_ai_type":"gpt","seeded_by":"M03"}');
INSERT INTO "spaces" VALUES('space-core-claude-mainline','space-core-ai-area','core_ai_mainline','core_ai_mainline','Claude 主线','◇','Claude 核心 AI 主线占位空间。',0,40,'{"core_ai_binding":"claude"}','{}','{}',30,0,NULL,'2026-06-25T00:00:00.000000Z','2026-06-25T00:00:00.000000Z','{"core_ai_type":"claude","seeded_by":"M03"}');
INSERT INTO "spaces" VALUES('space-core-claude-notebook','space-core-ai-area','core_ai_private_notebook','core_ai_private_notebook','Claude 私人 Notebook','◇','Claude 私人 Notebook 占位空间；外接模型不可读。',0,40,'{"core_ai_binding":"claude"}','{"read":"denied"}','{"read":"denied"}',31,0,NULL,'2026-06-25T00:00:00.000000Z','2026-06-25T00:00:00.000000Z','{"core_ai_type":"claude","seeded_by":"M03"}');
INSERT INTO "spaces" VALUES('space-core-grok-mainline','space-core-ai-area','core_ai_mainline','core_ai_mainline','Grok 主线','◇','Grok 核心 AI 主线占位空间。',0,40,'{"core_ai_binding":"grok"}','{}','{}',40,0,NULL,'2026-06-25T00:00:00.000000Z','2026-06-25T00:00:00.000000Z','{"core_ai_type":"grok","seeded_by":"M03"}');
INSERT INTO "spaces" VALUES('space-core-grok-notebook','space-core-ai-area','core_ai_private_notebook','core_ai_private_notebook','Grok 私人 Notebook','◇','Grok 私人 Notebook 占位空间；外接模型不可读。',0,40,'{"core_ai_binding":"grok"}','{"read":"denied"}','{"read":"denied"}',41,0,NULL,'2026-06-25T00:00:00.000000Z','2026-06-25T00:00:00.000000Z','{"core_ai_type":"grok","seeded_by":"M03"}');
CREATE TABLE state_digests (
    id TEXT PRIMARY KEY,
    digest_type TEXT NOT NULL CHECK (digest_type IN ('core_ai_state', 'space_state', 'object_state', 'timeline_daily', 'timeline_weekly', 'timeline_monthly', 'project_phase')),
    owner_type TEXT NOT NULL CHECK (owner_type IN ('core_ai', 'space', 'object', 'project', 'conversation', 'global')),
    owner_id TEXT NOT NULL,
    core_ai_binding TEXT,
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    content_text TEXT NOT NULL CHECK (length(trim(content_text)) > 0),
    source_snapshot_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(source_snapshot_json)),
    generated_by_model_instance_id TEXT,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'stale', 'archived', 'superseded', 'candidate')),
    stale_after TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(generated_by_model_instance_id) REFERENCES model_instances(id) ON DELETE SET NULL
);
CREATE TABLE third_person_summary_slots (
    id TEXT PRIMARY KEY,
    source_core_ai_type TEXT CHECK (source_core_ai_type IN ('gemini', 'gpt', 'claude', 'grok')),
    target_core_ai_type TEXT CHECK (target_core_ai_type IN ('gemini', 'gpt', 'claude', 'grok')),
    source_conversation_id TEXT,
    source_message_range_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(source_message_range_json)),
    summary_text TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'candidate' CHECK (status IN ('candidate', 'confirmed', 'rejected', 'expired')),
    confirmed_by_user INTEGER NOT NULL DEFAULT 0 CHECK (confirmed_by_user IN (0, 1)),
    confirmed_at TEXT,
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(source_conversation_id) REFERENCES conversations(id) ON DELETE SET NULL
);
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
CREATE TABLE worldbook_entries (
    id TEXT PRIMARY KEY,
    owner_type TEXT NOT NULL CHECK (owner_type IN ('room', 'project', 'object')),
    owner_id TEXT NOT NULL CHECK (length(trim(owner_id)) > 0),
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    priority INTEGER NOT NULL DEFAULT 100 CHECK (priority BETWEEN 0 AND 1000),
    token_budget INTEGER NOT NULL DEFAULT 512 CHECK (token_budget BETWEEN 1 AND 8192),
    active_version_id TEXT,
    created_by_actor_type TEXT NOT NULL DEFAULT 'system',
    created_by_actor_id TEXT,
    created_via_pending_change_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    disabled_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(created_via_pending_change_id) REFERENCES pending_changes(id) ON DELETE SET NULL
);
CREATE TABLE worldbook_versions (
    id TEXT PRIMARY KEY,
    entry_id TEXT NOT NULL,
    version_number INTEGER NOT NULL CHECK (version_number >= 1),
    trigger_keywords_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(trigger_keywords_json)),
    content_text TEXT NOT NULL CHECK (length(trim(content_text)) > 0),
    content_hash TEXT NOT NULL CHECK (length(content_hash) = 64),
    created_by_actor_type TEXT NOT NULL DEFAULT 'system',
    created_by_actor_id TEXT,
    created_via_pending_change_id TEXT,
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(entry_id) REFERENCES worldbook_entries(id) ON DELETE CASCADE,
    FOREIGN KEY(created_via_pending_change_id) REFERENCES pending_changes(id) ON DELETE SET NULL,
    UNIQUE(entry_id, version_number)
);
CREATE TABLE write_command_receipts (
    id TEXT PRIMARY KEY,
    idempotency_scope TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    request_fingerprint TEXT NOT NULL,
    operation TEXT NOT NULL,
    pending_change_id TEXT,
    status TEXT NOT NULL CHECK (status IN ('proposed', 'approved', 'applying', 'applied', 'rejected', 'failed', 'expired')),
    response_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(response_json)),
    response_hash TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(pending_change_id) REFERENCES pending_changes(id) ON DELETE SET NULL,
    UNIQUE(idempotency_scope, idempotency_key)
);
CREATE UNIQUE INDEX settings_active_key_idx
ON settings(scope_type, COALESCE(scope_id, ''), key)
WHERE is_archived = 0;
CREATE UNIQUE INDEX prompt_versions_number_idx
ON prompt_versions(prompt_id, version_number);
CREATE UNIQUE INDEX prompt_versions_current_idx
ON prompt_versions(prompt_id)
WHERE is_current = 1 AND is_archived = 0;
CREATE INDEX logs_type_created_idx ON logs(log_type, created_at);
CREATE INDEX logs_target_idx ON logs(target_type, target_id);
CREATE INDEX logs_request_idx ON logs(request_id);
CREATE INDEX backups_status_created_idx ON backups(status, created_at);
CREATE UNIQUE INDEX spaces_single_root_idx
ON spaces(space_type)
WHERE space_type = 'root';
CREATE UNIQUE INDEX spaces_sibling_name_active_idx
ON spaces(parent_id, name)
WHERE is_archived = 0;
CREATE INDEX spaces_parent_sort_idx ON spaces(parent_id, sort_order, name);
CREATE INDEX spaces_type_archived_idx ON spaces(space_type, is_archived);
CREATE INDEX spaces_app_type_idx ON spaces(app_type);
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
CREATE INDEX core_ai_identities_current_model_idx
ON core_ai_identities(current_model_instance_id);
CREATE UNIQUE INDEX api_key_refs_active_alias_idx
ON api_key_refs(provider_name, key_alias)
WHERE is_active = 1;
CREATE INDEX api_key_refs_provider_active_idx
ON api_key_refs(provider_name, is_active);
CREATE INDEX provider_invocation_records_model_created_idx
ON provider_invocation_records(model_instance_id, started_at);
CREATE INDEX provider_invocation_records_status_idx
ON provider_invocation_records(status, error_code);
CREATE INDEX conversation_branches_conversation_idx
ON conversation_branches(conversation_id, created_at);
CREATE INDEX messages_conversation_branch_idx
ON messages(conversation_id, branch_id, created_at);
CREATE INDEX messages_parent_idx ON messages(parent_message_id);
CREATE INDEX messages_space_status_idx ON messages(space_id, status);
CREATE INDEX message_versions_message_idx
ON message_versions(message_id, version_number);
CREATE INDEX message_token_stats_message_idx
ON message_token_stats(message_id, created_at);
CREATE INDEX logs_scope_created_idx ON logs(scope_space_id, created_at);
CREATE INDEX logs_related_space_created_idx ON logs(related_space_id, created_at);
CREATE INDEX logs_action_created_idx ON logs(action_type, created_at);
CREATE INDEX logs_status_created_idx ON logs(status, created_at);
CREATE INDEX logs_privacy_created_idx ON logs(privacy_level, created_at);
CREATE INDEX logs_event_created_idx ON logs(event_name, created_at);
CREATE INDEX logs_idempotency_idx ON logs(idempotency_key);
CREATE INDEX policy_decisions_request_idx ON policy_decisions(request_id);
CREATE INDEX policy_decisions_actor_created_idx ON policy_decisions(actor_type, actor_id, created_at);
CREATE INDEX policy_decisions_resource_idx ON policy_decisions(resource_type, resource_id);
CREATE INDEX policy_decisions_decision_created_idx ON policy_decisions(decision, created_at);
CREATE INDEX policy_decisions_scope_created_idx ON policy_decisions(scope_space_id, created_at);
CREATE INDEX permission_confirmations_pending_idx ON permission_confirmations(pending_change_id, status);
CREATE INDEX permission_confirmations_policy_idx ON permission_confirmations(policy_decision_id, status);
CREATE INDEX permission_confirmations_expires_idx ON permission_confirmations(expires_at, status);
CREATE INDEX pending_changes_status_created_idx ON pending_changes(status, created_at);
CREATE INDEX pending_changes_scope_status_idx ON pending_changes(scope_space_id, status, created_at);
CREATE INDEX pending_changes_target_idx ON pending_changes(target_type, target_id);
CREATE INDEX pending_changes_policy_idx ON pending_changes(policy_decision_id);
CREATE INDEX core_ai_invocations_request_idx ON core_ai_invocation_records(request_id);
CREATE INDEX core_ai_invocations_conversation_idx ON core_ai_invocation_records(conversation_id, branch_id, started_at);
CREATE INDEX core_ai_invocations_core_status_idx ON core_ai_invocation_records(core_ai_type, status, started_at);
CREATE INDEX core_ai_invocations_provider_idx ON core_ai_invocation_records(provider_invocation_record_id);
CREATE INDEX core_ai_invocations_context_idx ON core_ai_invocation_records(context_record_id);
CREATE INDEX third_person_summary_target_status_idx ON third_person_summary_slots(target_core_ai_type, status, created_at);
CREATE INDEX third_person_summary_source_idx ON third_person_summary_slots(source_conversation_id, source_core_ai_type);
CREATE INDEX context_build_request_idx ON context_build_records(request_id);
CREATE INDEX context_build_conversation_idx ON context_build_records(conversation_id, branch_id, created_at);
CREATE INDEX context_build_model_idx ON context_build_records(model_instance_id, created_at);
CREATE INDEX context_build_status_idx ON context_build_records(status, created_at);
CREATE INDEX context_build_snapshot_idx ON context_build_records(snapshot_hash);
CREATE INDEX context_items_record_idx ON context_build_record_items(context_build_record_id, included, sort_order);
CREATE INDEX context_items_source_idx ON context_build_record_items(source_type, source_id);
CREATE INDEX context_source_status_record_idx ON context_source_status_records(context_build_record_id, source_type);
CREATE INDEX context_source_status_type_idx ON context_source_status_records(source_type, status);
CREATE INDEX memory_cards_scope_status_idx ON memory_cards(owner_scope, status, priority DESC, updated_at DESC);
CREATE INDEX memory_cards_owner_object_idx ON memory_cards(owner_object_id, status, priority DESC, updated_at DESC);
CREATE INDEX memory_cards_owner_space_idx ON memory_cards(owner_space_id, status, priority DESC, updated_at DESC);
CREATE INDEX memory_cards_status_created_idx ON memory_cards(status, created_at DESC);
CREATE INDEX memory_cards_source_message_idx ON memory_cards(source_message_id);
CREATE INDEX memory_cards_conflict_group_idx ON memory_cards(conflict_group_id);
CREATE INDEX memory_links_card_idx ON memory_links(memory_card_id, link_type, created_at DESC);
CREATE INDEX memory_links_target_idx ON memory_links(target_type, target_id, link_type);
CREATE UNIQUE INDEX embedding_models_single_default_idx ON embedding_models(is_default) WHERE is_default = 1;
CREATE INDEX embedding_models_status_idx ON embedding_models(status, model_key);
CREATE INDEX public_memory_chunks_card_idx ON public_memory_chunks(memory_card_id, status, chunk_index);
CREATE INDEX public_memory_chunks_hash_idx ON public_memory_chunks(content_hash);
CREATE INDEX public_memory_chunks_status_idx ON public_memory_chunks(status, chunk_type, updated_at DESC);
CREATE INDEX public_memory_embeddings_chunk_model_idx ON public_memory_embeddings(chunk_id, embedding_model_id, is_current);
CREATE INDEX public_memory_embeddings_card_model_idx ON public_memory_embeddings(memory_card_id, embedding_model_id, is_current);
CREATE INDEX public_memory_embeddings_status_idx ON public_memory_embeddings(status, embedding_model_key);
CREATE INDEX private_notebooks_core_identity_idx ON private_notebooks(core_ai_identity_id);
CREATE INDEX private_notebooks_space_idx ON private_notebooks(space_id);
CREATE INDEX private_notebook_databases_notebook_idx
ON private_notebook_databases(notebook_id, is_archived, sort_order);
CREATE INDEX private_notebook_pages_notebook_status_idx
ON private_notebook_pages(notebook_id, status, sort_order);
CREATE INDEX private_notebook_pages_database_idx
ON private_notebook_pages(database_id, status, sort_order);
CREATE INDEX private_notebook_pages_parent_idx
ON private_notebook_pages(parent_page_id, status, sort_order);
CREATE INDEX private_notebook_blocks_page_idx
ON private_notebook_blocks(page_id, status, sort_order);
CREATE INDEX private_notebook_blocks_parent_idx
ON private_notebook_blocks(parent_block_id, status, sort_order);
CREATE INDEX private_notebook_decorations_target_idx
ON private_notebook_decorations(target_type, target_id, status, created_at DESC);
CREATE INDEX reference_bridges_source_idx
ON reference_bridges(source_type, source_id, status);
CREATE INDEX reference_bridges_target_idx
ON reference_bridges(target_type, target_id, status);
CREATE INDEX reference_bridges_lifecycle_idx
ON reference_bridges(lifecycle, status, expires_at);
CREATE INDEX reference_bridges_snapshot_idx
ON reference_bridges(snapshot_hash);
CREATE INDEX reference_bridges_pending_idx
ON reference_bridges(created_via_pending_change_id);
CREATE INDEX external_api_configs_space_idx
ON external_api_configs(space_id, enabled, scope_type);
CREATE INDEX external_api_configs_model_instance_idx
ON external_api_configs(model_instance_id);
CREATE INDEX external_model_outputs_model_idx
ON external_model_outputs(model_instance_id, created_at);
CREATE INDEX external_model_outputs_export_idx
ON external_model_outputs(export_status, third_person_summary_slot_id);
CREATE INDEX local_compression_configs_model_idx
ON local_compression_configs(model_instance_id, enabled, runtime_role);
CREATE INDEX compression_task_records_config_idx
ON compression_task_records(config_id, started_at);
CREATE INDEX compression_task_records_model_idx
ON compression_task_records(model_instance_id, task_type, started_at);
CREATE INDEX backup_package_manifests_kind_status_idx
ON backup_package_manifests(package_kind, status, created_at);
CREATE INDEX data_transfer_records_operation_idx
ON data_transfer_records(operation, status, started_at);
CREATE INDEX data_transfer_records_package_idx
ON data_transfer_records(package_path);
CREATE UNIQUE INDEX provider_groups_single_default_idx
ON provider_groups(is_default)
WHERE is_default = 1;
CREATE UNIQUE INDEX provider_configs_group_name_idx
ON provider_configs(provider_group_id, name);
CREATE INDEX provider_configs_provider_enabled_idx
ON provider_configs(provider_name, enabled);
CREATE INDEX model_role_slots_category_idx
ON model_role_slots(role_category, enabled, sort_order);
CREATE UNIQUE INDEX model_role_assignments_unique_scope_idx
ON model_role_assignments(role_key, scope_type, COALESCE(scope_id, 'global'));
CREATE INDEX model_role_assignments_model_idx
ON model_role_assignments(model_instance_id, enabled);
CREATE INDEX projects_status_updated_idx
ON projects(status, updated_at DESC);
CREATE INDEX project_conversation_links_project_idx
ON project_conversation_links(project_id, created_at DESC);
CREATE INDEX project_files_project_idx
ON project_files(project_id, storage_status, updated_at DESC);
CREATE INDEX project_files_conversation_idx
ON project_files(conversation_id, context_enabled, updated_at DESC);
CREATE INDEX canvas_states_owner_idx
ON canvas_states(owner_type, owner_id);
CREATE INDEX canvas_tabs_state_order_idx
ON canvas_tabs(canvas_state_id, sort_order, tab_key);
CREATE INDEX python_sandbox_jobs_owner_idx
ON python_sandbox_jobs(project_id, conversation_id, updated_at DESC);
CREATE INDEX python_sandbox_jobs_status_idx
ON python_sandbox_jobs(status, updated_at DESC);
CREATE INDEX python_sandbox_files_job_idx
ON python_sandbox_files(job_id, file_role, display_name);
CREATE INDEX search_tool_configs_scope_idx
ON search_tool_configs(project_id, enabled, provider_name);
CREATE INDEX search_runs_owner_status_idx
ON search_runs(project_id, conversation_id, status, updated_at DESC);
CREATE INDEX search_evidence_items_run_idx
ON search_evidence_items(search_run_id, rank, id);
CREATE INDEX media_tool_configs_scope_idx
ON media_tool_configs(project_id, tool_kind, enabled);
CREATE INDEX media_assets_owner_idx
ON media_assets(project_id, conversation_id, asset_kind, updated_at DESC);
CREATE INDEX media_tasks_owner_status_idx
ON media_tasks(project_id, conversation_id, task_kind, status, updated_at DESC);
CREATE INDEX memory_cards_alive_signal_idx
ON memory_cards(memory_life_state, dont_surface, anchor_flag, signal_importance DESC, updated_at DESC);
CREATE INDEX memory_edges_source_idx
ON memory_edges(source_memory_id, is_active, weight DESC, updated_at DESC);
CREATE INDEX memory_edges_target_idx
ON memory_edges(target_memory_id, is_active, weight DESC, updated_at DESC);
CREATE INDEX memory_activation_logs_memory_idx
ON memory_activation_logs(memory_id, created_at DESC);
CREATE INDEX memory_activation_logs_context_idx
ON memory_activation_logs(context_build_record_id, activation_type);
CREATE INDEX state_digests_owner_idx
ON state_digests(owner_type, owner_id, status, updated_at DESC);
CREATE INDEX state_digests_core_idx
ON state_digests(core_ai_binding, digest_type, status, updated_at DESC);
CREATE INDEX corridor_notes_core_idx
ON corridor_notes(core_ai_binding, status, importance DESC, created_at DESC);
CREATE INDEX mcp_servers_scope_idx
ON mcp_servers(project_id, enabled, transport_type, updated_at DESC);
CREATE INDEX mcp_config_imports_scope_idx
ON mcp_config_imports(project_id, created_at DESC);
CREATE INDEX mcp_connection_diagnostics_server_idx
ON mcp_connection_diagnostics(server_id, created_at DESC);
CREATE INDEX mcp_server_tools_server_idx
ON mcp_server_tools(server_id, enabled, schema_status, tool_name);
CREATE INDEX mcp_tool_invocations_scope_idx
ON mcp_tool_invocations(project_id, conversation_id, status, updated_at DESC);
CREATE INDEX mcp_tool_invocations_server_idx
ON mcp_tool_invocations(server_id, tool_name, updated_at DESC);
CREATE INDEX cli_sessions_caller_idx
ON cli_sessions(caller_space_id, updated_at DESC);
CREATE INDEX cli_sessions_status_idx
ON cli_sessions(status, updated_at DESC);
CREATE INDEX cli_runs_session_idx
ON cli_runs(session_id, created_at DESC);
CREATE INDEX cli_runs_status_idx
ON cli_runs(status, updated_at DESC);
CREATE INDEX cli_events_run_idx
ON cli_events(run_id, sequence);
CREATE INDEX cli_change_sets_status_idx
ON cli_change_sets(status, updated_at DESC);
CREATE INDEX cli_change_files_set_idx
ON cli_change_files(change_set_id, relative_path);
CREATE INDEX cli_orchestrator_tasks_conversation_idx
ON cli_orchestrator_tasks(conversation_id, updated_at DESC);
CREATE INDEX cli_orchestrator_tasks_scope_idx
ON cli_orchestrator_tasks(caller_space_id, project_id, updated_at DESC);
CREATE INDEX cli_orchestrator_tasks_status_idx
ON cli_orchestrator_tasks(status, result_context_status, updated_at DESC);
CREATE UNIQUE INDEX cli_orchestrator_tasks_run_idx
ON cli_orchestrator_tasks(cli_run_id)
WHERE cli_run_id IS NOT NULL;
CREATE INDEX files_owner_idx ON files(owner_space_id, owner_project_id, created_at DESC);
CREATE INDEX files_checksum_idx ON files(checksum_sha256) WHERE checksum_sha256 <> '';
CREATE UNIQUE INDEX conversation_artifacts_idempotency_idx
ON conversation_artifacts(idempotency_key);
CREATE INDEX conversation_artifacts_conversation_idx
ON conversation_artifacts(conversation_id, lifecycle_status, created_at DESC);
CREATE INDEX conversation_artifacts_space_idx
ON conversation_artifacts(space_id, project_id, created_at DESC);
CREATE INDEX conversation_artifacts_type_idx
ON conversation_artifacts(artifact_type, lifecycle_status, created_at DESC);
CREATE UNIQUE INDEX artifact_versions_idempotency_idx
ON artifact_versions(idempotency_key);
CREATE INDEX artifact_versions_artifact_idx ON artifact_versions(artifact_id, version_number);
CREATE INDEX artifact_versions_checksum_idx ON artifact_versions(checksum_sha256);
CREATE INDEX artifact_versions_status_idx ON artifact_versions(status, created_at DESC);
CREATE INDEX artifact_sources_version_idx ON artifact_sources(artifact_version_id, created_at);
CREATE INDEX artifact_sources_origin_idx ON artifact_sources(source_type, source_id, source_version_id);
CREATE INDEX artifact_message_links_message_idx
ON artifact_message_links(message_id, message_version_id, created_at DESC);
CREATE INDEX artifact_ctx_links_context_idx
ON artifact_ctx_links(context_build_record_id, created_at DESC);
CREATE INDEX artifact_retention_review_idx ON artifact_retention_state(state, review_after);
CREATE UNIQUE INDEX retention_review_jobs_idempotency_idx
ON retention_review_jobs(idempotency_key);
CREATE INDEX retention_review_jobs_conversation_idx
ON retention_review_jobs(conversation_id, created_at DESC);
CREATE INDEX retention_review_jobs_status_idx
ON retention_review_jobs(status, created_at DESC);
CREATE UNIQUE INDEX reference_bridge_sessions_idempotency_idx
ON reference_bridge_sessions(idempotency_key);
CREATE INDEX reference_bridge_sessions_target_status_idx
ON reference_bridge_sessions(target_conversation_id, status, created_at DESC);
CREATE INDEX reference_bridge_sessions_source_idx
ON reference_bridge_sessions(source_conversation_id, created_at DESC);
CREATE INDEX reference_bridge_selections_session_idx
ON reference_bridge_selections(session_id, display_order, id);
CREATE INDEX reference_bridge_selections_source_idx
ON reference_bridge_selections(selection_type, source_id, source_version_id);
CREATE UNIQUE INDEX reference_bridge_packages_idempotency_idx
ON reference_bridge_packages(idempotency_key);
CREATE INDEX reference_bridge_packages_target_idx
ON reference_bridge_packages(target_conversation_id, status, created_at DESC);
CREATE INDEX reference_bridge_package_items_package_idx
ON reference_bridge_package_items(package_id, item_order);
CREATE UNIQUE INDEX purge_transactions_idempotency_idx
ON purge_transactions(idempotency_key);
CREATE INDEX purge_transactions_conversation_idx
ON purge_transactions(conversation_id, created_at DESC);
CREATE INDEX purge_transactions_review_idx
ON purge_transactions(retention_review_job_id, created_at DESC);
CREATE INDEX purge_transactions_status_idx
ON purge_transactions(status, created_at DESC);
CREATE INDEX purge_transaction_items_transaction_idx
ON purge_transaction_items(purge_transaction_id, item_type, status, created_at);
CREATE UNIQUE INDEX notebook_access_requests_idempotency_idx
ON notebook_access_requests(requester_session_id_hash, idempotency_key);
CREATE INDEX notebook_access_requests_status_idx
ON notebook_access_requests(status, requested_at);
CREATE INDEX notebook_access_requests_target_idx
ON notebook_access_requests(target_core_ai_binding, target_notebook_id, status);
CREATE UNIQUE INDEX notebook_access_requests_one_active_idx
ON notebook_access_requests(requester_session_id_hash, target_core_ai_binding)
WHERE status IN ('requested', 'code_issued');
CREATE INDEX notebook_access_grants_status_expiry_idx
ON notebook_access_grants(status, expires_at);
CREATE INDEX notebook_read_sessions_scope_idx
ON notebook_read_sessions(requester_session_id_hash, target_core_ai_binding, status, expires_at);
CREATE UNIQUE INDEX pending_changes_scoped_idempotency_unique_idx
ON pending_changes(idempotency_scope, idempotency_key)
WHERE idempotency_key IS NOT NULL AND idempotency_key != '';
CREATE INDEX pending_action_items_parent_status_idx
ON pending_action_items(pending_change_id, status, item_index);
CREATE INDEX pending_action_items_target_idx
ON pending_action_items(target_type, target_id);
CREATE INDEX permission_confirmation_items_parent_idx
ON permission_confirmation_items(pending_change_id, confirmation_id);
CREATE INDEX pending_execution_reviews_parent_idx
ON pending_execution_reviews(pending_change_id, reviewed_at);
CREATE INDEX write_command_receipts_pending_idx
ON write_command_receipts(pending_change_id, status);
CREATE INDEX pending_external_executions_status_idx
ON pending_external_executions(status, updated_at);
CREATE INDEX capability_registry_kind_state_idx
ON capability_registry(capability_kind, lifecycle_state, enabled, capability_key);
CREATE INDEX space_capability_bindings_space_idx
ON space_capability_bindings(space_id, enabled, capability_id);
CREATE INDEX turn_capability_selections_turn_idx
ON turn_capability_selections(turn_id, space_id, enabled, capability_id);
CREATE INDEX capability_invocations_turn_idx
ON capability_invocations(turn_id, space_id, status, started_at);
CREATE INDEX capability_invocations_capability_idx
ON capability_invocations(capability_id, status, started_at);
CREATE INDEX capability_effective_snapshots_scope_idx
ON capability_effective_snapshots(space_id, turn_id, created_at);
CREATE UNIQUE INDEX memory_recall_configs_one_active_idx
ON memory_recall_configs(is_active) WHERE is_active = 1;
CREATE INDEX memory_recall_runs_context_idx
ON memory_recall_runs(context_build_record_id, created_at DESC);
CREATE INDEX memory_recall_runs_model_scope_idx
ON memory_recall_runs(model_instance_id, space_id, object_id, created_at DESC);
CREATE INDEX memory_recall_candidates_run_rank_idx
ON memory_recall_candidates(recall_run_id, permission_result, sent DESC, rank_number ASC, final_score DESC);
CREATE INDEX memory_recall_candidates_memory_idx
ON memory_recall_candidates(memory_card_id, created_at DESC);
CREATE INDEX future_hooks_owner_due_idx
ON future_hooks(owner_type, owner_id, status, trigger_at, updated_at DESC);
CREATE INDEX capability_context_results_scope_idx
ON capability_context_results(space_id, turn_id, context_status, updated_at DESC);
CREATE INDEX capability_context_results_source_idx
ON capability_context_results(source_type, source_id, updated_at DESC);
CREATE UNIQUE INDEX python_sandbox_jobs_capability_invocation_uidx
ON python_sandbox_jobs(capability_invocation_id)
WHERE capability_invocation_id IS NOT NULL;
CREATE UNIQUE INDEX python_sandbox_jobs_capability_result_uidx
ON python_sandbox_jobs(capability_context_result_id)
WHERE capability_context_result_id IS NOT NULL;
CREATE UNIQUE INDEX cli_runs_capability_invocation_uidx
ON cli_runs(capability_invocation_id)
WHERE capability_invocation_id IS NOT NULL;
CREATE UNIQUE INDEX cli_runs_capability_result_uidx
ON cli_runs(capability_context_result_id)
WHERE capability_context_result_id IS NOT NULL;
CREATE INDEX cli_runtime_readiness_lookup_idx
ON cli_runtime_readiness_reports(workspace_root, config_sha256, created_at DESC);
CREATE INDEX cli_runtime_readiness_status_idx
ON cli_runtime_readiness_reports(status, expires_at);
CREATE INDEX cli_sessions_readiness_report_idx
ON cli_sessions(readiness_report_id)
WHERE readiness_report_id IS NOT NULL;
CREATE UNIQUE INDEX search_runs_capability_invocation_uidx
ON search_runs(capability_invocation_id)
WHERE capability_invocation_id IS NOT NULL;
CREATE UNIQUE INDEX search_runs_capability_result_uidx
ON search_runs(capability_context_result_id)
WHERE capability_context_result_id IS NOT NULL;
CREATE INDEX search_runs_execution_mode_idx
ON search_runs(execution_mode, provider_name, updated_at DESC);
CREATE UNIQUE INDEX mcp_tool_invocations_capability_invocation_uidx
ON mcp_tool_invocations(capability_invocation_id)
WHERE capability_invocation_id IS NOT NULL;
CREATE UNIQUE INDEX mcp_tool_invocations_capability_result_uidx
ON mcp_tool_invocations(capability_context_result_id)
WHERE capability_context_result_id IS NOT NULL;
CREATE INDEX mcp_tool_invocations_execution_mode_idx
ON mcp_tool_invocations(execution_mode, status, updated_at DESC);
CREATE UNIQUE INDEX media_tasks_capability_invocation_uidx
ON media_tasks(capability_invocation_id)
WHERE capability_invocation_id IS NOT NULL;
CREATE UNIQUE INDEX media_tasks_capability_result_uidx
ON media_tasks(capability_context_result_id)
WHERE capability_context_result_id IS NOT NULL;
CREATE INDEX media_tasks_execution_mode_idx
ON media_tasks(execution_mode, provider_name, status, updated_at DESC);
CREATE INDEX skill_definitions_enabled_idx
ON skill_definitions(enabled, skill_key);
CREATE INDEX skill_versions_skill_idx
ON skill_versions(skill_id, version_number DESC);
CREATE INDEX space_skill_bindings_space_idx
ON space_skill_bindings(space_id, enabled, skill_id);
CREATE INDEX skill_runs_scope_idx
ON skill_runs(space_id, turn_id, created_at DESC);
CREATE INDEX skill_runs_skill_idx
ON skill_runs(skill_id, skill_version_id, created_at DESC);
CREATE INDEX worldbook_entries_owner_idx
ON worldbook_entries(owner_type, owner_id, enabled, priority DESC, updated_at DESC);
CREATE INDEX worldbook_versions_entry_idx
ON worldbook_versions(entry_id, version_number DESC);
COMMIT;
