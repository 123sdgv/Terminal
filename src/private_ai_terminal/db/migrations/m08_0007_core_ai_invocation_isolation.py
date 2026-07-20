"""M08 Core AI invocation lifecycle and mainline isolation records."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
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

CREATE INDEX core_ai_invocations_request_idx ON core_ai_invocation_records(request_id);
CREATE INDEX core_ai_invocations_conversation_idx ON core_ai_invocation_records(conversation_id, branch_id, started_at);
CREATE INDEX core_ai_invocations_core_status_idx ON core_ai_invocation_records(core_ai_type, status, started_at);
CREATE INDEX core_ai_invocations_provider_idx ON core_ai_invocation_records(provider_invocation_record_id);
CREATE INDEX core_ai_invocations_context_idx ON core_ai_invocation_records(context_record_id);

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

CREATE INDEX third_person_summary_target_status_idx ON third_person_summary_slots(target_core_ai_type, status, created_at);
CREATE INDEX third_person_summary_source_idx ON third_person_summary_slots(source_conversation_id, source_core_ai_type);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS third_person_summary_source_idx;
DROP INDEX IF EXISTS third_person_summary_target_status_idx;
DROP TABLE IF EXISTS third_person_summary_slots;
DROP INDEX IF EXISTS core_ai_invocations_context_idx;
DROP INDEX IF EXISTS core_ai_invocations_provider_idx;
DROP INDEX IF EXISTS core_ai_invocations_core_status_idx;
DROP INDEX IF EXISTS core_ai_invocations_conversation_idx;
DROP INDEX IF EXISTS core_ai_invocations_request_idx;
DROP TABLE IF EXISTS core_ai_invocation_records;
"""

MIGRATION = Migration(
    version="20260625_0007_m08_core_ai_invocation_isolation",
    name="M08 core AI invocation lifecycle and mainline isolation",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
