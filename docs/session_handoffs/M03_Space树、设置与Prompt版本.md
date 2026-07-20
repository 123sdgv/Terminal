# M03｜Space 树、设置与 Prompt 版本 交接

- 状态：完成
- 日期：2026-06-25
- 基线输入：《私人 AI 终端总纲 v3.0》、`private-ai-terminal-after-m02.zip`、M03 任务卡、M02 本地安装完成交接

## 1. 完成项

- 完整审计 M02 后上传包，确认其已有 SQLite 迁移、settings/prompts/prompt_versions/logs/backups、仓储、Unit of Work、数据库命令与健康检查。
- 确认 M02 未实现 Space 树、聊天、模型调用、记忆检索、Notebook、Context Builder、Pending Change、消息版本或具体房间业务。
- 新增正式迁移 `20260625_0002_m03_space_tree_settings_prompts`。
- 新增 `spaces` 表，包含树关系、类型、应用类型、默认记忆模式、上下文上限、核心 AI/外接模型/本地压缩层默认策略、排序、软归档和 JSON metadata。
- 迁移 seed 稳定系统 Space：根空间、核心 AI 区、公共核心长期记忆入口、应用房间区、本地压缩层配置入口、四类核心 AI 主线和私人 Notebook 占位 Space。
- 对“应用房间区”采用保守实现：`space_type = system_memory_space`、`app_type = app_room_area`，不擅自扩展总纲建议枚举。
- 新增 `SpaceRepository` 与 `SpaceService`。
- 支持 Space 创建、移动、排序、归档、恢复、树查询。
- 实现防循环：不能移动到自身或子孙节点下。
- 实现父子约束：非法 `space_type`/parent 组合被拒绝。
- 实现核心 AI 主线/私人 Notebook 占位 Space 必须声明显式核心绑定，不通过模型名字符串推断身份。
- Space 归档只软归档当前节点，不物理删除，不级联物理删除子节点。
- 新增 Space HTTP API。
- 扩展 Settings repository，新增 Settings service/API，支持全局、系统、Space、Object 设置读写和 secret 响应脱敏。
- 扩展 Prompt repository，新增 Prompt service/API，支持创建 Prompt、列出 Prompt、查看版本、追加新版本。
- Prompt 修改只新增 `prompt_versions`，不覆盖旧版本内容。
- 扩展 `LogRepository.insert` 支持 `actor_id`。
- Space、Settings、Prompt 操作接入 M02 `logs` 骨架，写入 `mutation_log`。
- 更新 `/health`，明确 M03 已实现 space tree/settings/prompt version API，同时保留聊天、模型调用、记忆、Notebook 未实现状态。
- 更新 README、项目状态、模块注册、manifest、M03 架构文档和本交接。
- 新增 M03 单元、边界、越权/非法层级、持久化、日志和 API 集成测试。
- 保留并运行 M00/M01/M02 全量回归测试。
- 修复 M00/M01/M02 中文交接文件名在上传包中存在编码差异的问题，补充标准中文文件名副本，避免 Windows 解压或测试路径不一致。

## 2. 未完成项

- 未实现 Creative Desk、AI HTML 小工坊、个人计划代理或其他具体房间业务。
- 未实现真实聊天。
- 未实现模型调用或 Provider 网络请求。
- 未实现 Core AI 身份绑定运行时或模型实例表。
- 未实现记忆检索、记忆写入晋级、公共核心长期记忆 chunks/embedding 或 BGE 调用。
- 未实现核心 AI 私人 Notebook 数据结构、页面、块或装饰系统。
- 未实现 Context Builder、Context Badge 或不可变上下文记录。
- 未实现 Pending Change 运行流；M03 对设置/Prompt 等写入仅接入日志骨架。
- 未实现消息版本、对话分支、引用桥、工具权限或外接 API 配置业务。
- 未在用户 Windows 11 真机执行测试；本次在沙箱 Linux 环境完成自动测试。

## 3. 文件变更

| 路径 | 新增/修改 | 说明 |
|---|---|---|
| `README.md` | 修改 | 更新为 M03 范围、启动、API 示例和边界 |
| `.env.example` | 修改 | 注释更新为 M03 缺少 Key 仍可启动 |
| `pyproject.toml` | 修改 | 版本更新为 `0.3.0`，描述更新为 M03 |
| `src/private_ai_terminal/__init__.py` | 修改 | 包版本更新为 `0.3.0` |
| `src/private_ai_terminal/api/app.py` | 修改 | 注册 Space、Settings、Prompt API 路由 |
| `src/private_ai_terminal/api/spaces.py` | 新增 | Space 树 HTTP API |
| `src/private_ai_terminal/api/settings_routes.py` | 新增 | Settings HTTP API |
| `src/private_ai_terminal/api/prompts.py` | 新增 | Prompt/Prompt Version HTTP API |
| `src/private_ai_terminal/services/health_service.py` | 修改 | 健康检查标记 M03 能力与未实现边界 |
| `src/private_ai_terminal/repositories/runtime_repository.py` | 修改 | 当前迁移标识更新为 M03 |
| `src/private_ai_terminal/db/migrations/__init__.py` | 修改 | 注册 M03 迁移 |
| `src/private_ai_terminal/db/migrations/m03_0002_space_tree_settings_prompts.py` | 新增 | M03 `spaces` 表与 seed 迁移 |
| `src/private_ai_terminal/db/uow.py` | 修改 | 注入 `SpaceRepository` |
| `src/private_ai_terminal/repositories/space_repository.py` | 新增 | Space 仓储 |
| `src/private_ai_terminal/repositories/log_repository.py` | 修改 | 支持写入 `actor_id` |
| `src/private_ai_terminal/repositories/settings_repository.py` | 修改 | 新增设置行读取和列表方法 |
| `src/private_ai_terminal/repositories/prompt_repository.py` | 修改 | 新增 Prompt/版本查询方法 |
| `src/private_ai_terminal/services/space_service.py` | 新增 | Space 树规则、防循环、防非法层级、归档恢复、日志 |
| `src/private_ai_terminal/services/settings_service.py` | 新增 | Settings 服务与 secret 脱敏 |
| `src/private_ai_terminal/services/prompt_service.py` | 新增 | Prompt 不可变版本服务 |
| `src/private_ai_terminal/web/static/index.html` | 修改 | 首页更新为 M03 状态 |
| `tests/test_m03_space_tree.py` | 新增 | Space 迁移 seed、树操作、边界、非法层级、API 测试 |
| `tests/test_m03_settings_prompts_api.py` | 新增 | Settings API 持久化与 Prompt 版本不覆盖测试 |
| `tests/test_m02_persistence.py` | 修改 | 回归期望更新为 M03 最新迁移，降级演练更新为降级 M03 |
| `tests/test_m02_health.py` | 修改 | 健康检查期望更新为 M03 最新迁移 |
| `tests/test_m01_runtime.py` | 修改 | 首页与未实现标识更新为 M03 |
| `tests/test_architecture_contracts.py` | 修改 | manifest 最新迁移和 M03 禁止提前实现边界更新 |
| `docs/architecture/contract_manifest.json` | 修改 | 登记 M03 迁移、Space 类型和 API 契约 |
| `docs/architecture/m03_space_tree_settings_prompts.md` | 新增 | M03 架构和接口文档 |
| `docs/project_state.md` | 修改 | 更新当前模块、数据库状态和测试范围 |
| `docs/module_registry.md` | 修改 | 注册 M03 |
| `docs/session_handoffs/M00_架构冻结与验收矩阵.md` | 新增 | 标准中文文件名副本，修复编码路径差异 |
| `docs/session_handoffs/M01_仓库与本地运行骨架.md` | 新增 | 标准中文文件名副本，修复编码路径差异 |
| `docs/session_handoffs/M02_数据库、迁移与持久化基础.md` | 新增 | 标准中文文件名副本，修复编码路径差异 |
| `docs/session_handoffs/M03_Space树、设置与Prompt版本.md` | 新增 | 本交接 |
| `M03_TEST_RESULTS.txt` | 新增 | 本次最终测试与命令结果 |
| `SHA256SUMS.txt` | 修改 | 最终包校验和重新生成 |

## 4. 数据库迁移

- 迁移编号：`20260625_0002_m03_space_tree_settings_prompts`
- 升级命令：`python scripts/db_manage.py upgrade`
- 初始化命令：`python scripts/db_manage.py init`
- 状态命令：`python scripts/db_manage.py status`
- 回滚/降级：迁移定义中包含 `downgrade_sql`，通过 `MigrationRunner.downgrade_latest_for_restore_drill()` 在隔离测试库验证。M03 降级会删除 `spaces` 表，保留 M02 表；正式用户数据不建议直接降级，应先备份并按恢复策略处理。
- 数据保护：重复执行升级不破坏已有数据；M03 使用追加迁移，不改写 M02 迁移；Space 归档是软归档，不物理删除或级联物理删除子节点。

新增表契约：

```text
spaces(
  id,
  parent_id,
  space_type,
  app_type,
  name,
  icon,
  description,
  default_memory_mode,
  default_context_limit,
  default_core_ai_policy,
  default_external_api_policy,
  default_local_compression_policy,
  sort_order,
  is_archived,
  archived_at,
  created_at,
  updated_at,
  metadata_json
)
```

Seed ID：

```text
space-root
space-core-ai-area
space-public-core-memory
space-app-room-area
space-local-compression-config
space-core-gemini-mainline
space-core-gemini-notebook
space-core-gpt-mainline
space-core-gpt-notebook
space-core-claude-mainline
space-core-claude-notebook
space-core-grok-mainline
space-core-grok-notebook
```

## 5. 接口与数据契约

### Space API

```text
GET /api/spaces/tree?include_archived=false
GET /api/spaces/{space_id}
POST /api/spaces
PATCH /api/spaces/{space_id}/move
PATCH /api/spaces/{space_id}/sort
PATCH /api/spaces/{space_id}/archive
PATCH /api/spaces/{space_id}/restore
```

`POST /api/spaces` 请求核心字段：

```json
{
  "parent_id": "space-app-room-area",
  "space_type": "app_room",
  "name": "测试房间",
  "app_type": "test_room",
  "default_memory_mode": 0,
  "default_context_limit": 40,
  "default_core_ai_policy": {},
  "default_external_api_policy": {},
  "default_local_compression_policy": {},
  "sort_order": 10,
  "metadata": {}
}
```

拒绝规则：

- `PTA-SPACE-1000`：非法 `space_type`。
- `PTA-SPACE-1001`：移动到自身。
- `PTA-SPACE-1002`：移动到子孙节点下。
- `PTA-SPACE-1011`：非法 `space_type`/parent 组合。
- `PTA-SPACE-1012`：核心 AI 主线或私人 Notebook 缺少显式核心绑定。

### Settings API

```text
GET /api/settings
GET /api/settings/{key}?scope_type=global&scope_id=
PUT /api/settings/{key}
```

`PUT /api/settings/{key}` 请求：

```json
{
  "value": {"mode": "dark"},
  "scope_type": "global",
  "scope_id": null,
  "is_secret": false,
  "metadata": {}
}
```

`is_secret = true` 的响应会返回：

```json
{"redacted": true}
```

### Prompt API

```text
GET /api/prompts
POST /api/prompts
GET /api/prompts/{prompt_key}
GET /api/prompts/{prompt_key}/versions
POST /api/prompts/{prompt_key}/versions
```

新增版本只写入 `prompt_versions` 新行，并更新 `prompts.current_version_id`。旧版本内容保留。

### 日志事件

M03 接入 `logs` 骨架：

```text
space.create
space.move
space.reorder
space.archive
space.restore
settings.set
prompt.create
prompt.version.create
```

## 6. 测试命令与真实结果

```bash
python -m pytest -q
```

真实结果：`47 passed, 105 subtests passed in 2.98s`。

```bash
python scripts/check_format.py
```

真实结果：`Format check passed.`

```bash
python scripts/static_check.py
```

真实结果：`Static check passed.`

```bash
python -m compileall -q src tests scripts
```

真实结果：退出码 0，无错误输出。

```bash
python -m unittest discover -s tests -v
```

真实结果：`Ran 19 tests in 0.090s`，`OK`。

```bash
rm -rf /tmp/pta_m03_cli && mkdir -p /tmp/pta_m03_cli
python scripts/db_manage.py --data-dir /tmp/pta_m03_cli status
python scripts/db_manage.py --data-dir /tmp/pta_m03_cli upgrade
python scripts/db_manage.py --data-dir /tmp/pta_m03_cli upgrade
python scripts/db_manage.py --data-dir /tmp/pta_m03_cli backup
python scripts/db_manage.py --data-dir /tmp/pta_m03_cli restore-test
```

真实结果：初始 status 未初始化；首次 upgrade 应用 M02 与 M03；第二次 upgrade 返回空 applied；backup 成功；restore-test 成功，恢复文件 sha256 与备份一致。

## 7. 已知风险

- 本次自动测试在沙箱 Linux 环境运行，未在用户 Windows 11 真实设备上启动或执行命令。
- SQLite WAL 会生成 `-wal`、`-shm` 运行文件；备份应继续使用 `sqlite3.Connection.backup()`，不要手工复制运行中的主文件。
- M03 日志接入仍是 logs 骨架，不等同于未来完整日志系统覆盖所有 AI、上下文、记忆、工具和权限动作。
- M03 Prompt 修改直接追加版本并写日志；完整 Pending Change 审批流仍未实现，后续涉及 Prompt 的高风险正式变更应接入 Pending Change。
- `spaces` 的“应用房间区”使用 `system_memory_space + app_type=app_room_area` 表示，这是为避免扩展总纲枚举的保守方案；后续若总纲正式增加 `app_room_area` 类型，需要迁移兼容。
- M03 seed 核心 AI 主线与私人 Notebook 只是 Space 占位，不代表 Notebook 表、模型主线隔离或模型调用已实现。

## 8. 下一模块可依赖内容

- 可通过 `python scripts/db_manage.py upgrade` 升级到 M03。
- 可依赖 `spaces` 表存在，并包含根空间与系统入口 seed。
- 可依赖 Space 创建、移动、排序、归档、恢复和树查询服务/API。
- 可依赖 Space 层级约束和防循环规则。
- 可依赖 Space 默认记忆模式、上下文上限、核心 AI/外接 API/本地压缩层策略字段可持久化。
- 可依赖 Settings 服务/API 和 Prompt/Prompt Version 服务/API。
- 可依赖 Prompt 追加版本不覆盖旧内容。
- 可依赖 Space、Settings、Prompt 操作写入 `mutation_log` 骨架。

## 9. 下一模块禁止假设的内容

- 不得假设 Creative Desk、HTML 小工坊、个人计划代理或任何具体房间业务已实现。
- 不得假设聊天、消息版本、对话分支、模型调用、模型实例、记忆卡、公共核心长期记忆向量检索、私人 Notebook、Context Builder、引用桥、Pending Change 或工具权限已实现。
- 不得让 UI、房间或模型调用代码绕过服务层、权限、日志或未来 Context Builder 直连数据库。
- 不得把 `spaces` 中的核心 AI 主线/私人 Notebook 占位当作核心 AI 模型身份已绑定或 Notebook 业务表已存在。
- 不得把 settings secret 支持当作真实密钥存储已经实现；业务表仍只能保存密钥引用。
- 不得把本地 Qwen 或任何外接模型写入为核心 AI；M03 没有新增模型身份判断路径。

## 10. 冲突与保守处理

- 总纲要求最终具备完整身份、记忆、上下文、日志、权限和确认机制；M03 任务卡只要求 Space 树、设置和 Prompt 版本。本次只实现这些基础能力，不提前创建未来完整业务表。
- 总纲 Space 类型建议未包含 `app_room_area`，但任务卡要求“应用房间区”。本次保守使用 `system_memory_space` 加 `app_type = app_room_area` 表达，不扩展 `space_type`。
- Prompt 修改在权限矩阵中属于黄区；M03 任务卡要求服务/API。本次实现版本追加和日志记录，但不声称 Pending Change 已完成。
- 上传包中历史中文交接文件名存在编码差异；本次补充标准中文文件名副本，不删除原文件，以避免破坏历史和 Windows 路径兼容。
