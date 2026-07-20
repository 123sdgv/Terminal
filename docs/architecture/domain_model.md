# M00 领域模型与服务边界

状态：冻结（Architecture Contract v1）

## 1. 领域关系草图

```mermaid
erDiagram
    CORE_AI_IDENTITY ||--o| MODEL_INSTANCE : current_implementation
    CORE_AI_IDENTITY ||--|| PRIVATE_NOTEBOOK : owns
    MODEL_INSTANCE }o--o| SPACE : owner_scope
    SPACE ||--o{ SPACE : parent_of
    SPACE ||--o{ OBJECT : contains
    SPACE ||--o{ CONVERSATION : hosts
    CONVERSATION ||--o{ CONVERSATION_BRANCH : has
    CONVERSATION_BRANCH ||--o{ MESSAGE : contains
    MESSAGE ||--o{ MESSAGE_VERSION : versions
    SPACE ||--o{ MEMORY_CARD : scopes
    OBJECT ||--o{ MEMORY_CARD : scopes
    PRIVATE_NOTEBOOK ||--o{ NOTEBOOK_PAGE : contains
    NOTEBOOK_PAGE ||--o{ NOTEBOOK_BLOCK : contains
    SPACE ||--o{ REFERENCE_BRIDGE : source_or_target
    MESSAGE ||--o| CONTEXT_BUILD_RECORD : generated_with
    PENDING_CHANGE }o--|| SPACE : targets_scope
    PENDING_CHANGE }o--o| OBJECT : targets_object
    AUDIT_EVENT }o--o| SPACE : scope
    AUDIT_EVENT }o--o| MESSAGE : relates_to
```

该图是实体关系契约，不是本模块的数据库建表声明。

## 2. 核心聚合

### Identity Aggregate

- `CoreAIIdentity`：四个长期身份槽位。
- `ModelInstance`：可调用实例及显式身份绑定。
- `ApiKeyRef`：密钥引用；业务实体不得保存密钥明文。
- 关键约束：只有启用、显式绑定且通过权限检查的实例可承担 `main_chat`。

### Space Aggregate

- `Space`：树节点与默认策略。
- `Object`：空间内隔离对象。
- 关键约束：所有对象资源必须带 `space_id`，对象级访问还必须校验 `object_id`。

### Conversation Aggregate

- `Conversation`、`ConversationBranch`、`Message`、`MessageVersion`。
- 关键约束：版本不可变；当前版本通过指针选择；重答、编辑后重答和截断创建分支，不删除旧路径。

### Memory Aggregate

- `MemoryCard`：局部与公共核心长期记忆外壳。
- `PublicMemoryChunk/Embedding`：后续向量检索实现位。
- 关键约束：`candidate -> active` 必须经过确认；外接模型和 Compression Worker 不得读取公共核心长期记忆。

### Private Notebook Aggregate

- `PrivateNotebook`、`NotebookDatabase`、`NotebookPage`、`NotebookBlock`、`NotebookDecoration`。
- 关键约束：Notebook 所有者由 `core_ai_type` 固定；不得通过模型名称推断；跨 Core AI 直接读取永远拒绝。任何模型提出的持久页面、块或装修修改均先进入 Pending Change；用户直接编辑视为明确确认并仍需审计。

### Reference Aggregate

- `ReferenceBridge`：来源、目标、方向、粒度、授权主体、生命周期和回写策略。
- 关键约束：默认 `auto_update=false`、`writeback_policy=suggest_only`；读取实际内容时再次鉴权并写日志。

### Context Aggregate

- `ContextBuildRecord`：一次请求的不可变事实快照。
- 必须记录：模型实例身份五元组、Space/Object、发送与未发送消息版本、各记忆层、Notebook、引用桥、压缩层、截断、token、请求关联 ID。

### Change Aggregate

- `PendingChange`：正式写入建议、确认与应用状态。
- 关键约束：批准前不得修改正式目标；应用必须幂等；失败不得把状态伪装为 applied。

### Audit Aggregate

- `AuditEvent`：总日志和空间日志的统一事件。
- 关键约束：重要操作至少产生总日志；有 Space 作用域时同时可在空间日志查询；日志不得包含 API Key 明文。

## 3. 服务边界

| 服务 | 唯一职责 | 可以调用 | 不得做 |
|---|---|---|---|
| `IdentityRegistryService` | 校验模型实例、显式绑定、启停与槽位切换 | SecretReference、Audit、PendingChange | 根据模型名自动授予身份 |
| `PermissionService` | 对 actor/resource/operation 作 allow/confirm/deny 决策 | Identity、Space、Reference | 读取或修改业务正文 |
| `SpaceService` | 管理空间树和对象归属 | Permission、Audit、PendingChange | 直接调用模型 |
| `ConversationService` | 消息、版本、分支和截断 | Permission、Audit | 覆盖旧版本或删旧分支 |
| `MemoryService` | 局部记忆与公共核心记忆候选/检索 | Permission、PendingChange、Audit | 绕过确认激活长期记忆 |
| `NotebookService` | 私人 Notebook 页面/块/装饰 | Permission、PendingChange、Audit | 跨核心读取或给外接模型直读 |
| `ReferenceBridgeService` | 建立、确认、解析、撤销引用桥 | Permission、PendingChange、Audit | 合并源/目标记忆或自动回写 |
| `ContextBuilderService` | 统一拼装并冻结上下文记录 | 以上只读接口、Audit | 由 Room/UI 直接注入未审计数据 |
| `PendingChangeService` | 创建、确认、拒绝、幂等应用正式变更 | 对应领域服务、Audit | 自己决定用户是否确认 |
| `AuditService` | 写入和查询总日志/空间日志 | SecretRedactor | 吞掉失败事件或记录密钥明文 |
| `SecretReferenceService` | 保存和解析密钥引用 | 安全存储适配器、Audit | 向前端或日志返回真实密钥 |
| `ModelInvocationGateway` | 后续统一调用上游模型 | ContextBuilder、Identity、Audit | 自行扩权、直读数据库记忆层 |

## 4. 强制调用链

### 模型请求

```text
Room/UI
  -> Application Service
  -> IdentityRegistryService
  -> PermissionService
  -> ContextBuilderService
  -> ModelInvocationGateway（后续模块）
  -> ContextBuildRecord + AuditEvent
```

任何 Room 或 UI 直接查询记忆/Notebook/密钥并拼装提示词都属于架构违规。

### 正式写入

```text
actor 生成建议
  -> PendingChangeService.create
  -> PermissionService 判定风险
  -> 用户确认/拒绝
  -> PendingChangeService.apply（幂等）
  -> 领域服务执行
  -> 总日志 + 空间日志
```

## 5. 建议实体最小字段契约

以下仅冻结跨模块字段语义，不创建业务表：

- 所有实体：稳定 `id`、`created_at`、`updated_at`（不可变实体可无 updated_at）。
- 所有作用域资源：`space_id`；对象资源另有 `object_id`。
- 所有模型调用：`model_instance_id`、`upstream_model_id`、`user_display_name`、`system_identity_type`、`core_ai_binding`、`runtime_role`。
- 所有正式变更：`risk_level`、`requires_confirmation`、`status`、`idempotency_key`、`confirmed_by`、`confirmed_at`。
- 所有审计：`event_name`、`actor_type/id`、`target_type/id`、`request_id`、`result`、`scope_space_id`、脱敏后的 before/after 或索引。

## 6. 数据库与迁移边界

M00 不创建业务表、不修改初始化 SQL、不生成数据库迁移。后续任何实体落库必须：

1. 使用有序、可重复执行的迁移；
2. 声明升级、回滚或不可逆原因与降级方案；
3. 保留 `schema_migrations` 历史；
4. 先实现服务层约束，再开放 UI；
5. 用数据库约束补强关键不变量，而不是只依赖前端。


## M15｜房间级外接 API 与作用域隔离

已新增 external_api_configs、external_model_outputs、模型实例 allowed_object_ids、房间/对象级外接模型作用域校验、外接模型输出隔离与第三人称摘要候选导出。外接模型仍不得读取 public_core_memory 或任何核心 AI 私人 Notebook，且不得因上游模型名称继承核心 AI 权限。
