# 项目状态

当前模块：V42-BE-PROMPT-01-R1｜后端持有 System Protocol、版本化任务指导与 CTX Hash 绑定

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

M29 已从 M30 干净基线重新实现，当前最新 schema 为 `20260723_0023_m31_cli_runtime`。M30 活记忆仍保留。

新增 MCP server 注册、JSON 导入、连接诊断、工具缓存、调用审批和结果记录。MCP 结果进入上下文必须走 `mcp_tool_results` source，且只包含用户确认后的工具输出。外接模型读取 MCP 工具结果必须显式拥有 `allowed_tools=["mcp_tool_results"]`。

当前边界：不做真实 MCP runner、不做自主连续工具调用、不默认允许危险工具、不授予任何额外文件/记忆/Notebook/OS 权限。

## M31 受控 CLI Runtime 完成

当前最新 schema 为 `20260723_0023_m31_cli_runtime`，后端版本为 `0.17.2`。

已完成 CLI Session / Run / Event / Change Set 持久化、API、审计、待确认关联和通用 ACP stdio Adapter。Adapter 已通过无 Provider、无认证、无网络的 mock sidecar 探针，覆盖 initialize、session/new、session/prompt、权限回调、事件流、取消和进程回收。

真实 Sidecar 仍默认关闭；本阶段没有把 Grok/xAI 变成系统身份，没有要求 SuperGrok，没有应用正式文件修改。下一步是建立 `terminal_cli_engine` 二改工作副本并隔离上游专属登录、遥测、自动更新和云会话。

测试：新增 M31 10 项；全仓共收集 223 项，按文件/模块分组全部通过；ACP mock probe 通过。


## M31.1 Windows 安装热修复

- mock ACP 探针只忽略 `__pycache__`、`*.pyc`、`.pytest_cache` 和常见 OS 元数据；任何实际源码或未知目录仍导致失败。
- 修复 Windows PowerShell 5.1 回滚兼容性，失败时恢复到安装前的精确文件状态。
- 不改变协议版本、数据库 schema 或真实 Sidecar 默认关闭状态。


## M31.2 Windows Sidecar 环境隔离修复

- Sidecar 每次运行使用独立临时 HOME、APPDATA、LOCALAPPDATA、PROGRAMDATA、TEMP 与 XDG 目录。
- Windows/Python 运行时缓存不再落入授权工作区。
- `SYSTEMDRIVE` 与 Windows 核心环境保留，但 Provider Token、Key、密码仍不继承。
- M31.2 mock ACP probe 在无账号、无 VPN、无真实 Sidecar 条件下通过。
- 安装修复器改由 Python 实现事务式备份和回滚，不再依赖 PowerShell 集合枚举行为。

## M34 CLI 正式变更应用状态

后端版本升级为 `0.19.0`。M33 的 Windows→WSL Provider-neutral bridge 保持不变；
M34 在主后端增加 Change Set 逐文件审阅、Pending Change 显式确认、基线冲突拒绝、
持久化快照、原子应用、部分批准和失败回滚。生产 Sidecar 默认开关仍由配置控制，
本阶段不迁移真实数据库、不调用在线模型、不要求 VPN 或 Provider 订阅。


### M34.1 Windows 换行兼容修复

- Change Set 哈希以文件实际字节为准，不把 LF 测试常量冒充 Windows CRLF 字节。
- 正式应用继续保留目标文件原有换行风格，并以落盘后的实际字节重新校验 SHA256。
- 多文件部分批准测试从工作区实际基线字节生成 before_sha256。

## M35 Chat Orchestrator 完成

后端版本升级为 `0.20.0`，最新 schema 为 `20260723_0024_m35_cli_orchestrator`。已完成 Root Chat / Room / Project CLI 作用域、Context Builder 任务取证、Provider-neutral CLI Session/Run 创建、取消、Change Set 关联和 CLI 结果显式授权回上下文。

核心边界：Runtime 不接收聊天与记忆正文；私人 Notebook 和公共核心长期记忆不能被转发给 CLI；CLI 结果不能自动进入上下文；正式补丁仍由 M34 用户审批与安全应用器控制。生产 Sidecar、正式数据库迁移和在线模型仍关闭。


## V42-BE-DATA-01-R1｜Artifact Kernel 与会话书页后端基础

后端版本升级为 `0.21.0`，最新 schema 为 `20260728_0025_v42_artifact_archive`。本阶段增加不可覆盖 Artifact 版本、来源消息和 CTX 链接、会话书页只读接口，以及只生成冻结清单而不删除数据的 retention review。连接桥冻结 TXT 和事务 purge 仍属于后续小阶段。


## V42-BE-DATA-01-R2（2026-07-28）

后端版本升级为 `0.22.0`，最新 schema 为 `20260728_0026_v42_reference_bridge_packages`。新增连接桥选择会话、跨页面选择状态、分组预览、严格后端允许清单、冻结 TXT、来源版本与 Hash、目标会话 Artifact 归档和输入附件返回。选择期间目标会话不能发送消息。冻结包不会自动进入模型上下文，也不会授予长期访问。旧 M14 HTTP 路由已安全关闭，内部历史兼容读取保留。事务 Purge 与连接桥显式 CTX 授权仍属于后续小阶段。


## V42-BE-DATA-01-R4｜Artifact 保留检查与事务 Purge

后端版本升级为 `0.23.0`，最新 schema 为 `20260728_0027_v42_retention_purge`。Artifact 创建后默认记录约 180 天的检查日期；系统只生成冻结 review，不自动删除。用户必须先确认 review，再用相同快照 Hash 准备 Purge，并以字面确认 `PURGE` 执行。Artifact 正文、预览和内部文件引用在同一 SQLite 事务中清空并形成不可变事务摘要；任何中途失败均整体回滚。复制到其他会话的 Artifact 是独立对象和独立生命周期，不随来源清理。

本小阶段只清理 Artifact 内容；聊天消息、消息版本、CTX、连接桥包和会话本身仍保留，完整会话 Purge 继续后置。没有修改前端、没有启用生产 Sidecar。

## V42-BE-NB-01｜Notebook 同意、四位验证码与受控阅读

后端版本升级为 `0.24.0`，最新 schema 为 `20260730_0028_v42_notebook_access`。新增 Notebook 查看请求、对应核心 AI 审批证明、一次性四位验证码 grant 和短时只读 session。用户请求必须绑定可信 Root Chat 会话、实际 conversation 和用户消息；审批只能使用服务器已记录且完成的对应核心 AI invocation，不能由客户端自报模型身份。

验证码使用 CSPRNG、随机 salt、服务器秘密参与的 HMAC-SHA256、版本化 TTL、错误次数锁定和单次消费；数据库与普通日志只保存 Hash 和元数据。受控阅读令牌只保存 Hash，并绑定本地用户会话、目标核心 AI 和 Notebook，支持 TTL 与撤销。旧 `/api/private-notebooks` 继续保持 403；新流程使用 `/api/notebook/request-access`、`/verify-code` 和受控 `read-view`。

同时修复 Notebook 页面/block 正文进入普通日志、原 Notebook 正文进入公共记忆 Pending、用户可提出 Notebook 晋级候选和重要页面删除错误进入普通 Pending 的旧合同。Notebook 正文仍不得进入 CTX 公开视图、普通导出、连接桥、Artifact/书页或其他核心 AI、外接模型与 compression worker。本阶段未修改前端，未启用生产 Sidecar。



## V42-BE-PERM-01｜统一权限内核、逐项批准与执行复核

后端版本升级为 `0.25.0`，最新 schema 为 `20260730_0029_v42_permission_kernel`。正式配置和系统治理写入统一生成 Pending，使用可信 `RequestContext`、作用域化幂等键、请求指纹、逐项批准/拒绝、事务应用、失败回滚和执行后冻结复核。

新增 `pending_action_items`、`permission_confirmation_items`、`pending_execution_reviews`、`write_command_receipts` 与 `pending_external_executions`。设置、Prompt、模型注册、核心 AI 默认模型、Room/Space、Project、Provider、外接模型、压缩、搜索、媒体、MCP 及备份/导入导出配置均进入正式写入口。API Key 明文只在进程内短时暂存，不进入 Pending、数据库或普通日志；在线恢复当前正式数据库继续被禁止，留给 OPS 阶段的停机恢复工具。

Root 全局配置读取与 Room 读取边界已经收紧；Room 外接模型配置和 Project 列表/修改按当前 Space 过滤并拒绝跨 Room 访问。Notebook 对应核心 AI 自治写入、聊天/消息不可覆盖历史、Artifact/连接桥/Retention、CLI/TUI 等既有专用状态机不被错误强塞入通用 Pending。本阶段未修改前端，未启用生产 Sidecar。

## V42-BE-CAP-01-R1

- 迁移：`20260730_0030_v42_capability_registry`。
- 后端版本：`0.26.0`。
- 新增统一能力注册、显式 Space 挂载、本轮启用、有效能力冻结快照和实际调用收据。
- Root 挂载不向 Room 自动继承；Room 只能查看和管理自己的显式挂载。
- 注册表和挂载变更进入 PERM-01；本轮选择不授予未挂载能力。
- 外接模型有效能力必须同时满足当前空间挂载、本轮启用和模型 `allowed_tools`。
- Search、MCP、Media、Skill 等状态诚实标为 shell/disabled；不声称真实执行。
- 不提供公开“创建调用收据”接口；调用收据只能由受控内部 Adapter 生成。
- 原始工具输入和输出正文不进入普通日志或调用收据。
- 前端未修改，生产 Sidecar 未启用。

## V42-BE-MEM-01-R1

- 迁移：`20260731_0031_v42_memory_recall`。
- 后端版本：`0.27.0`。
- 新增权限优先的本地/公共记忆召回、版本化评分分解、召回运行与候选冻结记录。
- 写入时返回最多三条摘要关联候选，不自动合并或创建正式关联边。
- Context Builder 保存 recall reason、scoring breakdown、降级路径和实际发送 activation。
- 新增手动 Timeline Digest、Future Hook 候选、Activation/Decay 和 Recall Debug 后端合同。
- 外接模型必须匹配持久化 owner scope 和显式允许的记忆层；跨 Room 按 ID 读取、触发或修改被拒绝。
- 当前无真实 query embedding；按诚实降级链使用关键词、标题摘要、tag、时间、重要度、激活和边。
- 前端未修改，定时器和生产 Sidecar 未启用。


### MEM-01 formal-write addendum

- Public decay, timeline-digest, and future-hook mutations use PERM-01 PendingChangeService.
- Every proposal requires `X-Idempotency-Key`; target state is unchanged until explicit confirmation and apply.
- Recall reads, debug receipts, and top-3 previews remain non-formal read/explain flows.

## V42-BE-CTX-01-R1｜统一能力结果收据与 Context Builder Gate

后端版本升级为 `0.28.0`，最新 schema 为 `20260731_0032_v42_capability_context_results`。新增 `capability_context_results`，把成功的 `capability_invocation` 与可进入上下文的冻结结果分离：只有内部受控 Adapter 能登记结果；用户只能对已有结果执行显式上下文授权或撤销。

Context Builder 新增通用 `tool_results` source。结果必须由本轮明确提供 result id，并同时满足成功调用收据、相同 Space、相同 Turn、模型绑定兼容、`granted` 状态和冻结 Hash 复核；不再允许通用通道自动选择“最近成功结果”。每条实际发送结果在不可变 CTX 中记录 result id、invocation id、capability key、原来源、输入/输出 Hash 和 context Hash。

本阶段保留旧 `python_sandbox`、`web_search`、`media_assets`、`mcp_tool_results` 和 `cli_tool_results` source 以避免破坏兼容性；尚未把这些旧 Adapter 迁移到统一结果通道，也没有把客户端提交的 Search/MCP/Media shell 输出误标为可信 Provider 输出。前端未修改，生产 Sidecar 未启用，正式项目和正式数据库未写入。

## V42-BE-RUN-01-R1｜Python Sandbox 与 CLI Runtime 接入统一收据链

后端版本升级为 `0.29.0`，最新 schema 为 `20260731_0033_v42_trusted_runtime_results`。`python_sandbox_jobs` 与 `cli_runs` 现在都能持久绑定统一 `capability_invocation` 和冻结 `capability_context_result`。可信执行必须同时满足同一 Space 的显式能力挂载、本轮启用、模型允许范围和服务器 RequestContext；成功结果只进入 `available`，不会自动授权进入上下文。

Python Sandbox 与 CLI Runtime 的 Context Builder 兼容 source 不再读取各自旧表中的“最近成功结果”。它们只接受本轮显式 job/task id，并必须解析到同 Space、同 Turn、同模型、已授权、Hash 复核通过的统一结果。CLI 取消和失败会关闭调用收据且不生成可授权结果；M35 的 grant/revoke 已委托给统一结果服务。旧调用方式仍可执行以避免破坏历史 API，但明确标记为 `legacy_untrusted`，不能进入模型上下文。

本阶段没有修改最终前端、没有制作具体 Room、没有设计 TUI 外观，也没有启用生产 Sidecar。真实 Search Provider、MCP Runner 和 Media Provider 仍未接入。

## V42-BE-EXEC-01-R2｜真实执行边界与生产 Sidecar 就绪审计

后端版本升级为 `0.30.1`，最新 schema 为 `20260731_0034_v42_cli_runtime_readiness`。新增 `cli_runtime_readiness_reports`，并将通过 Hash 绑定且有有效期的就绪报告绑定到 `cli_sessions`。就绪报告只证明当前命令来源、工作目录映射、协议能力、环境隔离和进程清理策略经过检查，不是文件、命令、网络、记忆、Notebook、Room 或操作系统权限授权。

可依赖：生产环境默认关闭真实 Sidecar；生产启用必须同时具备后端显式开关和新鲜、匹配、通过的就绪报告；命令来源、源码 Hash、WSL 路径映射或配置变化会使旧报告失效；Sidecar 环境不继承凭据样式环境变量；进程使用独立进程组，超时和取消执行有界的进程树终止；initialize 和 session/new 后写入 Runtime Checkpoint；正式文件应用仍必须经过既有 Diff、待确认、Hash 校验、快照和回滚链。

禁止假设：就绪报告本身授予执行权；安装了 WSL Engine 就代表生产可用；任意显式命令可以在生产运行；Sidecar 可以直接调用模型、读取 Provider 凭据或绕过 Permission Kernel；最终 TUI、前端视觉、具体 Room、真实 Search/MCP/Media Provider 已完成。


## V42-BE-SEARCH-01-R1｜真实 Search Provider 与可信证据收据

后端版本升级为 `0.31.0`，最新 schema 为 `20260731_0035_v42_trusted_search_provider`。新增服务器内部 Search Provider 协议和固定官方 HTTPS 端点的 Brave Web Search Adapter。真实搜索必须经过本地 API Key 引用、同 Space 能力挂载、本轮启用、模型允许范围与 `Capability Invocation`；规范化结果、请求/响应 Hash 和 Provider 时间信息持久化到 `search_runs`，成功结果冻结为统一 `capability_context_result`，默认不会自动进入上下文。

Context Builder 现在要求明确 `search_run_id`，不再自动选择最近成功搜索。可信搜索必须同时满足同一 Space、Turn、模型、用户显式授权和冻结 Hash 复核；旧客户端 `raw_results` 入口只保留兼容并明确标记为 `legacy_untrusted`。搜索证据授权不是文件、网络、记忆、Notebook、Room、Project、Shell 或操作系统权限授权，搜索层也不生成最终回答。

本阶段没有修改最终前端、具体 Room 或 TUI 外观，没有写入真实 Provider 凭据，也没有在测试中发送真实联网请求。MCP Runner、Media Provider、网页抓取和最终搜索交互继续后置。

## 2026-07-31 V42-BE-MCP-01-R1

后端版本升级为 `0.32.0`，最新 schema 为 `20260731_0036_v42_trusted_mcp_runner`。MCP 从“配置、工具缓存与客户端结果登记壳”升级为服务器所有的可信 Runner：stdio 与 Streamable HTTP 执行均经过本地凭据引用、Space 能力挂载、本轮启用、模型允许范围、用户执行确认和统一 `Capability Invocation`。

成功结果保存请求/响应 Hash、协议版本和执行时间，冻结成默认未授权的 `capability_context_result`。Context Builder 只接受同 Space、同 Turn、同模型、用户已授权且显式选择的 trusted invocation。旧客户端结果继续可作为历史兼容记录，但不会进入上下文；旧 SSE 配置可保留但不允许可信执行。最终前端、TUI 外观和具体 Room 未修改。

## V42-BE-MEDIA-01-R1

后端版本升级为 `0.33.0`，最新 schema 为 `20260731_0037_v42_trusted_media_provider`。Media 从“客户端结果登记与资产元数据壳”升级为服务器所有的可信 Provider Adapter：OCR、图片理解、图片生成、STT 和 TTS 执行均经过本地凭据引用、Space 能力挂载、本轮启用、模型允许范围、统一 `Capability Invocation`、请求/响应 Hash、结果冻结和显式上下文授权。二进制输入输出存储在 SQLite 之外，模型上下文只接收经过确认的文本结果与可审计元数据。旧客户端结果永久标记为 `legacy_untrusted`。

## V42-BE-SKILL-01-R1｜版本化 Skill 合同与逐能力复核

后端版本升级为 `0.34.0`，最新 schema 为 `20260801_0038_v42_skill_contracts`。新增版本化 Skill 定义、不可变版本、Space 显式挂载和冻结运行计划。Skill 只描述提示模板与工具编排，不成为权限主体；所有定义和挂载写入均进入 PERM-01 Pending Change。

运行准备要求目标 Skill 与 `skill_runtime` 在同一 Space 显式挂载并在本轮启用，同时逐项重新核对每个能力步骤的注册状态、挂载、本轮选择和模型允许范围。成功结果固定为 `contract_only`、`tool_execution_count=0`，不会调用任何步骤，也不会自动进入模型上下文。冻结合同只有用户显式 grant 且 Context Builder 明确选择同一结果后才可作为“流程合同而非工具输出”进入上下文。

本阶段没有最终前端、视觉、完整交互或 TUI 外观，没有具体 Room 或 AI 沙盒游戏 Room，也没有任意命令执行。Room 后端仅保留无继承的显式 Skill 挂载扩展接口。


## V42-BE-TUI-01-R1｜作用域绑定的 TUI Capability Manifest

后端版本升级为 `0.35.0`，数据库继续保持 `20260801_0038_v42_skill_contracts`。本阶段不制作 TUI 外观，而是在现有 CLI/TUI Runtime 上冻结 `v42-tui01-v1` 后端合同。Root Chat、Room 与 Project 使用同一 Runtime 时获得不同 profile；Room 与 Project 显式拒绝 Root 治理、其他 Room、全局 MCP/Skill、系统设置和外部路径。

用户提交给低层 CLI API 的字段不能伪造 TUI 合同、策略版本或 Hash。每次 Runtime start 前都会重新核验冻结合同、外层实际操作集合、`authority_grant=false`、命令关闭和直接写入关闭。正式文件修改继续只走 M34 Change Set、待确认和 Hash 校验回滚。

本阶段没有最终前端、视觉、完整交互、TUI 外观、具体 Room 或 AI 沙盒游戏 Room，也没有任意命令执行。

## V42-BE-GROK-01-R1｜Grok Build Runtime 来源与策略封印

不新增数据库迁移，后端版本为 `0.36.0`。Managed WSL Runtime 在进入 CLI readiness 前必须通过 `v42-grok01-v1`：Fork policy、SOURCE_REV、upstream baseline、stdio binary SHA256、动作白名单和危险能力关闭状态全部匹配。Readiness report 冻结 attestation SHA256；生产 Runtime 启动前重新读取 evidence，任何漂移 fail closed。

可依赖：只读 API 可查看合同和 attestation；evidence collector 不使用 shell、不继承 Provider Key，只返回白名单元数据和 Hash；explicit test sidecar 不会被标记为 Grok Build。

禁止假设：attestation 不是权限授权；不启用任意命令、直接写入、网络、最终 TUI、最终前端、完整交互、具体 Room 或 AI 沙盒游戏 Room。

## V42-BE-WORLD-01-R1｜版本化 Worldbook、作用域触发与 CTX 溯源

后端版本升级为 `0.37.0`，最新 schema 为 `20260801_0039_v42_worldbook_contracts`。新增 Room、Project、Object 三类 owner 的版本化 Worldbook；Root 不能成为 owner，也不向 Room 继承。正式创建、更新版本和启停全部通过 PERM-01 Pending Change。

触发采用确定性的 Unicode casefold 关键词子串规则，不使用模型判断或未实现的语义检索。Context Builder 只从持久化 conversation、Room 层级、同 Room Object 和真实 Project conversation link 推导可见 owner，并在不可变 CTX 中冻结 entry/version、命中词、priority、token budget、实际 token 数、内容 Hash 与截断状态。

本阶段不修改最终前端、视觉、完整交互或 TUI 外观，不实现具体 Room 或 AI 沙盒游戏 Room；Worldbook 不扩大外接模型的记忆、Notebook、文件、跨 Space、Shell 或网络权限。

## V42-BE-PROMPT-01-R1｜后端持有 System Protocol、版本化任务指导与 CTX Hash 绑定

不新增数据库迁移，后端版本为 `0.38.0`，数据库继续保持 `20260801_0039_v42_worldbook_contracts`。新增 `SystemProtocolService`，以 `v42-prompt01-v1` 生成后端持有的强制协议，并在 Context Builder 的 `system_identity` 项中冻结策略版本、协议 Hash、内容 Hash、持久化身份、同 Space/同 Turn 能力快照及可选 Prompt 版本。

可依赖：身份只来自持久化 Model Instance 绑定；没有 Turn 时能力解析 fail closed；有 Turn 时只读取同 Space、本轮启用且模型允许的 Capability Registry 快照，不创建 invocation；用户任务指导必须是不可变 Prompt 版本、显式标记 `system_task_guidance` 并满足精确 Space/身份/角色约束；Root Prompt 不向 Room 继承；历史 CTX 不因 Prompt 新版本或配置变化而重算。

禁止假设：System Protocol 或 Prompt 不授予身份、记忆、Notebook、文件、跨 Space、Shell、网络、Room、Project 或操作系统权限，也不能绕过 Permission Kernel、Pending Change、Hash 复核、审计或专用执行器。最终前端、视觉、完整交互、TUI 外观、具体 Room 与 AI 沙盒游戏 Room继续后置。



## V42-BE-SANDBOX-01-R1｜可信受限 Python Sandbox

后端版本 `0.39.0`，数据库保持 `20260801_0039_v42_worldbook_contracts`。新增 `v42-sandbox01-v1`、不可变执行计划、Runner 源码 Hash、Python audit hook、路径/网络/subprocess/环境/output 边界和诚实平台降级。Sandbox 不授予任何权限；可信结果仍需统一收据、显式 grant 与 Context Builder 选择。最终前端、TUI 外观和具体 Room 未实现。

## V42-TUI-FINAL-01-R2｜终端产品界面候选

在 `POST-CLI-E2E01` 验收里程碑和 `POST-CLI-FINAL01` 源码基线上新增本地受控 TUI。客户端仅使用
loopback HTTP API，自动建立可信本地会话但不暴露 Cookie，显示后端持有的 scope manifest、doctor、
readiness、Reflection preflight、Runtime events、Change Set、Turn 绑定、显式 trusted result grant/revoke 与恢复动作。

TUI 只接受结构化动作，不提供 raw shell；不直接访问 SQLite、WSL 或正式工作区。Patch 仍严格经过
Change Set、Pending Change、Hash 冲突检测、快照和回滚。无数据库迁移、无 WSL 源码修改，后端版本
暂保持 `0.39.0`。候选同时修复任务刷新错误覆盖用户已显式 `granted`/`revoked` 结果状态的问题，
不自动授权也不扩大 Context Builder 来源。正式 Windows 事务、回滚、保留重装和三层封板通过前，
本段仅为候选状态。


## V42-GUI-FINAL-01-R1｜图形产品界面候选

GUI 候选继承 `POST-TUI-FINAL01` 的受控 CLI/TUI 能力，不新增表和迁移，不修改 WSL。正式网页入口
仍为 `/`，但加入执行工作台、状态证明、事件流、Change Set 审查、Reflection 约束摘要、命令面板、
明暗外观和生产安全本机启动器。

前端始终是后端的薄客户端：身份和 Cookie 由本地会话中间件持有；scope、manifest、权限、
Pending Change、正式写入、结果授权和审计仍由后端控制。候选没有 raw Shell、直接 WSL、直接存储
访问或外部主机能力。

## V42-DIST-01-R1 candidate

- Parent baseline: `POST-GUI-FINAL01`.
- Adds installation, first-run, doctor, backup, offline restore and release build.
- No database migration and no WSL source modification.
- Release media excludes secrets and runtime data.
- Clean install uses an offline wheelhouse and never uses `py -3`.
- Formal Windows transaction, clean-account install acceptance and final seal
  remain required before this candidate becomes authoritative.
