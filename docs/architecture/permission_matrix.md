# M00 角色 × 资源 × 操作权限矩阵

状态：冻结（Architecture Contract v1）

## 1. 判定符号

- **A**：允许。仍须按“日志”列记录。
- **C**：必须产生 Pending Change 或一次显式授权，用户确认后才允许。
- **D**：拒绝。用户不能通过普通确认把红区变成允许；只能由未来架构变更 ADR 修改规则。
- **N/A**：该角色不具备该操作语义。

规范化决策名为 `allow/confirm/deny`，分别对应 A/C/D。

所有决策同时受 Space/Object 作用域约束。较宽的记忆模式不能覆盖本矩阵的拒绝项。

## 2. 角色定义

| 角色 | 判定依据 |
|---|---|
| User Owner | 本地系统所有者的显式操作 |
| Current Core AI | `system_identity_type=core_ai` 且显式 `core_ai_binding` 与当前主线一致 |
| Other Core AI | Core AI，但绑定槽位与目标主线/Notebook 不一致 |
| Room External Model | `system_identity_type=room_external_model` |
| Compression Worker | `system_identity_type=compression_worker` |
| Tool Model | `system_identity_type=tool_model` |
| Room Runtime | 受内核约束的应用服务，不是模型 |
| Terminal Shell | UI 客户端；只能调用服务接口 |

## 3. 读取矩阵

| 资源 | User | Current Core AI | Other Core AI | Room External | Compression | Tool Model | Room Runtime/UI | 日志要求 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| 当前用户输入 | A | A | A（仅其会话） | A（当前房间/本轮） | A（仅任务输入） | A（仅任务输入） | A（经服务） | 模型调用记 context_build；敏感查看记 access |
| 当前主线原始消息 | A | A | D | A（仅本房间授权最近 N 条） | A（仅被提交的压缩输入） | A（仅工具输入） | A（经 ConversationService） | context/message access |
| 其他 Core AI 原始聊天 | A | D | D | D | D | D | D | 拒绝也记 permission 事件 |
| 当前 Space 基础资料 | A | A | A（进入该 Space 且授权） | A（房间授权） | A（任务所需最小集） | A（工具授权） | A（经 SpaceService） | context_build + space access |
| 当前 Object 基础资料 | A | A | A（授权） | A（对象授权） | A（任务所需最小集） | A（工具授权） | A（经服务） | context_build + object access |
| 当前 Space Memory 标题/摘要 | A | A | A（授权） | C | D（除非作为明确任务输入的脱敏片段） | C | A（经 MemoryService） | memory_access + permission |
| 当前 Space Memory 全文 | A | C（用户选择或展开确认） | C | C | D | C | A（经服务且显示目的） | memory_expand/access |
| 当前 Object Memory 标题/摘要 | A | A | A（授权） | C | D（除非明确任务输入） | C | A（经服务） | memory_access + permission |
| 当前 Object Memory 全文 | A | C | C | C | D | C | A（经服务） | memory_expand/access |
| Public Core Long-term Memory | A | A | A | D | D | D | 仅 MemoryService | public_memory_retrieval / denied |
| 自己的 Private Notebook | A（主动查看） | A | D | D | D | D | 仅 NotebookService | private_notebook_access |
| 其他 Core AI Private Notebook | A（主动查看并审计） | D | D | D | D | D | 仅 NotebookService | access/denied |
| Reference Bridge 内容 | A | C/ A（已激活且主体匹配） | C/A | C/A（必须显式列入 allowed_external_model_ids） | D（除非桥输出被作为脱敏任务输入） | C/A | 仅 ReferenceBridgeService | reference.resolve + context_build |
| Context Build Record | A | A（仅自身回复的可展示视图） | D | A（仅自身调用的可展示视图） | A（仅自身调用摘要） | A（仅自身调用摘要） | A（经 Context API） | context_badge.view |
| 总日志 | A | D | D | D | D | D | 仅 AuditService | audit.query |
| 空间日志 | A | D（可由用户展示相关事件） | D | D | D | D | 仅 AuditService | audit.query |
| API Key 明文 | D（仅可重设，不回显） | D | D | D | D | D | D | secret.access_denied |

## 4. 写入、导出与高风险操作矩阵

| 操作/目标 | User | Current Core AI | Other Core AI | Room External | Compression | Tool Model | Room Runtime/UI | 日志要求 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| 创建候选 Memory Card | A | A | A | A（仅本房间候选） | A（强制 candidate） | A（任务范围） | 经 MemoryService | memory.candidate.created |
| 激活/更新长期 Memory | A（确认） | C | C | D | D | D | 仅 PendingChange -> MemoryService | change + memory write |
| 写入 Notebook 普通装修 | A（用户直接操作即明确确认） | C（仅自己的） | D | D | D | D | PendingChange -> NotebookService | change + notebook.decoration.updated |
| 写入 Notebook 重要长期判断 | A（确认） | C（仅自己的） | D | D | D | D | PendingChange | change + notebook update |
| 删除/归档重要 Notebook 页 | A（确认） | C | D | D | D | D | PendingChange | change + notebook archive |
| 外接产物导出给 Core AI | A（确认） | C | C | C（只能提议第三人称摘要） | D | C | PendingChange/ExportService | memory_export + permission |
| 创建 one-turn/session 引用桥 | A（显式选择即确认） | C | C | C | D | C | ReferenceBridgeService | reference.created/activated |
| 创建持久引用桥 | A（确认） | C | C | C | D | C | PendingChange -> ReferenceBridgeService | change + reference |
| 引用桥回写 | A（确认） | C（suggest_only） | C | D | D | D | PendingChange | reference.writeback |
| 编辑消息 | A | N/A | N/A | N/A | N/A | N/A | ConversationService | message.version.created + edit |
| AI 重答/创建分支 | A | A（被请求后） | A（被请求后） | A（房间授权） | D（不可最终回答） | D（除非工具流程） | ConversationService + ContextBuilder | branch + context + invocation |
| 应用 HTML/文档/计划修改 | A（确认） | C | C | C | D | C | PendingChange -> 领域服务 | mutation + change |
| 修改 Prompt/API/权限配置 | A（确认） | C（仅建议） | C（仅建议） | D | D | D | PendingChange -> 管理服务 | config + permission |
| 对外发送/付款/登录/删除重要文件 | 仅用户直接执行或未来专门高风险流程 | D | D | D | D | D | D | denied/security event |
| 直接写数据库 | D | D | D | D | D | D | D；仅仓储层可执行 | architecture_violation |

## 5. “何时确认、何时日志”判定

1. 读取当前房间公开基础资料属于 A；读取外接模型的房间/Object 记忆、全文或跨空间内容属于 C。
2. 任何由模型或工具提出的正式写入（包括持久 Notebook 装修）、持久授权、跨层导出、Prompt/API/权限修改属于 C；用户直接手工编辑本身视为明确确认，但仍须写日志。
3. 外接模型读取 Public Core Memory、任意 Private Notebook、其他模型原始聊天永远 D。
4. Compression Worker 决定权限、风险、正式写入、记忆晋级或最终回答永远 D。
5. 允许、确认、拒绝三种结果都必须可审计；模型调用还必须产生 Context Build Record。
6. 有 Space 作用域的重要操作必须能同时从总日志和空间日志检索。


## M15｜房间级外接 API 与作用域隔离

已新增 external_api_configs、external_model_outputs、模型实例 allowed_object_ids、房间/对象级外接模型作用域校验、外接模型输出隔离与第三人称摘要候选导出。外接模型仍不得读取 public_core_memory 或任何核心 AI 私人 Notebook，且不得因上游模型名称继承核心 AI 权限。
