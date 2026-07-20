# M03｜Space 树、设置与 Prompt 版本

## 1. 范围

M03 建立全系统统一 Space 树基础，并把既有 `settings`、`prompts`、`prompt_versions` 表接入服务层与 HTTP API。它不实现具体房间业务、真实聊天、模型调用、记忆检索、Notebook、Context Builder 或 Pending Change 运行流。

## 2. 数据库迁移

迁移编号：`20260625_0002_m03_space_tree_settings_prompts`。

新增表：`spaces`。

核心字段：

- `id`：文本主键。
- `parent_id`：父空间，根空间为 `NULL`。
- `space_type`：受 CHECK 约束的空间类型。
- `app_type`：应用或系统分区标识，例如 `app_room_area`。
- `name`、`icon`、`description`：展示信息。
- `default_memory_mode`：0 到 3，M03 只保存默认值，不执行记忆召回。
- `default_context_limit`：1 到 500，M03 只保存默认值，不执行上下文构建。
- `default_core_ai_policy`、`default_external_api_policy`、`default_local_compression_policy`：JSON 策略字段。
- `sort_order`：同级排序。
- `is_archived`、`archived_at`：软归档；不会物理删除或级联删除子节点。
- `metadata_json`：JSON 扩展字段。

约束：

- 唯一根空间：`spaces_single_root_idx`。
- 同一父空间下未归档节点名称唯一：`spaces_sibling_name_active_idx`。
- 根空间必须无父节点，非根空间必须有父节点。
- JSON 字段必须通过 `json_valid`。
- 外键启用，父节点删除被限制。

## 3. 初始化策略

M03 迁移写入稳定 seed Space：

- `space-root`：全局系统根空间。
- `space-core-ai-area`：核心 AI 区。
- `space-public-core-memory`：公共核心长期记忆入口。
- `space-app-room-area`：应用房间区，使用 `space_type = system_memory_space`、`app_type = app_room_area`，避免新增总纲外的 `space_type`。
- `space-local-compression-config`：本地压缩层配置入口。
- 四类核心 AI 的主线与私人 Notebook 占位 Space：Gemini、GPT、Claude、Grok。

这些 seed 只提供结构入口，不代表模型调用、公共记忆检索或私人 Notebook 数据结构已经实现。

## 4. 层级规则

`SpaceService` 负责数据库 CHECK 之外的树规则：

- `core_ai_area`、`public_core_memory_space`、`system_memory_space`、`local_compression_config_space` 只能挂在 root 下。
- `core_ai_mainline` 与 `core_ai_private_notebook` 只能挂在 `core_ai_area` 下，且必须声明显式核心绑定。
- `app_room` 可挂在 root 或 `app_room_area` 下。
- `cabinet` 可挂在 `app_room` 或 `cabinet` 下。
- `object`、`document`、`character`、`world`、`html_project`、`task_group` 可挂在 `app_room` 或 `cabinet` 下。
- `external_api_config_space` 可挂在房间、柜子或对象类空间下。
- 移动时禁止把节点移到自身或子孙节点下。
- 根空间不能移动或归档。
- 父空间归档后，子空间不会被物理删除；恢复子空间时要求父空间未归档。

## 5. 服务与 API

### SpaceService

- `tree(include_archived=False)`：返回嵌套树。
- `get_space(space_id)`：读取单个 Space。
- `create_space(...)`：创建 Space 并写 `mutation_log`。
- `move_space(...)`：移动并排序，拒绝循环和非法层级。
- `reorder_space(...)`：更新同级排序。
- `archive_space(...)`：软归档。
- `restore_space(...)`：恢复归档 Space。

HTTP API：

- `GET /api/spaces/tree`
- `GET /api/spaces/{space_id}`
- `POST /api/spaces`
- `PATCH /api/spaces/{space_id}/move`
- `PATCH /api/spaces/{space_id}/sort`
- `PATCH /api/spaces/{space_id}/archive`
- `PATCH /api/spaces/{space_id}/restore`

### SettingsService

- `set_value(...)`：写入全局、系统、Space 或 Object 设置并写日志。
- `get_value(...)`：读取设置。
- `list_values(...)`：列出设置。
- `is_secret = true` 的设置响应会脱敏，业务表仍不得保存真实 API Key，只能保存引用。

HTTP API：

- `GET /api/settings`
- `GET /api/settings/{key}`
- `PUT /api/settings/{key}`

### PromptService

- `create_prompt(...)`：创建 Prompt 与第 1 个版本。
- `add_version(...)`：新增版本，旧版本不覆盖，当前版本指向新版本。
- `get_prompt(...)`、`list_prompts()`、`list_versions(...)`。

HTTP API：

- `GET /api/prompts`
- `POST /api/prompts`
- `GET /api/prompts/{prompt_key}`
- `GET /api/prompts/{prompt_key}/versions`
- `POST /api/prompts/{prompt_key}/versions`

## 6. 日志接入

M03 通过 M02 的 `logs` 骨架记录：

- `space.create`
- `space.move`
- `space.reorder`
- `space.archive`
- `space.restore`
- `settings.set`
- `prompt.create`
- `prompt.version.create`

本模块只接入空间、设置和 Prompt 操作日志，不声称完整日志系统已覆盖未来 AI 调用、消息版本、上下文构建或记忆访问。

## 7. 保守边界

- 不创建 `memory_cards`、公共记忆 chunks、embedding、私人 Notebook 业务表、聊天消息表或 Context Build Record 表。
- 不引入模型调用 Provider。
- 不把本地 Qwen、房间外接模型或任何上游模型字符串识别为核心 AI。
- 不让 API 直接绕过服务层访问数据库。
- Prompt 修改只新增版本，不覆盖旧版本。
