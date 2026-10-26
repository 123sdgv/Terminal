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

## M31｜受控 CLI Runtime 持久化与通用 ACP Adapter

新增 `cli_sessions`、`cli_runs`、`cli_events`、`cli_change_sets`、`cli_change_files`。迁移：`20260723_0023_m31_cli_runtime`。

M31 把 `pta.cli.v1` Fake Runtime 升级为可持久化的后端能力，并加入 provider-neutral ACP stdio Adapter、最小环境白名单、权限回调、超时、取消和进程回收。真实 Sidecar 默认关闭；本阶段只用本地 mock agent 验证协议，不要求 VPN、xAI 登录或 SuperGrok。

Change Set 只进入 `pending_changes`，不实现正式文件应用。私人 AI 终端继续掌握身份、记忆、Context Builder、Permission Kernel、日志、Room / Project 边界与最终回复。


### M31.1 热修复

Windows probe 运行时缓存不再被误判为正式工作区写入；未知工作区内容仍严格失败。安装器回滚改为兼容 Windows PowerShell 5.1。


### M31.2 Windows Runtime Environment Repair

- `private_ai_terminal.cli.acp_sidecar.build_sanitized_sidecar_env`：Sidecar 运行时目录隔离。
- `private_ai_terminal.cli.m31_probe`：严格验证工作区零业务文件写入。
- 安装器事务由交付包 Python 修复器负责，不属于运行时模块。

## M34 CLI Change Set 审批与安全应用器

新增 `private_ai_terminal.cli.unified_patch` 与
`private_ai_terminal.services.cli_change_application_service`。正式文件写入只接受
`cli_change_set` 待确认事项，必须完成逐文件选择和显式用户确认，并在应用前重新校验
`before_sha256`。应用器只支持 UTF-8 单文件 unified diff，不做 fuzzy patch，不允许保护路径、
符号链接穿越或缺失父目录。写入前在 `data/cli_change_snapshots` 保存基线快照和 manifest，
采用同目录临时文件 + `os.replace` 原子替换；中途失败按反向顺序恢复并逐文件校验哈希。
M34 支持部分批准，未批准文件保持不变并记录到 Change Set 元数据和审计日志。


### M34.1 Windows 换行兼容修复

- Change Set 哈希以文件实际字节为准，不把 LF 测试常量冒充 Windows CRLF 字节。
- 正式应用继续保留目标文件原有换行风格，并以落盘后的实际字节重新校验 SHA256。
- 多文件部分批准测试从工作区实际基线字节生成 before_sha256。

## M35 Chat Orchestrator → CLI 受控闭环

新增 `cli_orchestrator_tasks` 和 `/api/cli-orchestrator`。只有 `core_ai` 可通过 Context Builder 建立 CLI 任务；Root Chat、Room、Project 分别使用后端计算的 workspace 和 Capability Manifest。Runtime 只获得任务摘要、作用域、Context Build 记录 ID 与哈希，不接收聊天、记忆、Notebook 或其他上下文正文。

CLI 完成结果默认不进入模型上下文。用户显式授予后，下一轮仍必须在 Context Builder 中明确选择 `cli_tool_results` 和具体 task id，并保持 conversation 与 core AI binding 一致。Patch proposal 继续走 M34 Change Set / Pending Change，不能由 Orchestrator 直接落盘。

## V42-BE-DATA-01-R1｜Artifact Kernel 与会话书页后端基础

新增 `files`、`conversation_artifacts`、`artifact_versions`、`artifact_sources`、`artifact_message_links`、`artifact_ctx_links`、`artifact_retention_state` 和 `retention_review_jobs`。迁移：`20260728_0025_v42_artifact_archive`。

本阶段只实现后端数据基础、不可覆盖版本、来源与 CTX 溯源、会话书页列表/预览/复制正文，以及非破坏性的保留期检查快照。公开 API 不返回主机 `storage_ref`，不允许 Notebook 作为 Artifact 来源，不提供 purge 路由，也不修改前端页面。连接桥冻结 TXT、物理文件下载、自动收集生成物和事务 purge 在后续小阶段完成。


## V42-BE-DATA-01-R2

新增 `reference_bridge_sessions`、`reference_bridge_selections`、`reference_bridge_packages`、`reference_bridge_package_items`。迁移：`20260728_0026_v42_reference_bridge_packages`。正式 API 使用 `/api/reference-bridge/*`，只允许服务器解析的消息正文和显式可桥接本地记忆文本。冻结 TXT 保存为 Artifact；附加不等于模型上下文授权。旧 `/api/reference-bridges` HTTP 路由安全关闭。


## V42-BE-DATA-01-R4

- `private_ai_terminal.db.migrations.v42_0027_retention_purge`：`purge_transactions` 与 `purge_transaction_items`。
- `private_ai_terminal.services.artifact_service.RetentionPurgeService`：冻结快照校验、显式确认、单事务清理、失败回滚和安全日志。
- `private_ai_terminal.services.artifact_service.ArtifactService.copy_to_conversation`：复制指定 Artifact 版本到目标会话，生成独立 Artifact、版本、来源 Hash 和生命周期。
- `/api/retention/reviews/{review_id}/prepare-purge`、`/api/retention/purge-transactions/{id}`、`/execute`：高影响清理的两阶段后端合同。
- `/api/artifacts/{artifact_id}/copy-to-conversation`：跨会话用户主动复制，不授予来源长期读取。

当前 Purge 范围仅为 Artifact 内容和内部文件注册引用；消息、CTX、连接桥包和会话本体不在本小阶段删除。

## V42-BE-NB-01

- `private_ai_terminal.db.migrations.v42_0028_notebook_access`：Notebook 查看请求、验证码 grant、短时只读 session 与并发活动请求约束。
- `private_ai_terminal.repositories.notebook_access_repository.NotebookAccessRepository`：请求、grant、错误次数、单次消费和 read session 持久化。
- `private_ai_terminal.services.notebook_access_service.NotebookAccessService`：可信 Root Chat 请求、服务器 Core AI invocation 审批、HMAC 四位码验证和受控阅读。
- `private_ai_terminal.api.notebook_access`：新公共请求、验证码校验、受控阅读和撤销合同；不接受 actor/model/notebook 自报字段。
- `private_ai_terminal.services.private_notebook_service.PrivateNotebookService`：Notebook 普通日志去正文、自治写入不走通用 Pending、晋级候选不复制原 Notebook 正文。


## V42-BE-CAP-01-R1｜统一 Capability Registry

新增 `capability_registry`、`space_capability_bindings`、`turn_capability_selections`、`capability_invocations`、`capability_effective_snapshots`，迁移为 `20260730_0030_v42_capability_registry`。

可依赖：系统配置、空间显式挂载、本轮启用、模型允许范围和实际调用五个维度的有效能力计算；注册表/挂载写入统一走 PERM-01；调用收据只由内部 Adapter 创建并排除原始正文。

禁止假设：Root 挂载不会自动继承给 Room；能力存在不代表已挂载；已挂载不代表本轮启用；启用不代表实际调用；Search/MCP/Media/Skill 的 shell 状态不代表真实 Provider 或进程已生产可用。

## V42-BE-MEM-01-R1｜权限优先的 Hybrid Recall 与 Memory Debug

新增 `memory_recall_configs`、`memory_recall_runs`、`memory_recall_candidates`、`future_hooks`，迁移为 `20260731_0031_v42_memory_recall`。

可依赖：权限预过滤后再评分、版本化 scoring_breakdown、写入 top-3 摘要候选、Context Build recall 收据、activation/decay、手动 Timeline Digest、Future Hook 候选和按作用域保护的 Recall Debug。

禁止假设：当前没有真实 query embedding runtime，不伪造 semantic score；Future Hook 没有调度、通知或外部动作；top-3 不自动建边/合并；Digest/Timeline/Hook 都是 derived/candidate，不自动成为事实；archived 不物理删除；外接模型不得突破持久化 owner scope 和 `allowed_memory_layers`。


### MEM-01 formal-write addendum

- Public decay, timeline-digest, and future-hook mutations use PERM-01 PendingChangeService.
- Every proposal requires `X-Idempotency-Key`; target state is unchanged until explicit confirmation and apply.
- Recall reads, debug receipts, and top-3 previews remain non-formal read/explain flows.

## V42-BE-CTX-01-R1｜统一 Capability Result Receipt

新增 `capability_context_results` 与 `CapabilityResultService`，形成 `Capability Invocation succeeded → 冻结结果 Hash → 用户显式 grant/revoke → Context Builder 显式 result id 选择 → 不可变 CTX` 的受控链路。迁移：`20260731_0032_v42_capability_context_results`。

可依赖：公开 API 不能登记可信结果；结果不能来自 running/failed/cancelled invocation；通用 Context Builder 不自动捞取最近结果；跨 Space、跨 Turn、模型不兼容、未授权、已撤销和 Hash 异常均不能进入上下文。

禁止假设：旧 Search、MCP、Media、Python Sandbox 和 CLI Adapter 已经全部迁移；真实 Search Provider、MCP Runner、Media Provider 和生产 Sidecar 仍未在本阶段启用。

## V42-BE-RUN-01-R1｜可信 Runtime Result Receipt

新增迁移 `20260731_0033_v42_trusted_runtime_results`，在 `python_sandbox_jobs` 和 `cli_runs` 上保存唯一的 `capability_invocation_id` 与 `capability_context_result_id`。

可依赖：Python Sandbox 和 CLI Runtime 的可信执行会创建实际调用收据；成功结果冻结后默认 `available`，必须由用户显式 grant；Context Builder 兼容 source 只解析本轮明确选择且通过 Space、Turn、模型、状态和 Hash 校验的统一结果；取消、失败和阻断不会产生上下文结果。

禁止假设：旧无 Turn 调用是可信结果；Sandbox 或 CLI 执行成功会自动进入上下文；CLI 结果授权扩大文件、Shell、网络、记忆、Notebook、Room、Project 或操作系统权限；生产 Sidecar、最终 TUI、具体 Room、真实 Search/MCP/Media Provider 已完成。

## V42-BE-EXEC-01-R2｜CLI Sidecar 生产就绪与进程边界

新增迁移 `20260731_0034_v42_cli_runtime_readiness`，保存 Hash 绑定、短时有效且不可作为授权使用的 `cli_runtime_readiness_reports`，并在 `cli_sessions.readiness_report_id` 冻结实际会话使用的报告。

可依赖：生产真实 Sidecar 默认关闭；生产会话必须有显式开关和新鲜匹配的协议探测报告；命令来源、WSL 路径映射、Engine 源码或配置发生变化时旧报告失效；Sidecar 使用最小化环境和独立运行目录，不继承 secret-like 环境变量；子进程使用独立进程组，取消、超时和退出执行有界清理；Runtime Checkpoint 与进程清理状态进入事件流和运行结果。

禁止假设：readiness report 是权限授权；Sidecar 可以绕过 Capability Manifest、Permission Kernel、待确认、Context Builder 或系统日志；生产 Sidecar 已默认启用；最终 TUI、具体 Room、最终前端或真实 Search/MCP/Media Provider 已实现。


## V42-BE-SEARCH-01-R1｜可信 Search Provider Adapter

新增迁移 `20260731_0035_v42_trusted_search_provider`。`search_runs` 现在区分 `legacy_untrusted` 与 `trusted_provider`，并保存唯一调用/结果收据、Provider、请求/响应 Hash 和执行时间。

可依赖：Brave Web Search 使用服务器内部固定端点 Adapter；API Key 仅通过安全引用解析；原始 Provider 响应正文和密钥不写入 SQLite、日志或 CTX；成功结果默认 `available`，用户确认后才可 `granted`；Context Builder 只接受本轮明确选择且通过 Space、Turn、模型和 Hash 校验的搜索结果；客户端提交结果不能冒充可信 Provider 输出。

禁止假设：搜索执行自动授予网络或其他权限；搜索层产生最终回答；任意自定义搜索 URL 可作为可信 Provider；真实 MCP Runner、Media Provider、浏览器抓取、最终前端、具体 Room 或 TUI 外观已完成。

## V42-BE-MCP-01-R1：可信 MCP Runner

新增迁移 `20260731_0036_v42_trusted_mcp_runner`。MCP Server 可通过不含明文凭据的 `env_key_refs` / `header_key_refs` 绑定本地安全凭据；服务器内部 Runner 支持受控 stdio 与 Streamable HTTP，旧 HTTP+SSE 兼容配置继续保留但不得作为可信 Runner 执行。

可信工具调用必须绑定当前 Space、Turn、模型实例和 `Capability Invocation`。执行成功后，规范化结果、请求/响应 Hash、协议版本和执行时间写入 `mcp_tool_invocations`，并冻结为统一 `capability_context_result`。结果默认 `available`，只有用户另行授权且 Context Builder 明确选择相同 invocation id 时才能进入上下文。客户端提交的 `result_text` / `result_json` 永久标记为 `legacy_untrusted`。

Runner 不使用 shell，使用清理后的环境，限制超时与响应大小，拒绝远程明文 HTTP、重定向和旧 SSE Runner；凭据只在执行前解析，回显凭据会被替换，图片或其他二进制负载不会写入模型上下文。

## V42-BE-MEDIA-01-R1

新增迁移 `20260731_0037_v42_trusted_media_provider`。服务器内部 `http_json_media` Adapter 支持 OCR、图片理解、图片生成、语音转文字和文字转语音；输入输出二进制仅保存在服务器所有文件路径，SQLite 只保存引用、大小、MIME 与 SHA256。可信结果绑定 Capability Invocation / Context Result，默认 `available`，只有用户确认和显式 grant 后才能由 Context Builder 按同一 Space、Turn 和模型身份选择。客户端提交结果继续保留为 `legacy_untrusted`。

## V42-BE-SKILL-01-R1｜版本化 Skill 流程合同

新增迁移 `20260801_0038_v42_skill_contracts`，包含 `skill_definitions`、`skill_versions`、`space_skill_bindings` 与 `skill_runs`。Skill 是版本化提示和步骤编排合同，不是权限主体；定义和挂载写入继续统一通过 PERM-01 Pending Change。

可依赖：Skill 必须在目标 Space 显式挂载，Root 挂载不向 Room 继承；准备运行时重新核对 `skill_runtime` 以及每个能力步骤的注册状态、同 Space 挂载、本轮启用和模型 `allowed_tools`；成功只冻结 `contract_only` 计划和统一 Capability Result，默认 `available`，必须显式 grant 才能进入 Context Builder。

禁止假设：SKILL-01 不执行任何步骤、不创建步骤级 invocation、不接受 Shell/command 字段、不授予文件、网络、记忆、Notebook、Room、Project 或操作系统权限。最终前端、视觉、完整交互、TUI 外观和具体 Room 继续后置。


## V42-BE-TUI-01-R1｜作用域绑定的 TUI Capability Manifest

不新增数据库迁移，后端版本为 `0.35.0`。新增 `TuiCapabilityManifestService`，通过 `v42-tui01-v1` 为 Root Chat、Room 和 Project 生成不同的后端持有、Hash 冻结合同，并在每次 CLI/TUI Runtime start 前重新核验。公共低层 CLI payload 无法写入受保护的 `tui_contract`、策略版本和 Hash。

可依赖：Root profile 的治理能力只标记为后端控制面路由；Runtime 实际只允许 workspace list/read/patch proposal。Room 和 Project profile 明确拒绝一级 Room 创建、全局 MCP/Skill 配置、系统设置写入、其他 Room 读取和外部路径读取。

禁止假设：manifest 不是权限授权；命令执行、直接写入、网络、预览、快照、最终 TUI 外观、具体 Room 和 AI 沙盒游戏 Room均未完成。

## V42-BE-GROK-01-R1｜Grok Build Runtime Provenance Attestation

新增 `GrokBuildRuntimeAttestationService` 与 `v42-grok01-v1` 合同。Managed WSL Engine 必须匹配 provider-neutral Fork policy、SOURCE_REV、upstream baseline 和封印 binary SHA256；动作面必须精确为 describe/list/read/propose-patch/long-running，直接模型调用、上游登录、遥测、更新、云会话、网络、任意 Shell 和生产直接写入必须为 false。

CLI readiness report 冻结 attestation SHA256，生产 Runtime start 前重新核验。Attestation 不授予任何权限，不启动 Runtime；最终 TUI、前端、视觉、具体 Room 和 AI 沙盒游戏 Room继续后置。


## V42-BE-WORLD-01-R1｜版本化 Worldbook 与确定性 Context Builder 来源

新增迁移 `20260801_0039_v42_worldbook_contracts`，包含 `worldbook_entries` 与不可变 `worldbook_versions`。Worldbook 只允许归属 Room、Project 或 Object；Root 不能作为 owner，Root 内容也不会向 Room 自动继承。创建、版本更新和启停统一经过 PERM-01 Pending Change。

可依赖：触发规则固定为 Unicode casefold 后的关键词子串匹配；Project 条目必须有真实 conversation link；Object 条目必须位于持久化会话所属 Room；Context Builder 是唯一模型上下文入口，并冻结 entry/version、命中词、优先级、token budget、实际 token 数、内容 Hash 和截断状态。历史 CTX 不因后续版本更新或禁用而改变。

禁止假设：Worldbook 不是公共核心记忆或 Private Notebook，不授予记忆、Notebook、文件、跨 Space、Shell、网络或操作系统权限；不提供语义触发、模型自主触发、最终前端、视觉、完整交互、TUI 外观、具体 Room 或 AI 沙盒游戏 Room。

## V42-BE-PROMPT-01-R1｜后端持有 System Protocol 与不可变 CTX 绑定

不新增数据库迁移；后端版本为 `0.38.0`。新增 `SystemProtocolService`、只读 contract/preview API 和 `v42-prompt01-v1` 合同。Context Builder 的 `system_identity` 来源不再使用无版本硬编码字符串，而是冻结后端强制协议及可选版本化任务指导。

可依赖：持久化身份是唯一身份来源；同 Space/同 Turn Capability Registry 仅描述可用能力，不执行工具、不授予权限；无 Turn 时有效能力为空；用户任务指导需显式用途与精确 Space，版本和内容 Hash 进入历史 CTX；Root 不向 Room 继承。

禁止假设：公开 API payload 可以覆盖协议、身份、能力或 Hash；Prompt 可以扩大权限、读取公共核心记忆/Private Notebook、启用 Shell/网络、绕过 Pending Change 或替代专用执行器；最终前端、视觉、完整交互、TUI 外观和具体 Room 已完成。



## V42-BE-SANDBOX-01-R1｜可信受限 Python Sandbox

后端版本 `0.39.0`，数据库保持 `20260801_0039_v42_worldbook_contracts`。新增 `v42-sandbox01-v1`、不可变执行计划、Runner 源码 Hash、Python audit hook、路径/网络/subprocess/环境/output 边界和诚实平台降级。Sandbox 不授予任何权限；可信结果仍需统一收据、显式 grant 与 Context Builder 选择。最终前端、TUI 外观和具体 Room 未实现。

## V42-BE-VERIFY-01-R1｜可重复只读验收门统一

不新增数据库迁移，后端版本保持 `0.39.0`，数据库保持 `20260801_0039_v42_worldbook_contracts`。新增统一的 `scripts/run_verification.py`、机器可读 `V42_VERIFICATION_REPORT_V1`、Windows PowerShell 入口和仓库只读守卫。

可依赖：格式、静态安全、内存编译和 pytest 使用同一验证入口；pytest 禁用仓库缓存且 Python 禁止写入 bytecode；验证前后对项目管理文件逐一计算大小和 SHA256，任何新增、删除或改写都会使验证失败。历史 `docs/session_handoffs` 作为封板证据按原字节保留，不再被活动源码格式规则重写。

禁止假设：VERIFY01 不增加业务能力、权限、数据库表、Shell、网络、GUI、TUI 外观、具体 Room 或 AI 沙盒游戏 Room；Linux 验证不能冒充 Windows 实机验证，正式项目仍只能通过事务安装包修改。

## V42-BE-REFLECT-01-R1｜可审查的错误反思记忆合同

不新增数据库迁移，后端版本保持 `0.39.0`，数据库保持 `20260801_0039_v42_worldbook_contracts`。新增 `v42-reflection-v1`，复用已封板的 Memory Card、Memory Link、Alive Memory、Audit 与 PERM-01 Pending Change 底层。

可依赖：反思记录拥有显式 lifecycle、设备/系统/Shell/项目/Space/工具/路径作用域、literal/regex 精确 trigger、脱敏证据和稳定 fingerprint；重复候选只累积证据；只有用户确认并应用 Pending Change 后的 approved lesson 才能匹配；退役后立即停止未来匹配。

禁止假设：反思记录不授予文件、Shell、网络、记忆、Notebook、Room、Project 或操作系统权限；不自动批准、不自动执行、不使用模糊语义匹配、不进行 LLM 蒸馏或自主修改；本阶段尚未接入 Context Builder、CLI、GUI 或 TUI。

## V42-CLI-FINAL-01-R2｜CLI 最终产品边界（正式事务候选）

在 `POST-REFLECT01` 基线上增加产品级 CLI doctor、生产安全启动入口、FastAPI 启动/关闭
生命周期、重启后的 fail-closed durable/live 协调、恢复型错误合同，以及 CLI Orchestrator
创建 session 前的 approved-only Reflection preflight。

可依赖：doctor 与主动 probe 都不授予权限；只有持久化 readiness report 可参与生产激活；
失去 live handle 的 active session/run/task 会失败关闭；关闭时清理全部 registry handle；
Reflection 只保存 lesson ID/数量/约束 Hash，不向 WSL Runtime 发送 evidence 或匹配正文。

禁止假设：R2 候选在事务状态 installed 且三层封板通过前已经成为正式基线；不得把 doctor 当成 readiness
attestation；不得把 Reflection 当成权限、动作扩展或 patch 批准；不得新增 arbitrary shell、
网络访问、WSL 直接模型调用或正式工作区直接写入。本阶段无数据库迁移，不修改两个 WSL
源码仓库。

## V42-TUI-FINAL-01-R2｜本地受控终端界面

不新增数据库迁移，后端版本保持 `0.39.0`，两个 WSL 仓库不修改。新增仅连接 loopback 后端的
Python 标准库 TUI、可信本地会话初始化、Root/Room/Project scope 与 manifest 展示、doctor/readiness、
结构化动作、事件流、cancel/timeout、Change Set/Pending Change 审查与安全退出。

可依赖：TUI 不读取 SQLite，不启动任意 Shell，不直接启动 WSL，不访问外部主机，不制造 manifest；
所有身份、scope、权限、Reflection、Runtime 和正式文件写入仍由后端拥有。补丁提案必须经过 review、
Pending Change、基线 Hash、快照、写后验证与回滚。退出会请求关闭活动 session。

兼容修正：Fake Runtime 的单文件补丁移除正式应用器不支持的 `diff --git` 元数据行，使其与既有严格
`---`/`+++` unified-diff 合同一致；任务同步保留用户已显式设置的 trusted result `granted`/`revoked`
状态，不再刷新为 `available`。两项修正都不扩大动作面、上下文来源或权限。

禁止假设：TUI 外观是 GUI；TUI 可以执行原始命令、读取 Cookie/凭据、直接写数据库/工作区、绕过
Permission Kernel/Pending Change，或把 doctor/readiness/Reflection/manifest 当成授权。


## V42-GUI-FINAL-01-R1｜本地图形命令中心候选

不新增数据库迁移，不修改两个 WSL 仓库，后端版本暂保持 `0.39.0`。在既有唯一正式静态前端上增加
自适应明暗外观、命令面板、CLI Doctor/readiness 状态、结构化动作、事件流、会话/任务历史、
Root/Room/Project manifest、approved-only Reflection 摘要、Change Set/Pending Change 审查以及
显式 CLI result-context grant/revoke。

可依赖：所有浏览器请求只经过共享 `modules/api.js` 并使用相对 loopback API；GUI 启动器只接受
loopback host、关闭 reload、使用项目 `.venv\Scripts\python.exe`；前端不读取存储层、不直接启动
WSL、不写正式工作区、不制造 scope/manifest/权限，也不暴露 Cookie、凭据或 Reflection evidence。

禁止假设：图形界面拥有任意 Shell、外部网络、自动 patch 批准、自动结果注入或数据库权限；Doctor、
readiness、Reflection 和 manifest 都不是授权。正式 Windows 事务、真实回滚、保留重装和三层封板
通过前，本段只描述候选。

## V42-DIST-01-R1｜安装、首次运行、备份恢复与发行介质

在 `POST-GUI-FINAL01` 上新增发行运维层，不新增数据库迁移，不修改 WSL。
新增离线 wheelhouse 安装入口、首次运行配置、CSPRNG 本地会话与 Notebook
秘密生成、安装 Doctor、一致性备份、停机恢复、便携源码清单和确定性发行 ZIP。

发行层不成为权限主体：GUI/TUI、Permission Kernel、Pending Change、Reflection、
Change Set、审计和数据库迁移仍由既有后端合同控制。发行包排除 `.env`、`.venv`、
SQLite 运行数据、缓存和版本控制元数据。Windows 包装器仅在创建新虚拟环境时
解析 `python.exe`，之后始终调用 `.venv\Scripts\python.exe`，禁止 `py -3`。
