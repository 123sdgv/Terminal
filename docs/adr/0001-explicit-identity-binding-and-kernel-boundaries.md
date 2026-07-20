# ADR-0001：显式模型身份绑定与统一内核边界

- 状态：Accepted
- 日期：2026-06-25
- 决策者：项目所有者（由总纲约束）/ M00 文档冻结
- 影响范围：所有模型、房间、上下文、记忆、Notebook、权限、日志和后续模块

## 背景

同一 API URL/Key 可提供多个上游模型；同一上游模型也可承担核心聊天、房间助手或压缩工作。若按模型名、显示名或 Provider 推断身份，会导致核心主线串线、公共记忆和私人 Notebook 越权。

同时，上层房间若直接访问数据库或自行拼接上下文，会绕过权限、Pending Change、Context Build Record 和审计日志。

## 决策

1. 系统身份由 `ModelInstance.system_identity_type + core_ai_binding + runtime_role` 显式表达。
2. Core AI 槽位固定为 `gemini/gpt/claude/grok`。
3. `upstream_model_id`、`user_display_name`、`provider_name`、`api_base_url`、`api_key_ref` 均不得作为身份或权限判断依据。
4. 非 `core_ai` 实例的 `core_ai_binding` 必须为 `null`。
5. Core AI 主线和 Private Notebook 绑定到 `core_ai_binding`，允许同一身份切换底层实例而不改变主线。
6. Room External Model、Compression Worker、Tool Model 不得读取 Public Core Memory 或任何 Private Notebook。
7. 所有房间通过统一服务层访问 Space、Memory、Reference、Permission、Context Builder、Pending Change 和 Audit；UI/Room 不得直连受保护仓储。
8. 所有正式写入必须通过 Pending Change，所有模型调用必须产生不可变 Context Build Record 和审计事件。

## 结果

### 正面

- 同一上游模型可安全承担不同角色。
- 核心身份换模型不丢主线。
- 权限测试可基于稳定字段而非字符串猜测。
- 房间扩展不会复制或绕过内核规则。

### 代价

- Model Instance 配置、绑定切换和调用记录字段较多。
- 每次调用需经过统一服务链并写审计，增加实现复杂度。
- 后续数据库需增加唯一约束、事务和迁移支持。

## 被拒绝方案

1. **按模型名包含 Claude/GPT 等关键字自动绑定**：容易误授权，拒绝。
2. **每个房间自行维护模型和记忆规则**：规则分叉且无法审计，拒绝。
3. **外接模型临时读取公共记忆/Notebook，靠 Prompt 要求不泄露**：Prompt 不是安全边界，拒绝。
4. **直接覆盖消息或正式内容以简化存储**：破坏版本与审计，拒绝。

## 实施约束

- 后续模块必须引用 INV-046 至 INV-057，并覆盖越权负测。
- 数据库层至少约束：非 core_ai binding 为 null；每个 binding 最多一个默认实例；Notebook owner 为四类 Core AI。
- 权限服务默认拒绝未知身份或未知操作。
- 任何例外必须新增 ADR，不得静默修改本决定。
