# 项目状态

更新时间：2026-06-29
当前模块：M26｜Python 沙盒

## 当前已完成模块

| 模块 | 状态 | 说明 |
|---|---|---|
| M00｜架构冻结与验收矩阵 | 部分完成 | 文档契约、manifest、交接模板与架构验收矩阵保留 |
| M01｜仓库与本地运行骨架 | 完成 | FastAPI 工厂、配置、健康检查、统一错误、request_id、静态首页、本地命令、CI 和测试 |
| M02｜数据库、迁移与持久化基础 | 完成 | SQLite、正式迁移、仓储、Unit of Work、备份/恢复演练 |
| M03｜Space 树、设置与 Prompt 版本 | 完成 | `spaces`、系统 seed Space、Space/Settings/Prompt 服务与 API |
| M04｜模型实例与核心 AI 身份绑定 | 完成 | `model_instances`、`core_ai_identities`、显式身份绑定、默认核心模型切换、能力计算 |
| M05｜API Key 与 Provider 调用网关 | 完成 | `api_key_refs`、Provider 抽象、OpenAI-compatible/OpenRouter/Ollama/Fake Provider、token usage 与脱敏调用日志 |
| M06｜会话、消息、版本与分支 | 完成 | `conversations`、`conversation_branches`、`messages`、`message_versions`、`message_token_stats` |
| M07｜审计日志、权限与待确认变更 | 完成 | `audit_logs` 增强、`policy_decisions`、`pending_changes`、`permission_confirmations` |
| M08｜核心 AI 调用与主线隔离 | 完成 | 四核心身份解析、核心调用生命周期、Provider 关联、错误不落虚假 assistant 消息 |
| M09｜Context Builder 与不可变上下文记录 | 完成 | 唯一上下文入口、消息/系统身份来源、来源状态、token 预算、快照/hash 记录 |
| M10｜Terminal Shell、统一聊天 UI 与 Context Badge | 完成 | 三栏静态 Shell、统一聊天组件、消息版本/分支操作入口、Context Badge 与 Context Detail Modal |
| M11｜Space / Object 记忆卡 | 完成 | `memory_cards`、`memory_links`、candidate/active/archived/deprecated/conflicted、局部记忆接入 Context Builder |
| M12｜Public Core Long-term Memory | 完成 | `public_memory_chunks`、`public_memory_embeddings`、`embedding_models`、BGE v1.5 配置、公共核心检索与权限闭环 |
| M13｜核心 AI 私人 Notebook | 完成 | `private_notebooks`、`private_notebook_databases`、`private_notebook_pages`、`private_notebook_blocks`、`private_notebook_decorations`、显式绑定判权、绿区装修、重要页删除与晋级公共记忆待确认、Context Builder 私人 Notebook 摘要/块引用 |
| M14｜Reference Bridge 跨空间引用 | 完成 | `reference_bridges`、授权引用快照、persistent 确认、撤销/过期隔离、Context Builder 引用 provider、Context Detail bridge 元数据、写回建议不自动应用 |
| M15｜房间级外接 API 与作用域隔离 | 完成 | 房间/对象级外接模型配置、作用域校验、输出隔离与候选摘要导出 |
| M16｜Compression Worker 与安全降级 | 完成 | 本地/轻量整理模型配置、任务记录、JSON 校验、降级策略、Context Builder 压缩层记录 |
| M20｜备份、导入导出与迁移恢复 | 完成 | 一致性备份、redacted export、import、restore preflight、zip-slip 防护 |
| M21｜全量集成、越权攻击测试与本地发布 | 完成 | 最终集成与越权测试、发布清单、最终报告、本地发布基线 |
| M22｜v3.12 simple UI shell | 完成 | 左侧主入口、输入框工具方格、模型选择、右侧 Canvas 占位；不做最终 UI 精修 |
| M23｜供应商与模型角色后端 | 完成 | 供应商分组、供应商配置、模型列表缓存、模型角色槽位与角色分配；前端只加 Models 占位面板 |
| M24｜模型切换摘要 | 完成 | 确认式第三人称摘要桥、summary 系统卡片、Context Builder source 与 CTX 计数 |
| M25｜Project 文件与 Canvas 后端 | 完成 | Project、文件注册表、Canvas 状态、project_files Context Builder source 与 CTX 记录 |
| M26｜Python 沙盒 | 完成 | 用户确认式沙盒任务、静态安全扫描、隔离工作目录、stdout/stderr、生成文件登记、Canvas 回填与 CTX 记录 |



## M26 新增能力

- 新增 `python_sandbox_jobs` 与 `python_sandbox_files`。
- 新增 Python 沙盒任务创建、拒绝、确认运行和查询 API。
- 沙盒任务必须用户确认后执行；高风险脚本会在执行前被静态扫描阻断。
- 运行使用隔离工作目录、超时限制、最小环境和 `python -I`。
- stdout/stderr、exit_code、生成文件和安全扫描结果均持久化。
- 生成文件登记为 `project_files.file_kind = sandbox_output`，但原始二进制不写业务表。
- Canvas 自动回填 `python_result` tab。
- Context Builder 新增 `python_sandbox` source 与 CTX 计数。

## M23 新增能力

- 新增 `provider_groups`，提供供应商设置页分组基础。
- 新增 `provider_configs`，保存供应商名称、API Base URL、API Path、API 模式、网络代理、多 Key 开关、模型列表缓存和余额元数据。
- 新增 `model_role_slots`，初始化主聊天模型、四个核心 AI 当前底层模型、房间 / Project 外接模型、整理模型、搜索整理模型、OCR、图片理解、生图、语音、Embedding、代码辅助和备用降级槽位。
- 新增 `model_role_assignments`，支持 global / project / space / object 作用域预留。
- 新增 Provider Roles API 和服务层，供应商与角色写操作均写 mutation_log。
- 角色分配只选择模型实例，不改变模型身份，不授予记忆权限，不绕过 Context Builder。
- Shell bootstrap 和 health 增加 M23 状态，右侧 Canvas 新增 Models 占位面板。

## M22 新增能力

- 基于 M21 干净发布基线新增 v3.12 simple UI shell。
- 左侧入口改为设置、新聊天、搜索、聊天记录、MCP、Project，核心 AI 主线不在前端左侧单独暴露。
- 中间聊天区保留 M10 统一聊天、消息编辑、版本、重答、截断和 Context Badge。
- 输入框底部加入工具、模型选择和发送，工具方格目前只作为后续功能入口。
- 右侧 Canvas 增加 CTX、Memory、Notebook、Files、Sandbox、Changes、Logs 占位，并支持前端折叠。
- 后端 shell/health 增加 M22 flags，但不新增数据库迁移。
- 前端仍不直连数据库、不自行判权、不伪造 token、不绕过 Context Builder。

## 当前架构基线

- Core AI 固定四类：Gemini、GPT、Claude、Grok。
- 模型核心身份由 `system_identity_type = core_ai` 与 `core_ai_binding` 显式决定。
- `upstream_model_id`、`user_display_name`、`provider_name`、`api_base_url`、Provider 返回模型名不能决定核心身份。
- Room External Model 与 Compression Worker 默认无核心权限，不能读取公共核心长期记忆或任何核心 AI 私人 Notebook。
- `qwen-local-summary:latest` 应作为 one-shot `compression_worker` 使用，不继承历史 session，不读取 public_core_memory，不决定权限或正式写入。
- `qllama/bge-small-zh-v1.5:latest` 登记为 M12 默认 Ollama embedding 模型，用于 public_core_memory 的未来真实向量生成。
- 公共核心长期记忆复用 `memory_cards.owner_scope = public_core` 作为卡片外壳，但 chunk 与 embedding 使用独立表，避免污染 Space/Object 局部记忆。
- public_core candidate 不进入上下文；active 只能通过 Pending Change 确认后进入检索；archived/deprecated/conflicted 不进入新的上下文。
- Context Builder 是全系统唯一上下文入口；房间不得复制或绕过。
- Context Build Record 保存快照与 hash，后续源消息、记忆卡、chunk 或 embedding 变化不改变历史记录。
- Terminal Shell 只展示后端聚合数据，前端不直连数据库、不自行判权、不伪造 token 或上下文。

## 数据库状态

- M00 迁移：`N/A-M00-DOCS-ONLY`。
- M01 迁移：`N/A-M01-RUNTIME-SKELETON`。
- M02 迁移：`20260625_0001_m02_base_persistence`。
- M03 迁移：`20260625_0002_m03_space_tree_settings_prompts`。
- M04 迁移：`20260625_0003_m04_model_instances_core_ai_identities`。
- M05 迁移：`20260625_0004_m05_provider_gateway_api_keys`。
- M06 迁移：`20260625_0005_m06_conversations_messages_versions_branches`。
- M07 迁移：`20260625_0006_m07_audit_policy_pending_changes`。
- M08 迁移：`20260625_0007_m08_core_ai_invocation_isolation`。
- M09 迁移：`20260625_0008_m09_context_builder_records`。
- M11 迁移：`20260625_0009_m11_space_object_memory_cards`。
- M12 迁移：`20260626_0010_m12_public_core_memory`。
- M13 迁移：`20260626_0011_m13_private_notebooks`。
- M14 迁移：`20260626_0012_m14_reference_bridges`。
- 当前最新 schema：`20260629_0018_m26_python_sandbox`。

## M14 新增能力

- 新增 `reference_bridges` 表，记录 source、target、direction、granularity、snapshot、lifecycle、expires_at、revoked_at、auto_update 和 writeback_policy。
- `auto_update` 默认 false，创建时 snapshot 稳定保存；旧 `context_build_record_items` 保留当时引用快照。
- `writeback_policy` 默认 `suggest_only`，写回只生成建议或 pending change，不自动写回 source/target。
- `persistent` bridge 必须进入 `pending_changes`，确认并 apply 后才创建 active bridge。
- Context Builder 增加 `reference_bridge` provider，撤销和过期 bridge 不进入新上下文。
- 外接模型只有在 `allowed_model_instance_ids` 中被明确列入才可读取 bridge。
- Bridge 不允许绕过 public_core_memory 或 private_notebook 权限，也不做跨 Notebook 引用桥。
- Context Detail 展示 bridge_id、source、target、granularity、snapshot_hash、send_granularity。
- 创建、读取、展开、撤销、写回建议均写 `reference_bridge_log`。

## M13 新增能力

- 新增五张核心 AI 私人 Notebook 专表，不使用 `memory_cards` 代替页面块结构。
- 每个 `core_ai_binding` 初始化唯一 Notebook：`gemini`、`gpt`、`claude`、`grok`。
- 每本 Notebook 初始化首页、日记页、表格页和基础块。
- Notebook 权限只认 `system_identity_type = core_ai` 与小写 `core_ai_binding`，不认 API 模型 ID、Provider 模型名或显示名称。
- GPT 不能访问 Claude Notebook，Claude 不能访问 GPT Notebook。
- `room_external_model` 与 `compression_worker` 即使上游模型名含 Claude/GPT/Gemini/Grok，也不能访问任何私人 Notebook。
- 绿区装修支持 icon、cover、排序、折叠、布局等自动应用并写 `notebook_decoration_edit` 日志。
- 重要页删除、重要长期判断、晋级公共核心长期记忆走 `pending_changes`。
- Notebook 晋级 public_core 只生成 `candidate`，不绕过 M12 active 确认边界。
- Context Builder 增加 `private_notebook` source，只在 `memory_mode = 3` 且当前模型为所属核心 AI 时注入页面摘要/块引用。
- Context Detail 通过 `context_build_record_items.metadata_json` 展示 notebook/page/block 与发送粒度。
- Shell 增加 Notebook 最小验收面板。

## M12 新增能力

- 新增 `embedding_models`，默认登记 `bge-small-zh-v1.5`，Ollama 模型名为 `qllama/bge-small-zh-v1.5:latest`。
- 新增 `public_memory_chunks`，保存 public_core active 卡的标题/摘要 chunk 与内容 chunk，记录卡版本、快照、hash 与来源。
- 新增 `public_memory_embeddings`，保存 embedding 版本、状态、hash 和向量元数据；没有 ready 向量时明确 degraded，不伪造向量结果。
- 新增 `PublicMemoryService` 与 `/api/public-memory/*` API。
- Context Builder 增加 `public_core_memory` provider，只在 `memory_mode = 3` 且模型实例为显式 `core_ai` 时生效。
- `room_external_model`、`compression_worker`、`tool_model`、`none` 对 public_core_memory 的读取、检索、上下文召回全路径后端拒绝。
- public_core 激活、更新、归档均通过 Pending Change；激活和更新后重建 chunk，旧 chunk 标记 stale，归档后 chunk 标记 archived。
- 检索日志记录模型身份、分数、发送粒度、源卡与 degraded 状态。
- health 与 shell bootstrap 增加 M12 标记。

## 测试状态

本次 M26 沙盒验证：

- `python scripts/static_check.py`：通过。
- `python scripts/check_format.py`：通过。
- `pytest -q`：176 passed, 1 warning, 112 subtests passed。
- `python -m compileall -q src tests scripts`：通过。
- `python -m unittest discover -s tests -p "test_*.py"`：Ran 20 tests, OK。

## 后续禁止假设

- 不要把 Reference Bridge 当成记忆合并或自动写回机制。
- 不要让 Reference Bridge 绕过 public_core_memory 或 private_notebook 权限。
- 不要让外接模型或 compression_worker 通过 public-memory API、Notebook API、旧 memory API 或 Context Builder 间接读取 public_core_memory 或任何核心 AI 私人 Notebook 原文。
- 不要把 BGE 配置等同于已经有 ready 向量；无向量时必须清晰 degraded。
- 不要把 M10/M12 工程验收 UI 当作最终用户体验 UI。
- 不要让 qwen-local-summary 继承历史 session 或读取公共核心长期记忆。


## M15｜房间级外接 API 与作用域隔离

已新增 external_api_configs、external_model_outputs、模型实例 allowed_object_ids、房间/对象级外接模型作用域校验、外接模型输出隔离与第三人称摘要候选导出。外接模型仍不得读取 public_core_memory 或任何核心 AI 私人 Notebook，且不得因上游模型名称继承核心 AI 权限。

## M16 新增能力

- 当前最新 schema 更新为 `20260626_0014_m16_compression_workers`。
- 新增 `local_compression_configs` 与 `compression_task_records`。
- 新增 compression_worker 配置、运行、验证、日志和降级服务。
- 支持 `search_compressor`、`chat_short_summary`、`title_generator`、`tag_generator`、`memory_candidate_generator`、`system_organizer`。
- JSON 修复最多一次，修复行为写日志。
- timeout、非法 JSON、修复失败、`<think>`、权限/风险判断字段、来源缺失、active memory、`must_not_export_raw=false` 均触发降级。
- 候选记忆生成由后端强制 `status=candidate` 与 `must_not_export_raw=true`。
- Context Badge 显示 compression input/output/saved tokens、downgraded 与 downgrade reason。

## M16 测试状态

- `python -m pytest tests/test_m16_compression_workers.py -q`：8 passed。
- `python -m pytest tests/test_architecture_contracts.py -q`：20 passed, 112 subtests passed。
- `python -m pytest -q`：141 passed, 1 warning, 112 subtests passed。
- `python -m compileall -q src tests scripts`：通过。
- `python -m unittest discover -s tests -p "test_*.py"`：Ran 20 tests, OK。


## M20 新增能力

- 当前最新 schema 更新为 `20260626_0015_m20_backup_import_export`。
- 新增 `backup_package_manifests` 与 `data_transfer_records`。
- 一致性备份使用 SQLite online backup，包内包含 manifest、checksum、迁移版本和恢复说明。
- Redacted export 默认不包含真实 API Key、`must_not_export_raw` 原始内容和原始敏感快照。
- Import 支持校验、基础 ID 映射、重复处理、恶意路径与 zip-slip 防护。
- Restore 支持 preflight、显式覆盖开关、失败回滚和恢复演练记录。

## M21 新增验收

- 新增全量 E2E、核心身份切换、外接模型越权、compression_worker 越权、Object IDOR、raw output 隔离、zip-slip、timeout、非法 JSON、来源缺失、备份恢复后一致性测试。
- 新增 `FINAL_RELEASE_REPORT_M21.md` 与 `RELEASE_CHECKLIST_M21.md`，明确区分已完成、部分完成、未完成、未测试。

## M24 新增能力

- 当前 v3.12 功能基线更新为 M24 模型切换摘要。
- M24 不新增 schema 迁移，复用 M08 `third_person_summary_slots`。
- 新增 `ModelSwitchSummaryService` 与 `/api/model-switch-summaries/*`。
- 支持生成候选摘要、编辑候选摘要、确认、拒绝和列表查询。
- 确认后可生成聊天历史中的 `summary` 系统卡片。
- Context Builder 新增 `model_switch_summary` source，仅允许目标 `core_ai` 读取用户确认后的第三人称摘要。
- 其他核心 AI 的原始 assistant 消息继续通过 `other_core_ai_raw_message` 排除，不会直接发给目标核心 AI。
- Shell / Health / 静态 Canvas 增加 M24 状态与入口标记。

## M24 测试状态

- `python scripts/static_check.py`：通过。
- `python scripts/check_format.py`：通过。
- `python -m pytest -q`：166 passed, 1 warning, 112 subtests passed。
- `python -m compileall -q src tests scripts`：通过。
- `python -m unittest discover -s tests -p "test_*.py"`：通过。


## M25 新增能力

- 当前最新 schema 更新为 `20260629_0017_m25_projects_files_canvas`。
- 新增 Project、Project 文件注册表和 Canvas 状态后端。
- Context Builder 新增 `project_files` source；文件进入上下文会写入 context_build_record_items。
- 文件不自动进入上下文，Canvas 不执行代码，外接模型读取 Project 文件需要显式授权。

## M25 测试状态

- `python scripts/static_check.py`：通过。
- `python scripts/check_format.py`：通过。
- `python -m pytest -q`：170 passed, 1 warning, 112 subtests passed。
- `python -m compileall -q src tests scripts`：通过。
- `python -m unittest discover -s tests -p "test_*.py"`：通过。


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

## M30 v3.11 最小活记忆完成

M30 已新增 `memory_edges`、`memory_activation_logs`、`state_digests`、`corridor_notes`，并扩展 `memory_cards` 的最小 Memory Signal 字段。Context Builder 新增 `state_digest` 与 `corridor_notes` source。

当前边界：状态摘要是 derived context，不是正式事实；走廊便签只属于对应核心 AI；记忆边不授予权限；激活日志不改变事实真实性。M30 不做 dream pass、自主醒来、复杂图谱或自动事实晋级。

## M29 MCP 兼容层完成

M29 已从 M30 干净基线重新实现，当前最新 schema 为 `20260629_0022_m29_mcp_compat`。M30 活记忆仍保留。

新增 MCP server 注册、JSON 导入、连接诊断、工具缓存、调用审批和结果记录。MCP 结果进入上下文必须走 `mcp_tool_results` source，且只包含用户确认后的工具输出。外接模型读取 MCP 工具结果必须显式拥有 `allowed_tools=["mcp_tool_results"]`。

当前边界：不做真实 MCP runner、不做自主连续工具调用、不默认允许危险工具、不授予任何额外文件/记忆/Notebook/OS 权限。
