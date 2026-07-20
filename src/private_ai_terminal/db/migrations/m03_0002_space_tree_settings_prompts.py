"""M03 space tree, scoped settings, and prompt version API foundation."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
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

CREATE UNIQUE INDEX spaces_single_root_idx
ON spaces(space_type)
WHERE space_type = 'root';

CREATE UNIQUE INDEX spaces_sibling_name_active_idx
ON spaces(parent_id, name)
WHERE is_archived = 0;

CREATE INDEX spaces_parent_sort_idx ON spaces(parent_id, sort_order, name);
CREATE INDEX spaces_type_archived_idx ON spaces(space_type, is_archived);
CREATE INDEX spaces_app_type_idx ON spaces(app_type);

INSERT INTO spaces(
    id, parent_id, space_type, app_type, name, icon, description,
    default_memory_mode, default_context_limit, default_core_ai_policy,
    default_external_api_policy, default_local_compression_policy, sort_order,
    created_at, updated_at, metadata_json
) VALUES
('space-root', NULL, 'root', 'system_root', '全局系统', '◎', '系统唯一根空间。', 0, 40,
 '{"allowed_core_ai_types":["gemini","gpt","claude","grok"]}', '{}', '{}', 0,
 '2026-06-25T00:00:00.000000Z', '2026-06-25T00:00:00.000000Z', '{"seeded_by":"M03"}'),
('space-core-ai-area', 'space-root', 'core_ai_area', 'core_ai', '核心 AI 区', '◇', '四类核心 AI 主线与私人 Notebook 的父空间。', 0, 40,
 '{"allowed_core_ai_types":["gemini","gpt","claude","grok"]}', '{}', '{}', 10,
 '2026-06-25T00:00:00.000000Z', '2026-06-25T00:00:00.000000Z', '{"seeded_by":"M03"}'),
('space-public-core-memory', 'space-root', 'public_core_memory_space', 'public_core_memory', '公共核心长期记忆', '□', '默认仅核心 AI 可读的公共长期记忆入口。', 0, 40,
 '{"read":"core_ai_only"}', '{"read":"denied"}', '{"read":"denied"}', 20,
 '2026-06-25T00:00:00.000000Z', '2026-06-25T00:00:00.000000Z', '{"seeded_by":"M03","embedding_model":"bge-v1.5"}'),
('space-app-room-area', 'space-root', 'system_memory_space', 'app_room_area', '应用房间区', '▣', '承载后续应用房间的统一父空间；M03 不实现具体房间业务。', 0, 40,
 '{}', '{}', '{}', 30,
 '2026-06-25T00:00:00.000000Z', '2026-06-25T00:00:00.000000Z', '{"seeded_by":"M03"}'),
('space-local-compression-config', 'space-root', 'local_compression_config_space', 'local_compression', '本地压缩层配置', '△', '本地小模型压缩层配置入口；M03 不调用模型。', 0, 40,
 '{"read":"denied"}', '{"read":"denied"}', '{"role":"compression_worker_only"}', 40,
 '2026-06-25T00:00:00.000000Z', '2026-06-25T00:00:00.000000Z', '{"seeded_by":"M03"}'),
('space-core-gemini-mainline', 'space-core-ai-area', 'core_ai_mainline', 'core_ai_mainline', 'Gemini 主线', '◇', 'Gemini 核心 AI 主线占位空间。', 0, 40,
 '{"core_ai_binding":"gemini"}', '{}', '{}', 10,
 '2026-06-25T00:00:00.000000Z', '2026-06-25T00:00:00.000000Z', '{"core_ai_type":"gemini","seeded_by":"M03"}'),
('space-core-gemini-notebook', 'space-core-ai-area', 'core_ai_private_notebook', 'core_ai_private_notebook', 'Gemini 私人 Notebook', '◇', 'Gemini 私人 Notebook 占位空间；外接模型不可读。', 0, 40,
 '{"core_ai_binding":"gemini"}', '{"read":"denied"}', '{"read":"denied"}', 11,
 '2026-06-25T00:00:00.000000Z', '2026-06-25T00:00:00.000000Z', '{"core_ai_type":"gemini","seeded_by":"M03"}'),
('space-core-gpt-mainline', 'space-core-ai-area', 'core_ai_mainline', 'core_ai_mainline', 'GPT 主线', '◇', 'GPT 核心 AI 主线占位空间。', 0, 40,
 '{"core_ai_binding":"gpt"}', '{}', '{}', 20,
 '2026-06-25T00:00:00.000000Z', '2026-06-25T00:00:00.000000Z', '{"core_ai_type":"gpt","seeded_by":"M03"}'),
('space-core-gpt-notebook', 'space-core-ai-area', 'core_ai_private_notebook', 'core_ai_private_notebook', 'GPT 私人 Notebook', '◇', 'GPT 私人 Notebook 占位空间；外接模型不可读。', 0, 40,
 '{"core_ai_binding":"gpt"}', '{"read":"denied"}', '{"read":"denied"}', 21,
 '2026-06-25T00:00:00.000000Z', '2026-06-25T00:00:00.000000Z', '{"core_ai_type":"gpt","seeded_by":"M03"}'),
('space-core-claude-mainline', 'space-core-ai-area', 'core_ai_mainline', 'core_ai_mainline', 'Claude 主线', '◇', 'Claude 核心 AI 主线占位空间。', 0, 40,
 '{"core_ai_binding":"claude"}', '{}', '{}', 30,
 '2026-06-25T00:00:00.000000Z', '2026-06-25T00:00:00.000000Z', '{"core_ai_type":"claude","seeded_by":"M03"}'),
('space-core-claude-notebook', 'space-core-ai-area', 'core_ai_private_notebook', 'core_ai_private_notebook', 'Claude 私人 Notebook', '◇', 'Claude 私人 Notebook 占位空间；外接模型不可读。', 0, 40,
 '{"core_ai_binding":"claude"}', '{"read":"denied"}', '{"read":"denied"}', 31,
 '2026-06-25T00:00:00.000000Z', '2026-06-25T00:00:00.000000Z', '{"core_ai_type":"claude","seeded_by":"M03"}'),
('space-core-grok-mainline', 'space-core-ai-area', 'core_ai_mainline', 'core_ai_mainline', 'Grok 主线', '◇', 'Grok 核心 AI 主线占位空间。', 0, 40,
 '{"core_ai_binding":"grok"}', '{}', '{}', 40,
 '2026-06-25T00:00:00.000000Z', '2026-06-25T00:00:00.000000Z', '{"core_ai_type":"grok","seeded_by":"M03"}'),
('space-core-grok-notebook', 'space-core-ai-area', 'core_ai_private_notebook', 'core_ai_private_notebook', 'Grok 私人 Notebook', '◇', 'Grok 私人 Notebook 占位空间；外接模型不可读。', 0, 40,
 '{"core_ai_binding":"grok"}', '{"read":"denied"}', '{"read":"denied"}', 41,
 '2026-06-25T00:00:00.000000Z', '2026-06-25T00:00:00.000000Z', '{"core_ai_type":"grok","seeded_by":"M03"}');
"""

DOWNGRADE_SQL = """
PRAGMA defer_foreign_keys = ON;
DELETE FROM spaces;
DROP INDEX IF EXISTS spaces_app_type_idx;
DROP INDEX IF EXISTS spaces_type_archived_idx;
DROP INDEX IF EXISTS spaces_parent_sort_idx;
DROP INDEX IF EXISTS spaces_sibling_name_active_idx;
DROP INDEX IF EXISTS spaces_single_root_idx;
DROP TABLE IF EXISTS spaces;
"""

MIGRATION = Migration(
    version="20260625_0002_m03_space_tree_settings_prompts",
    name="M03 space tree settings prompt APIs",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
