"""M23 provider registry, model catalog cache, and model role slots."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
CREATE TABLE provider_groups (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE CHECK (length(trim(name)) > 0),
    sort_order INTEGER NOT NULL DEFAULT 100,
    is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json))
);

CREATE UNIQUE INDEX provider_groups_single_default_idx
ON provider_groups(is_default)
WHERE is_default = 1;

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

CREATE UNIQUE INDEX provider_configs_group_name_idx
ON provider_configs(provider_group_id, name);

CREATE INDEX provider_configs_provider_enabled_idx
ON provider_configs(provider_name, enabled);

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

CREATE INDEX model_role_slots_category_idx
ON model_role_slots(role_category, enabled, sort_order);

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

CREATE UNIQUE INDEX model_role_assignments_unique_scope_idx
ON model_role_assignments(role_key, scope_type, COALESCE(scope_id, 'global'));

CREATE INDEX model_role_assignments_model_idx
ON model_role_assignments(model_instance_id, enabled);

INSERT INTO provider_groups(id, name, sort_order, is_default, created_at, updated_at, metadata_json)
VALUES ('provider_group_default', '默认组', 0, 1, '2026-06-29T00:00:00.000000Z', '2026-06-29T00:00:00.000000Z', '{"seeded_by":"m23"}');

INSERT INTO model_role_slots(
    id, role_key, display_name, role_category, description,
    allowed_identity_types_json, allowed_runtime_roles_json, is_required, enabled, sort_order,
    created_at, updated_at, metadata_json
)
VALUES
('role_main_chat', 'main_chat', '主聊天模型', 'chat', '面向用户的主聊天槽位；身份仍由 model_instance 显式绑定决定。', '["core_ai"]', '["main_chat"]', 1, 1, 10, '2026-06-29T00:00:00.000000Z', '2026-06-29T00:00:00.000000Z', '{"seeded_by":"m23"}'),
('role_core_ai_gemini', 'core_ai_gemini', 'Gemini 当前底层模型', 'core_ai', 'Gemini 核心 AI 的当前底层实现模型槽位。', '["core_ai"]', '["main_chat"]', 1, 1, 20, '2026-06-29T00:00:00.000000Z', '2026-06-29T00:00:00.000000Z', '{"core_ai_binding":"gemini","seeded_by":"m23"}'),
('role_core_ai_gpt', 'core_ai_gpt', 'GPT 当前底层模型', 'core_ai', 'GPT 核心 AI 的当前底层实现模型槽位。', '["core_ai"]', '["main_chat"]', 1, 1, 21, '2026-06-29T00:00:00.000000Z', '2026-06-29T00:00:00.000000Z', '{"core_ai_binding":"gpt","seeded_by":"m23"}'),
('role_core_ai_claude', 'core_ai_claude', 'Claude 当前底层模型', 'core_ai', 'Claude 核心 AI 的当前底层实现模型槽位。', '["core_ai"]', '["main_chat"]', 1, 1, 22, '2026-06-29T00:00:00.000000Z', '2026-06-29T00:00:00.000000Z', '{"core_ai_binding":"claude","seeded_by":"m23"}'),
('role_core_ai_grok', 'core_ai_grok', 'Grok 当前底层模型', 'core_ai', 'Grok 核心 AI 的当前底层实现模型槽位。', '["core_ai"]', '["main_chat"]', 1, 1, 23, '2026-06-29T00:00:00.000000Z', '2026-06-29T00:00:00.000000Z', '{"core_ai_binding":"grok","seeded_by":"m23"}'),
('role_room_external', 'room_external_model', '房间 / Project 外接模型', 'external', '当前房间或未来 Project 的受限外接模型槽位。', '["room_external_model","tool_model"]', '["creative_assistant","html_code_helper","document_summary","tool_helper","none"]', 0, 1, 30, '2026-06-29T00:00:00.000000Z', '2026-06-29T00:00:00.000000Z', '{"seeded_by":"m23"}'),
('role_organizer', 'organizer', '整理模型', 'organizer', '压缩、总结、摘要、翻译的第一版合并整理槽位。', '["compression_worker","tool_model","room_external_model"]', '["document_summary","chat_short_summary","title_generator","tag_generator","system_organizer","tool_helper","none"]', 0, 1, 40, '2026-06-29T00:00:00.000000Z', '2026-06-29T00:00:00.000000Z', '{"seeded_by":"m23"}'),
('role_search_compressor', 'search_compressor', '搜索整理模型', 'search', '搜索结果去重、摘要、证据包整理槽位；不做最终回答和权限判断。', '["compression_worker","tool_model","room_external_model"]', '["search_compressor","system_organizer","tool_helper","none"]', 0, 1, 50, '2026-06-29T00:00:00.000000Z', '2026-06-29T00:00:00.000000Z', '{"seeded_by":"m23"}'),
('role_ocr', 'ocr', 'OCR 模型', 'vision', '图片文字识别槽位。', '["tool_model","room_external_model"]', '["tool_helper","document_summary","none"]', 0, 1, 60, '2026-06-29T00:00:00.000000Z', '2026-06-29T00:00:00.000000Z', '{"seeded_by":"m23"}'),
('role_image_understanding', 'image_understanding', '图片理解模型', 'vision', '图片理解与视觉问答槽位。', '["tool_model","room_external_model","core_ai"]', '["tool_helper","main_chat","none"]', 0, 1, 61, '2026-06-29T00:00:00.000000Z', '2026-06-29T00:00:00.000000Z', '{"seeded_by":"m23"}'),
('role_image_generation', 'image_generation', '生图模型', 'image', '图片生成模型槽位；生成结果后续进入 Artifact / Canvas。', '["tool_model","room_external_model"]', '["tool_helper","none"]', 0, 1, 70, '2026-06-29T00:00:00.000000Z', '2026-06-29T00:00:00.000000Z', '{"seeded_by":"m23"}'),
('role_speech_to_text', 'speech_to_text', '语音转文字模型', 'audio', '语音转文字槽位。', '["tool_model","room_external_model"]', '["tool_helper","document_summary","none"]', 0, 1, 80, '2026-06-29T00:00:00.000000Z', '2026-06-29T00:00:00.000000Z', '{"seeded_by":"m23"}'),
('role_text_to_speech', 'text_to_speech', '文字转语音模型', 'audio', '文字转语音和回复朗读槽位。', '["tool_model","room_external_model"]', '["tool_helper","none"]', 0, 1, 81, '2026-06-29T00:00:00.000000Z', '2026-06-29T00:00:00.000000Z', '{"seeded_by":"m23"}'),
('role_embedding', 'embedding', 'Embedding / BGE 模型', 'embedding', '向量检索与 BGE 兼容模型槽位。', '["tool_model","compression_worker"]', '["tool_helper","system_organizer","none"]', 0, 1, 90, '2026-06-29T00:00:00.000000Z', '2026-06-29T00:00:00.000000Z', '{"seeded_by":"m23"}'),
('role_code_assistant', 'code_assistant', '代码辅助模型', 'code', '代码解释、补全和沙盒前置辅助槽位。', '["tool_model","room_external_model","core_ai"]', '["html_code_helper","tool_helper","main_chat","none"]', 0, 1, 100, '2026-06-29T00:00:00.000000Z', '2026-06-29T00:00:00.000000Z', '{"seeded_by":"m23"}'),
('role_fallback', 'fallback', '备用降级模型', 'fallback', '供应商失败、整理失败或工具失败时的备用槽位。', '["core_ai","room_external_model","compression_worker","tool_model"]', '["main_chat","document_summary","search_compressor","system_organizer","tool_helper","none"]', 0, 1, 110, '2026-06-29T00:00:00.000000Z', '2026-06-29T00:00:00.000000Z', '{"seeded_by":"m23"}');
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS model_role_assignments_model_idx;
DROP INDEX IF EXISTS model_role_assignments_unique_scope_idx;
DROP TABLE IF EXISTS model_role_assignments;
DROP INDEX IF EXISTS model_role_slots_category_idx;
DROP TABLE IF EXISTS model_role_slots;
DROP INDEX IF EXISTS provider_configs_provider_enabled_idx;
DROP INDEX IF EXISTS provider_configs_group_name_idx;
DROP TABLE IF EXISTS provider_configs;
DROP INDEX IF EXISTS provider_groups_single_default_idx;
DROP TABLE IF EXISTS provider_groups;
"""

MIGRATION = Migration(
    version="20260629_0016_m23_provider_role_registry",
    name="M23 provider registry and model role slots",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
