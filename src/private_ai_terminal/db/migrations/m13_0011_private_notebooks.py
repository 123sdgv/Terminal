"""M13 Core AI private Notion-like notebook tables."""

from __future__ import annotations

from private_ai_terminal.db.migration_types import Migration

UPGRADE_SQL = """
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

CREATE INDEX private_notebooks_core_identity_idx ON private_notebooks(core_ai_identity_id);
CREATE INDEX private_notebooks_space_idx ON private_notebooks(space_id);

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

CREATE INDEX private_notebook_databases_notebook_idx
ON private_notebook_databases(notebook_id, is_archived, sort_order);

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

CREATE INDEX private_notebook_pages_notebook_status_idx
ON private_notebook_pages(notebook_id, status, sort_order);

CREATE INDEX private_notebook_pages_database_idx
ON private_notebook_pages(database_id, status, sort_order);

CREATE INDEX private_notebook_pages_parent_idx
ON private_notebook_pages(parent_page_id, status, sort_order);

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

CREATE INDEX private_notebook_blocks_page_idx
ON private_notebook_blocks(page_id, status, sort_order);

CREATE INDEX private_notebook_blocks_parent_idx
ON private_notebook_blocks(parent_block_id, status, sort_order);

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

CREATE INDEX private_notebook_decorations_target_idx
ON private_notebook_decorations(target_type, target_id, status, created_at DESC);

INSERT INTO private_notebooks(
    id, core_ai_type, core_ai_identity_id, space_id, title, icon, cover,
    root_page_id, status, sort_order, created_at, updated_at, metadata_json
)
SELECT
    'private-notebook-' || core_ai_type,
    core_ai_type,
    id,
    private_notebook_space_id,
    display_name || ' 私人 Notebook',
    CASE core_ai_type
        WHEN 'gemini' THEN '◇'
        WHEN 'gpt' THEN '◆'
        WHEN 'claude' THEN '◈'
        ELSE '◉'
    END,
    'm13-default-cover',
    'private-notebook-page-' || core_ai_type || '-home',
    'active',
    CASE core_ai_type WHEN 'gemini' THEN 10 WHEN 'gpt' THEN 20 WHEN 'claude' THEN 30 ELSE 40 END,
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    json('{"seeded_by":"M13","not_memory_cards":true,"identity_gate":"explicit_core_ai_binding"}')
FROM core_ai_identities;

INSERT INTO private_notebook_databases(
    id, notebook_id, core_ai_type, database_key, database_type, title, icon,
    layout_json, schema_json, sort_order, is_archived, created_at, updated_at, metadata_json
)
SELECT
    'private-notebook-db-' || core_ai_type || '-home',
    id,
    core_ai_type,
    'home',
    'home',
    '首页',
    '⌂',
    json('{"layout":"index"}'),
    json('{"properties":["title","summary","updated_at"]}'),
    10,
    0,
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    json('{"seeded_by":"M13"}')
FROM private_notebooks;

INSERT INTO private_notebook_databases(
    id, notebook_id, core_ai_type, database_key, database_type, title, icon,
    layout_json, schema_json, sort_order, is_archived, created_at, updated_at, metadata_json
)
SELECT
    'private-notebook-db-' || core_ai_type || '-diary',
    id,
    core_ai_type,
    'diary',
    'diary',
    '日记数据库',
    '☰',
    json('{"layout":"timeline"}'),
    json('{"properties":["date","mood","importance","tags"]}'),
    20,
    0,
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    json('{"seeded_by":"M13"}')
FROM private_notebooks;

INSERT INTO private_notebook_databases(
    id, notebook_id, core_ai_type, database_key, database_type, title, icon,
    layout_json, schema_json, sort_order, is_archived, created_at, updated_at, metadata_json
)
SELECT
    'private-notebook-db-' || core_ai_type || '-table',
    id,
    core_ai_type,
    'table',
    'table',
    '表格页',
    '▦',
    json('{"layout":"table"}'),
    json('{"properties":["name","status","notes"]}'),
    30,
    0,
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    json('{"seeded_by":"M13"}')
FROM private_notebooks;

INSERT INTO private_notebook_pages(
    id, notebook_id, database_id, parent_page_id, page_key, page_type, title, summary,
    importance, visibility, status, icon, cover, sort_order, is_collapsed, layout_json,
    decoration_json, created_by_actor_type, last_modified_by_actor_type,
    created_at, updated_at, metadata_json
)
SELECT
    'private-notebook-page-' || n.core_ai_type || '-home',
    n.id,
    d.id,
    NULL,
    'home',
    'home',
    n.title || ' 首页',
    'M13 初始化首页；只向所属核心 AI 提供摘要或块引用，不默认发送整本 Notebook。',
    'important',
    'private',
    'active',
    '⌂',
    'm13-home-cover',
    10,
    0,
    json('{"layout":"index","columns":1}'),
    json('{"seed_theme":"plain"}'),
    'system',
    'system',
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    json('{"seeded_by":"M13","seed_page":"home"}')
FROM private_notebooks AS n
JOIN private_notebook_databases AS d ON d.notebook_id = n.id AND d.database_key = 'home';

INSERT INTO private_notebook_pages(
    id, notebook_id, database_id, parent_page_id, page_key, page_type, title, summary,
    importance, visibility, status, icon, cover, sort_order, is_collapsed, layout_json,
    decoration_json, created_by_actor_type, last_modified_by_actor_type,
    created_at, updated_at, metadata_json
)
SELECT
    'private-notebook-page-' || n.core_ai_type || '-diary',
    n.id,
    d.id,
    'private-notebook-page-' || n.core_ai_type || '-home',
    'diary',
    'diary',
    '日记页',
    '用于记录该核心 AI 对长期协作的私人整理；重要长期判断需走 pending_changes。',
    'normal',
    'private',
    'active',
    '☰',
    '',
    20,
    0,
    json('{"layout":"diary"}'),
    json('{}'),
    'system',
    'system',
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    json('{"seeded_by":"M13","seed_page":"diary"}')
FROM private_notebooks AS n
JOIN private_notebook_databases AS d ON d.notebook_id = n.id AND d.database_key = 'diary';

INSERT INTO private_notebook_pages(
    id, notebook_id, database_id, parent_page_id, page_key, page_type, title, summary,
    importance, visibility, status, icon, cover, sort_order, is_collapsed, layout_json,
    decoration_json, created_by_actor_type, last_modified_by_actor_type,
    created_at, updated_at, metadata_json
)
SELECT
    'private-notebook-page-' || n.core_ai_type || '-table',
    n.id,
    d.id,
    'private-notebook-page-' || n.core_ai_type || '-home',
    'table',
    'table',
    '表格页',
    'M13 表格雏形页；用于后续整理轻量属性，不实现复杂 Notion 数据库。',
    'normal',
    'private',
    'active',
    '▦',
    '',
    30,
    0,
    json('{"layout":"table"}'),
    json('{}'),
    'system',
    'system',
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    json('{"seeded_by":"M13","seed_page":"table"}')
FROM private_notebooks AS n
JOIN private_notebook_databases AS d ON d.notebook_id = n.id AND d.database_key = 'table';

INSERT INTO private_notebook_blocks(
    id, notebook_id, page_id, parent_block_id, block_type, content, summary,
    sort_order, is_collapsed, status, importance, layout_json, decoration_json,
    created_at, updated_at, metadata_json
)
SELECT
    'private-notebook-block-' || n.core_ai_type || '-home-intro',
    n.id,
    'private-notebook-page-' || n.core_ai_type || '-home',
    NULL,
    'callout',
    '这是 ' || n.title || ' 的 M13 首页。Notebook 权限只认 system_identity_type=core_ai 与 core_ai_binding=' || n.core_ai_type || '，不认模型名称或显示名称。',
    'M13 首页权限说明。',
    10,
    0,
    'active',
    'important',
    json('{}'),
    json('{"style":"plain"}'),
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    json('{"seeded_by":"M13"}')
FROM private_notebooks AS n;

INSERT INTO private_notebook_blocks(
    id, notebook_id, page_id, parent_block_id, block_type, content, summary,
    sort_order, is_collapsed, status, importance, layout_json, decoration_json,
    created_at, updated_at, metadata_json
)
SELECT
    'private-notebook-block-' || n.core_ai_type || '-diary-seed',
    n.id,
    'private-notebook-page-' || n.core_ai_type || '-diary',
    NULL,
    'paragraph',
    'M13 日记页占位：可记录私人整理；删除重要页、重要长期判断、晋级公共核心记忆必须确认。',
    '日记页规则占位。',
    10,
    0,
    'active',
    'normal',
    json('{}'),
    json('{}'),
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    json('{"seeded_by":"M13"}')
FROM private_notebooks AS n;

INSERT INTO private_notebook_blocks(
    id, notebook_id, page_id, parent_block_id, block_type, content, summary,
    sort_order, is_collapsed, status, importance, layout_json, decoration_json,
    created_at, updated_at, metadata_json
)
SELECT
    'private-notebook-block-' || n.core_ai_type || '-table-seed',
    n.id,
    'private-notebook-page-' || n.core_ai_type || '-table',
    NULL,
    'table',
    '列：name / status / notes',
    '表格页列定义占位。',
    10,
    0,
    'active',
    'normal',
    json('{"columns":["name","status","notes"]}'),
    json('{}'),
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    json('{"seeded_by":"M13"}')
FROM private_notebooks AS n;
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS private_notebook_decorations_target_idx;
DROP TABLE IF EXISTS private_notebook_decorations;
DROP INDEX IF EXISTS private_notebook_blocks_parent_idx;
DROP INDEX IF EXISTS private_notebook_blocks_page_idx;
DROP TABLE IF EXISTS private_notebook_blocks;
UPDATE private_notebook_pages SET parent_page_id = NULL;
DROP INDEX IF EXISTS private_notebook_pages_parent_idx;
DROP INDEX IF EXISTS private_notebook_pages_database_idx;
DROP INDEX IF EXISTS private_notebook_pages_notebook_status_idx;
DROP TABLE IF EXISTS private_notebook_pages;
DROP INDEX IF EXISTS private_notebook_databases_notebook_idx;
DROP TABLE IF EXISTS private_notebook_databases;
DROP INDEX IF EXISTS private_notebooks_space_idx;
DROP INDEX IF EXISTS private_notebooks_core_identity_idx;
DROP TABLE IF EXISTS private_notebooks;
"""

MIGRATION = Migration(
    version="20260626_0011_m13_private_notebooks",
    name="M13 Core AI private notebooks",
    upgrade_sql=UPGRADE_SQL,
    downgrade_sql=DOWNGRADE_SQL,
)
