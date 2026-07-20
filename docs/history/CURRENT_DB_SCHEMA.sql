CREATE UNIQUE INDEX api_key_refs_active_alias_idx
ON api_key_refs(provider_name, key_alias)
WHERE is_active = 1;

CREATE INDEX api_key_refs_provider_active_idx
ON api_key_refs(provider_name, is_active);

CREATE INDEX backup_package_manifests_kind_status_idx
ON backup_package_manifests(package_kind, status, created_at);

CREATE INDEX backups_status_created_idx ON backups(status, created_at);

CREATE INDEX canvas_states_owner_idx
ON canvas_states(owner_type, owner_id);

CREATE INDEX canvas_tabs_state_order_idx
ON canvas_tabs(canvas_state_id, sort_order, tab_key);

CREATE INDEX compression_task_records_config_idx
ON compression_task_records(config_id, started_at);

CREATE INDEX compression_task_records_model_idx
ON compression_task_records(model_instance_id, task_type, started_at);

CREATE INDEX context_build_conversation_idx ON context_build_records(conversation_id, branch_id, created_at);

CREATE INDEX context_build_model_idx ON context_build_records(model_instance_id, created_at);

CREATE INDEX context_build_request_idx ON context_build_records(request_id);

CREATE INDEX context_build_snapshot_idx ON context_build_records(snapshot_hash);

CREATE INDEX context_build_status_idx ON context_build_records(status, created_at);

CREATE INDEX context_items_record_idx ON context_build_record_items(context_build_record_id, included, sort_order);

CREATE INDEX context_items_source_idx ON context_build_record_items(source_type, source_id);

CREATE INDEX context_source_status_record_idx ON context_source_status_records(context_build_record_id, source_type);

CREATE INDEX context_source_status_type_idx ON context_source_status_records(source_type, status);

CREATE INDEX conversation_branches_conversation_idx
ON conversation_branches(conversation_id, created_at);

CREATE INDEX core_ai_identities_current_model_idx
ON core_ai_identities(current_model_instance_id);

CREATE INDEX core_ai_invocations_context_idx ON core_ai_invocation_records(context_record_id);

CREATE INDEX core_ai_invocations_conversation_idx ON core_ai_invocation_records(conversation_id, branch_id, started_at);

CREATE INDEX core_ai_invocations_core_status_idx ON core_ai_invocation_records(core_ai_type, status, started_at);

CREATE INDEX core_ai_invocations_provider_idx ON core_ai_invocation_records(provider_invocation_record_id);

CREATE INDEX core_ai_invocations_request_idx ON core_ai_invocation_records(request_id);

CREATE INDEX corridor_notes_core_idx
ON corridor_notes(core_ai_binding, status, importance DESC, created_at DESC);

CREATE INDEX data_transfer_records_operation_idx
ON data_transfer_records(operation, status, started_at);

CREATE INDEX data_transfer_records_package_idx
ON data_transfer_records(package_path);

CREATE UNIQUE INDEX embedding_models_single_default_idx ON embedding_models(is_default) WHERE is_default = 1;

CREATE INDEX embedding_models_status_idx ON embedding_models(status, model_key);

CREATE INDEX external_api_configs_model_instance_idx
ON external_api_configs(model_instance_id);

CREATE INDEX external_api_configs_space_idx
ON external_api_configs(space_id, enabled, scope_type);

CREATE INDEX external_model_outputs_export_idx
ON external_model_outputs(export_status, third_person_summary_slot_id);

CREATE INDEX external_model_outputs_model_idx
ON external_model_outputs(model_instance_id, created_at);

CREATE INDEX local_compression_configs_model_idx
ON local_compression_configs(model_instance_id, enabled, runtime_role);

CREATE INDEX logs_action_created_idx ON logs(action_type, created_at);

CREATE INDEX logs_event_created_idx ON logs(event_name, created_at);

CREATE INDEX logs_idempotency_idx ON logs(idempotency_key);

CREATE INDEX logs_privacy_created_idx ON logs(privacy_level, created_at);

CREATE INDEX logs_related_space_created_idx ON logs(related_space_id, created_at);

CREATE INDEX logs_request_idx ON logs(request_id);

CREATE INDEX logs_scope_created_idx ON logs(scope_space_id, created_at);

CREATE INDEX logs_status_created_idx ON logs(status, created_at);

CREATE INDEX logs_target_idx ON logs(target_type, target_id);

CREATE INDEX logs_type_created_idx ON logs(log_type, created_at);

CREATE INDEX media_assets_owner_idx
ON media_assets(project_id, conversation_id, asset_kind, updated_at DESC);

CREATE INDEX media_tasks_owner_status_idx
ON media_tasks(project_id, conversation_id, task_kind, status, updated_at DESC);

CREATE INDEX media_tool_configs_scope_idx
ON media_tool_configs(project_id, tool_kind, enabled);

CREATE INDEX memory_activation_logs_context_idx
ON memory_activation_logs(context_build_record_id, activation_type);

CREATE INDEX memory_activation_logs_memory_idx
ON memory_activation_logs(memory_id, created_at DESC);

CREATE INDEX memory_cards_alive_signal_idx
ON memory_cards(memory_life_state, dont_surface, anchor_flag, signal_importance DESC, updated_at DESC);

CREATE INDEX memory_cards_conflict_group_idx ON memory_cards(conflict_group_id);

CREATE INDEX memory_cards_owner_object_idx ON memory_cards(owner_object_id, status, priority DESC, updated_at DESC);

CREATE INDEX memory_cards_owner_space_idx ON memory_cards(owner_space_id, status, priority DESC, updated_at DESC);

CREATE INDEX memory_cards_scope_status_idx ON memory_cards(owner_scope, status, priority DESC, updated_at DESC);

CREATE INDEX memory_cards_source_message_idx ON memory_cards(source_message_id);

CREATE INDEX memory_cards_status_created_idx ON memory_cards(status, created_at DESC);

CREATE INDEX memory_edges_source_idx
ON memory_edges(source_memory_id, is_active, weight DESC, updated_at DESC);

CREATE INDEX memory_edges_target_idx
ON memory_edges(target_memory_id, is_active, weight DESC, updated_at DESC);

CREATE INDEX memory_links_card_idx ON memory_links(memory_card_id, link_type, created_at DESC);

CREATE INDEX memory_links_target_idx ON memory_links(target_type, target_id, link_type);

CREATE INDEX message_token_stats_message_idx
ON message_token_stats(message_id, created_at);

CREATE INDEX message_versions_message_idx
ON message_versions(message_id, version_number);

CREATE INDEX messages_conversation_branch_idx
ON messages(conversation_id, branch_id, created_at);

CREATE INDEX messages_parent_idx ON messages(parent_message_id);

CREATE INDEX messages_space_status_idx ON messages(space_id, status);

CREATE INDEX model_instances_identity_idx
ON model_instances(system_identity_type, core_ai_binding, enabled);

CREATE UNIQUE INDEX model_instances_one_active_default_core_idx
ON model_instances(core_ai_binding)
WHERE system_identity_type = 'core_ai'
  AND core_ai_binding IS NOT NULL
  AND enabled = 1
  AND is_default_for_binding = 1;

CREATE INDEX model_instances_owner_scope_idx
ON model_instances(owner_scope_type, owner_space_id, owner_object_id);

CREATE INDEX model_role_assignments_model_idx
ON model_role_assignments(model_instance_id, enabled);

CREATE UNIQUE INDEX model_role_assignments_unique_scope_idx
ON model_role_assignments(role_key, scope_type, COALESCE(scope_id, 'global'));

CREATE INDEX model_role_slots_category_idx
ON model_role_slots(role_category, enabled, sort_order);

CREATE UNIQUE INDEX pending_changes_idempotency_unique_idx
ON pending_changes(idempotency_key)
WHERE idempotency_key IS NOT NULL AND idempotency_key != '';

CREATE INDEX pending_changes_policy_idx ON pending_changes(policy_decision_id);

CREATE INDEX pending_changes_scope_status_idx ON pending_changes(scope_space_id, status, created_at);

CREATE INDEX pending_changes_status_created_idx ON pending_changes(status, created_at);

CREATE INDEX pending_changes_target_idx ON pending_changes(target_type, target_id);

CREATE INDEX permission_confirmations_expires_idx ON permission_confirmations(expires_at, status);

CREATE INDEX permission_confirmations_pending_idx ON permission_confirmations(pending_change_id, status);

CREATE INDEX permission_confirmations_policy_idx ON permission_confirmations(policy_decision_id, status);

CREATE INDEX policy_decisions_actor_created_idx ON policy_decisions(actor_type, actor_id, created_at);

CREATE INDEX policy_decisions_decision_created_idx ON policy_decisions(decision, created_at);

CREATE INDEX policy_decisions_request_idx ON policy_decisions(request_id);

CREATE INDEX policy_decisions_resource_idx ON policy_decisions(resource_type, resource_id);

CREATE INDEX policy_decisions_scope_created_idx ON policy_decisions(scope_space_id, created_at);

CREATE INDEX private_notebook_blocks_page_idx
ON private_notebook_blocks(page_id, status, sort_order);

CREATE INDEX private_notebook_blocks_parent_idx
ON private_notebook_blocks(parent_block_id, status, sort_order);

CREATE INDEX private_notebook_databases_notebook_idx
ON private_notebook_databases(notebook_id, is_archived, sort_order);

CREATE INDEX private_notebook_decorations_target_idx
ON private_notebook_decorations(target_type, target_id, status, created_at DESC);

CREATE INDEX private_notebook_pages_database_idx
ON private_notebook_pages(database_id, status, sort_order);

CREATE INDEX private_notebook_pages_notebook_status_idx
ON private_notebook_pages(notebook_id, status, sort_order);

CREATE INDEX private_notebook_pages_parent_idx
ON private_notebook_pages(parent_page_id, status, sort_order);

CREATE INDEX private_notebooks_core_identity_idx ON private_notebooks(core_ai_identity_id);

CREATE INDEX private_notebooks_space_idx ON private_notebooks(space_id);

CREATE INDEX project_conversation_links_project_idx
ON project_conversation_links(project_id, created_at DESC);

CREATE INDEX project_files_conversation_idx
ON project_files(conversation_id, context_enabled, updated_at DESC);

CREATE INDEX project_files_project_idx
ON project_files(project_id, storage_status, updated_at DESC);

CREATE INDEX projects_status_updated_idx
ON projects(status, updated_at DESC);

CREATE UNIQUE INDEX prompt_versions_current_idx
ON prompt_versions(prompt_id)
WHERE is_current = 1 AND is_archived = 0;

CREATE UNIQUE INDEX prompt_versions_number_idx
ON prompt_versions(prompt_id, version_number);

CREATE UNIQUE INDEX provider_configs_group_name_idx
ON provider_configs(provider_group_id, name);

CREATE INDEX provider_configs_provider_enabled_idx
ON provider_configs(provider_name, enabled);

CREATE UNIQUE INDEX provider_groups_single_default_idx
ON provider_groups(is_default)
WHERE is_default = 1;

CREATE INDEX provider_invocation_records_model_created_idx
ON provider_invocation_records(model_instance_id, started_at);

CREATE INDEX provider_invocation_records_status_idx
ON provider_invocation_records(status, error_code);

CREATE INDEX public_memory_chunks_card_idx ON public_memory_chunks(memory_card_id, status, chunk_index);

CREATE INDEX public_memory_chunks_hash_idx ON public_memory_chunks(content_hash);

CREATE INDEX public_memory_chunks_status_idx ON public_memory_chunks(status, chunk_type, updated_at DESC);

CREATE INDEX public_memory_embeddings_card_model_idx ON public_memory_embeddings(memory_card_id, embedding_model_id, is_current);

CREATE INDEX public_memory_embeddings_chunk_model_idx ON public_memory_embeddings(chunk_id, embedding_model_id, is_current);

CREATE INDEX public_memory_embeddings_status_idx ON public_memory_embeddings(status, embedding_model_key);

CREATE INDEX python_sandbox_files_job_idx
ON python_sandbox_files(job_id, file_role, display_name);

CREATE INDEX python_sandbox_jobs_owner_idx
ON python_sandbox_jobs(project_id, conversation_id, updated_at DESC);

CREATE INDEX python_sandbox_jobs_status_idx
ON python_sandbox_jobs(status, updated_at DESC);

CREATE INDEX reference_bridges_lifecycle_idx
ON reference_bridges(lifecycle, status, expires_at);

CREATE INDEX reference_bridges_pending_idx
ON reference_bridges(created_via_pending_change_id);

CREATE INDEX reference_bridges_snapshot_idx
ON reference_bridges(snapshot_hash);

CREATE INDEX reference_bridges_source_idx
ON reference_bridges(source_type, source_id, status);

CREATE INDEX reference_bridges_target_idx
ON reference_bridges(target_type, target_id, status);

CREATE INDEX search_evidence_items_run_idx
ON search_evidence_items(search_run_id, rank, id);

CREATE INDEX search_runs_owner_status_idx
ON search_runs(project_id, conversation_id, status, updated_at DESC);

CREATE INDEX search_tool_configs_scope_idx
ON search_tool_configs(project_id, enabled, provider_name);

CREATE UNIQUE INDEX settings_active_key_idx
ON settings(scope_type, COALESCE(scope_id, ''), key)
WHERE is_archived = 0;

CREATE INDEX spaces_app_type_idx ON spaces(app_type);

CREATE INDEX spaces_parent_sort_idx ON spaces(parent_id, sort_order, name);

CREATE UNIQUE INDEX spaces_sibling_name_active_idx
ON spaces(parent_id, name)
WHERE is_archived = 0;

CREATE UNIQUE INDEX spaces_single_root_idx
ON spaces(space_type)
WHERE space_type = 'root';

CREATE INDEX spaces_type_archived_idx ON spaces(space_type, is_archived);

CREATE INDEX state_digests_core_idx
ON state_digests(core_ai_binding, digest_type, status, updated_at DESC);

CREATE INDEX state_digests_owner_idx
ON state_digests(owner_type, owner_id, status, updated_at DESC);

CREATE INDEX third_person_summary_source_idx ON third_person_summary_slots(source_conversation_id, source_core_ai_type);

CREATE INDEX third_person_summary_target_status_idx ON third_person_summary_slots(target_core_ai_type, status, created_at);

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
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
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
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    FOREIGN KEY(scope_space_id) REFERENCES spaces(id) ON DELETE SET NULL,
    FOREIGN KEY(policy_decision_id) REFERENCES policy_decisions(id) ON DELETE SET NULL,
    FOREIGN KEY(confirmation_id) REFERENCES permission_confirmations(id) ON DELETE SET NULL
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
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
    CHECK (project_id IS NOT NULL OR conversation_id IS NOT NULL),
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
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

CREATE TABLE schema_migrations (
    version TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    checksum TEXT NOT NULL,
    applied_at TEXT NOT NULL,
    execution_ms INTEGER NOT NULL CHECK (execution_ms >= 0),
    success INTEGER NOT NULL DEFAULT 1 CHECK (success IN (0, 1))
);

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
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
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
