# 模块注册表

更新时间：2026-06-29

| 模块 ID | 名称 | 状态 | 输入依赖 | 对外契约 | 迁移 | 测试 | 后续可依赖 |
|---|---|---|---|---|---|---|---|
| M00 | 架构冻结与验收矩阵 | 部分完成 | 《私人 AI 终端总纲 v3.0》 | 术语、领域/服务边界、权限矩阵、状态机、57 不变量、范围、错误/审计命名、ADR/交接模板、manifest | 无 | 架构契约测试随当前回归通过 | 可引用文档和 INV/ACT 编号；不可假设 M00 已实现运行时代码/数据库 |
| M01 | 仓库与本地运行骨架 | 完成 | 总纲 v3.0、M00 文档契约包、M01 任务卡 | FastAPI 工厂、配置、`GET /health`、统一错误响应、`X-Request-ID`、静态首页、本地检查命令、CI | `N/A-M01-RUNTIME-SKELETON` | 随 M13 pytest 回归通过 | 可依赖应用启动、健康检查、错误结构和目录边界 |
| M02 | 数据库、迁移与持久化基础 | 完成 | M01 | SQLite 连接、外键/WAL/busy timeout、`schema_migrations`、基础表、迁移 runner、仓储、Unit of Work、数据库维护命令、备份/恢复演练 | `20260625_0001_m02_base_persistence` | 随 M13 pytest 回归通过 | 可依赖基础持久层、事务边界、JSON/UTC/软归档规范、日志骨架和备份元数据 |
| M03 | Space 树、设置与 Prompt 版本 | 完成 | M02 | `spaces` 表、系统 seed Space、Space 树服务/API、层级与防循环规则、设置服务/API、Prompt 版本服务/API | `20260625_0002_m03_space_tree_settings_prompts` | 随 M13 pytest 回归通过 | 可依赖统一 Space 树基础、根/核心 AI/公共记忆/应用房间/本地压缩层入口 |
| M04 | 模型实例与核心 AI 身份绑定 | 完成 | M03 | `model_instances` 表、`core_ai_identities` 表、显式身份绑定约束、核心默认模型唯一约束、默认切换服务/API、能力计算接口 | `20260625_0003_m04_model_instances_core_ai_identities` | 随 M13 pytest 回归通过 | 可依赖模型实例注册、四个核心身份槽位、名称欺骗防护、同身份换底层模型主线不变 |
| M05 | API Key 与 Provider 调用网关 | 完成 | M04 | `api_key_refs` 只保存别名/安全存储引用；Provider 接口；OpenAI-compatible/OpenRouter/Ollama/Fake Provider；调用元数据、token usage、脱敏日志 | `20260625_0004_m05_provider_gateway_api_keys` | 随 M13 pytest 回归通过 | 可依赖 Provider 网关、fake provider、API Key 引用、调用元数据 |
| M06 | 会话、消息、版本与分支 | 完成 | M05 | `conversations`、`conversation_branches`、`messages`、`message_versions`、`message_token_stats`；编辑生成新版本；重答新分支；截断起点 | `20260625_0005_m06_conversations_messages_versions_branches` | 随 M13 pytest 回归通过 | 可依赖聊天领域数据模型、不可变版本历史、分支树和 token/文字数字段 |
| M07 | 审计日志、权限与待确认变更 | 完成 | M06 | `logs` 增强字段、`policy_decisions`、`pending_changes`、`permission_confirmations`；AuditLogService、PolicyService、PendingChangeService | `20260625_0006_m07_audit_policy_pending_changes` | 随 M13 pytest 回归通过 | 可依赖统一审计日志查询、后端 allow/confirm/deny 决策、pending change 状态机、确认过期和幂等应用框架 |
| M08 | 核心 AI 调用与主线隔离 | 完成 | M07 | `core_ai_invocation_records`、`third_person_summary_slots`；CoreAIResolver、CoreAIInvocationService；`/api/core-ai/{core_ai_type}/chat` | `20260625_0007_m08_core_ai_invocation_isolation` | 随 M13 pytest 回归通过 | 可依赖四核心身份解析、显式绑定校验、主线隔离、核心调用生命周期记录 |
| M09 | Context Builder 与不可变上下文记录 | 完成 | M08 | `context_build_records`、`context_build_record_items`、`context_source_status_records`；唯一 ContextBuilderService；快照/hash 不可变记录 | `20260625_0008_m09_context_builder_records` | 随 M13 pytest 回归通过 | 可依赖唯一上下文入口、当前版本解析、实际发送/未发送记录、token 预算、Context Badge 摘要 |
| M10 | Terminal Shell、统一聊天 UI 与 Context Badge | 完成 | M06、M08、M09 | `/api/shell/bootstrap`、会话视图 API、消息版本 API、黑白静态 Shell、Context Badge/Modal | 无 | 随 M13 pytest 回归通过 | 可依赖基础三栏 Terminal Shell、统一聊天 UI、后端聚合 Context Badge |
| M11 | Space / Object 记忆卡 | 完成 | M07、M09、M10 | `memory_cards`、`memory_links`、MemoryService/API、candidate 强制隔离、active/update/archive/promote 走 Pending Change、局部记忆接入 Context Builder | `20260625_0009_m11_space_object_memory_cards` | 随 M13 pytest 回归通过 | 可依赖局部 Space/Object 记忆卡、public_core shell candidate、历史 context 快照保留 |
| M12 | Public Core Long-term Memory | 完成 | M04、M07、M09、M11、本机 Ollama BGE 配置 | `embedding_models`、`public_memory_chunks`、`public_memory_embeddings`、PublicMemoryService/API、core_ai-only 检索、Context Builder public_core_memory provider、BGE degraded 边界 | `20260626_0010_m12_public_core_memory` | `pytest -q` 120 passed；`python scripts/static_check.py` passed | 可依赖公共核心长期记忆基础检索、chunk/embedding 元数据、非核心模型全路径拒绝；不可假设 Reference Bridge、复杂向量库或 rerank 已实现 |
| M13 | 核心 AI 私人 Notebook | 完成 | M04、M07、M09、M10、M12 | `private_notebooks`、`private_notebook_databases`、`private_notebook_pages`、`private_notebook_blocks`、`private_notebook_decorations`、PrivateNotebookService/API、显式绑定私有判权、绿区装修自动应用、重要页删除/晋级 public_core 走 Pending Change、Context Builder private_notebook provider | `20260626_0011_m13_private_notebooks` | 随 M14 pytest 回归通过 | 可依赖四套核心 AI 私人 Notebook、同核心读写、非核心拒绝、Context Detail 引用展示；不可假设复杂 Notion 编辑器、跨 Notebook 引用桥或 Notebook 向量检索 |
| M14 | Reference Bridge 跨空间引用 | 完成 | M07、M09、M11、M12、M13 | `reference_bridges`、ReferenceBridgeService/API、source/target/direction/granularity/snapshot/lifecycle、persistent Pending Change、Context Builder reference_bridge provider、Context Detail Bridge 元数据、日志与写回建议 | `20260626_0012_m14_reference_bridges` | `pytest -q` 127 passed；`compileall` OK；`unittest` OK | 可依赖授权引用快照、撤销/过期不可见、旧 context record 保留快照、外接模型显式实例授权；不可假设记忆合并、自动回写、跨 Notebook bridge 或复杂知识图谱 |

## 注册规则

后续模块登记时必须填写：

1. 模块任务卡边界。
2. 依赖的 ADR、ACT 和 INV 编号。
3. 新增/修改实体、服务、API、事件和迁移编号。
4. 权限、Pending Change、Context Build Record 和日志影响。
5. 单元、边界、越权、集成与全量回归真实结果。
6. 下一模块可依赖内容与禁止假设内容。

## 历史禁止假设保留

- 不可假设真实 AI 调用、记忆检索、Notebook 或 Context Builder 已实现。M08/M09/M11/M12 逐步实现后，仍不得把未实现的 复杂向量库或最终 UI 当成已完成。


## M15｜房间级外接 API 与作用域隔离

已新增 external_api_configs、external_model_outputs、模型实例 allowed_object_ids、房间/对象级外接模型作用域校验、外接模型输出隔离与第三人称摘要候选导出。外接模型仍不得读取 public_core_memory 或任何核心 AI 私人 Notebook，且不得因上游模型名称继承核心 AI 权限。

## M16｜Compression Worker 与安全降级

已新增 local_compression_configs、compression_task_records、compression_worker 配置/API、JSON Schema 校验、最多一次 JSON 修复、timeout 降级、<think> 拒绝、来源保留检查、候选记忆安全覆盖/拒绝、Context Builder compression_layer 与 Context Badge 压缩状态展示。compression_worker 仍不得读取 public_core_memory 或任何核心 AI 私人 Notebook，且不得因上游模型名称继承核心 AI 权限。


## M20｜备份、导入导出与迁移恢复

已新增 `backup_package_manifests`、`data_transfer_records`、一致性备份包、redacted export、import 到空实例、restore preflight、zip-slip 防护、checksum 校验、密钥/敏感内容导出排除、migration drill 与 API/CLI 入口。迁移：`20260626_0015_m20_backup_import_export`。

## M21｜全量集成、越权攻击测试与本地发布

已新增最终集成与越权测试、发布清单、最终报告和 README 命令入口。M21 不新增大功能，只验证 M00-M16 与 M20 的本地发布基线。


## M22｜v3.12 simple UI shell

已在 M21 干净基线上新增 v3.12 simple UI shell。该段只提供功能入口壳：左侧设置/新聊天/搜索/聊天记录/MCP/Project，中间聊天输入框底部工具/模型选择/发送，右侧 Canvas 承载 CTX、Memory、Notebook、Files、Sandbox、Changes、Logs 占位。

M22 不新增迁移，不引入 React/Vite，不实现真实工具执行，不改变权限边界。`/api/shell/bootstrap` 保持 M10 旧契约并新增 M22 flags；`/health` 新增 M22 能力标记。后续 M23-M30 可依赖这些入口继续接入真实后端能力，但不得把 M22 工具占位当成已经实现搜索、语音、生图、MCP、沙盒或文件索引。

## M23｜供应商与模型角色后端

已新增 `provider_groups`、`provider_configs`、`model_role_slots`、`model_role_assignments`，用于承接 v3.12 设置页中的供应商、模型列表缓存和模型角色槽位。迁移：`20260629_0016_m23_provider_role_registry`。

M23 的角色分配是后端设置选择，不是身份绑定，也不是权限授权。核心 AI 身份仍只由 `model_instances.system_identity_type = core_ai` 和 `core_ai_binding` 决定；外接模型、整理模型、工具模型不能因为被分配到某个槽位而读取公共核心长期记忆或任何核心 AI 私人 Notebook。后续 M24 可依赖角色槽位查找主聊天模型或整理模型，但仍必须走 Context Builder 与权限系统。

## M24｜模型切换摘要

已完成同一聊天框核心 AI 切换时的确认式第三人称摘要桥。M24 复用 `third_person_summary_slots`，不新增迁移；新增 `model_switch_summary` Context Builder source、候选/确认/拒绝 API、确认后 `summary` 系统卡片和 CTX 计数。

M24 的核心边界：目标核心 AI 只能读取用户确认后的摘要，不能直接读取来源核心 AI 的原始 assistant 消息；非核心模型请求 `model_switch_summary` 会被 Context Builder 拒绝并记录 `permission_denied`。后续 M25 可依赖确认摘要作为一条上下文项，但不得绕过用户确认或读取跨核心原文。


## M25｜Project、文件与 Canvas 后端

已新增 `projects`、`project_conversation_links`、`project_files`、`canvas_states`、`canvas_tabs`。迁移：`20260629_0017_m25_projects_files_canvas`。M25 只做后端注册表、归属、Canvas 状态和 Context Builder 记录，不做真实文件解析、沙盒执行或最终 UI。


## M26｜Python 沙盒

已新增 `python_sandbox_jobs`、`python_sandbox_files`、PythonSandboxService/API、用户确认运行、静态安全扫描、隔离工作目录、stdout/stderr、生成文件登记、Canvas 回填和 `python_sandbox` Context Builder source。迁移：`20260629_0018_m26_python_sandbox`。

M26 的核心边界：创建任务不等于执行任务；只有用户确认后的 pending 任务才能运行；Canvas 不执行代码；外接模型读取沙盒结果必须显式拥有 `python_sandbox` 工具授权；原始二进制不进入业务表。后续 M27 可依赖沙盒结果作为可审计工具输出，但不得绕过用户确认或权限边界。


## M27 新增能力

- 当前最新 schema 更新为 `20260629_0019_m27_search_evidence`。
- 新增 `search_tool_configs`、`search_runs` 与 `search_evidence_items`。
- 新增 SearchService/API，支持搜索配置、原始结果登记、evidence pack 生成、确认、拒绝和查询。
- Context Builder 新增 `web_search` source；只有用户确认后的搜索 evidence pack 可以进入上下文。
- Shell / Health / 静态 Canvas 增加 M27 状态与入口标记。

## M27 测试状态

- `python scripts/static_check.py`：通过。
- `python scripts/check_format.py`：通过。
- `python -m pytest -q`：181 passed, 1 warning, 112 subtests passed。
- `python -m compileall -q src tests scripts`：通过。
- `python -m unittest discover -s tests -p "test_*.py"`：通过。


## M28｜图片与语音入口

已新增 `media_tool_configs`、`media_assets`、`media_tasks`。迁移：`20260629_0020_m28_media_voice`。M28 只做图片理解、OCR、生图、语音转文字、文字转语音的配置/资产/任务记录、用户确认、Canvas 回填和 `media_assets` Context Builder source，不做真实 Provider 执行和实时语音对话。

M28 的核心边界：原始图片/音频二进制不进入数据库或上下文；媒体层不生成最终回答、不做权限判断、不做事实最终裁决；外接模型读取媒体结果必须显式拥有 `media_assets` 工具授权。

## M28 测试状态

- `python scripts/static_check.py`：通过。
- `python scripts/check_format.py`：通过。
- 分批 `python -m pytest`：187 passed, 1 warning, 112 subtests passed。
- `python -m compileall -q src tests scripts`：通过。
- `python -m unittest discover -s tests -p "test_*.py"`：通过。

## M30 v3.11 最小活记忆

新增模块：`alive_memory`。

- 数据库：`20260629_0021_m30_alive_memory`
- 表：`memory_edges`、`memory_activation_logs`、`state_digests`、`corridor_notes`
- API：`/api/alive-memory/overview`、`/api/memory-cards/{id}/signal`、`/api/memory-edges`、`/api/memory-activation-logs`、`/api/state-digests`、`/api/corridor-notes`
- Context Builder source：`state_digest`、`corridor_notes`

安全声明：活记忆插件只提供可解释的派生层，不突破 v3.0 权限边界。

## M29｜MCP 兼容层

已新增 `mcp_servers`、`mcp_config_imports`、`mcp_connection_diagnostics`、`mcp_server_tools`、`mcp_tool_invocations`。迁移：`20260629_0022_m29_mcp_compat`。

M29 采用 compatibility-first 后端壳：支持 stdio / streamable_http / sse 配置登记、常见 `mcpServers` JSON 导入、静态诊断、工具 schema 缓存、degraded 标记、危险工具提示、用户确认式调用记录、Canvas 回填和 `mcp_tool_results` Context Builder source。M29 不做自主 Agent、不启动真实本地进程、不发送真实远程请求、不让前端直连本地 stdio。
