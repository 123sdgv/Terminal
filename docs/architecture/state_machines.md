# M00 核心状态机

状态：冻结（Architecture Contract v1）

所有状态迁移必须由服务层执行，并产生符合命名规则的审计事件。历史状态不得物理删除。

## 1. Message Version 状态机

```text
created -> current
current --edit--> superseded + new(current)
current --soft-delete request--> superseded + tombstone(current)
```

约束：

- 每次编辑创建新的不可变 `message_version`；不得更新旧版本内容。
- `message.current_version_id` 只改变指针。
- AI 消息被用户编辑时，新版本必须标记 `user_edited_assistant_message=true`。
- 上下文构建记录必须保存实际发送的版本 ID 与未发送版本 ID。
- 事件：`conversation.message_version.created.v1`、`conversation.message.current_changed.v1`。

## 2. Conversation Branch 状态机

```text
active --regenerate/edit-and-reply/fork/truncate--> active(original) + active(new branch)
active --archive--> archived
archived --restore by user--> active
```

约束：

- 分叉不关闭、不覆盖原分支。
- 新分支保存 `parent_branch_id`、`fork_message_id`、`fork_message_version_id`、`fork_reason`。
- “从这里开启新对话”创建新 Conversation 或 Branch，截断前记录仍保留。
- 事件：`conversation.branch.created.v1`、`conversation.branch.archived.v1`。

## 3. Memory Card 状态机

```text
candidate --user confirms pending change--> active
candidate --reject--> archived
active --superseded/obsolete--> deprecated
active --archive confirmed--> archived
active --conflict detected--> conflicted
conflicted --resolution confirmed--> active | deprecated | archived
```

约束：

- 模型输出 `active` 必须被后端归一为 `candidate`。
- `candidate -> active`、重要更新、删除/归档、跨层晋级都必须经过 Pending Change。
- Public Core Memory 仅允许 Core AI 检索。
- 事件：`memory.card.candidate_created.v1`、`memory.card.activated.v1`、`memory.card.archived.v1`。

## 4. Pending Change 状态机

```text
proposed -> awaiting_confirmation
awaiting_confirmation -> approved | rejected | expired | superseded
approved -> applying
applying -> applied | failed
failed -> applying (same idempotency key, safe retry) | rejected
```

约束：

- `approved` 必须记录真实用户确认者和时间。
- `applying` 前再次鉴权，防止授权过期或目标变化。
- `applied` 必须记录目标版本/校验和；重复调用不得重复写入。
- `failed` 保留错误和部分执行信息；不得静默标记成功。
- 事件：`change.pending.proposed.v1`、`change.pending.approved.v1`、`change.pending.applied.v1`、`change.pending.failed.v1`。

## 5. Reference Bridge 生命周期

```text
draft -> awaiting_confirmation -> active
active -> expired | revoked | superseded
```

激活后按生命周期再细分：`one_turn`、`session`、`persistent`。

约束：

- 用户在当前回合明确勾选内容可视为 one-turn bridge 的确认。
- `active` 只对列出的主体、方向、粒度与目标有效。
- 默认 `auto_update=false`、`writeback_policy=suggest_only`。
- 解析时必须重新校验过期时间、主体、Space/Object 作用域和模型实例。
- 回写必须新建 Pending Change，不能沿用读取授权。
- 事件：`reference.bridge.activated.v1`、`reference.bridge.resolved.v1`、`reference.bridge.revoked.v1`。

## 6. Model Instance 启停状态机

```text
draft -> disabled
 disabled --validated + user enable--> enabled
 enabled --user disable/health quarantine--> disabled
 disabled --retire--> retired
 enabled --retire after unbind--> retired
```

约束：

- `enabled` 不等于有核心身份；仍需显式 System Identity Type 和 Core AI Binding。
- 未配置可用 Secret Reference 的远程实例不得启用。
- 被当前 Core AI 槽位使用的实例退休前必须先完成绑定切换或禁用槽位。
- 启停不得修改上游模型 ID 的历史调用记录。
- 事件：`model.instance.enabled.v1`、`model.instance.disabled.v1`、`model.instance.retired.v1`。

## 7. Core AI Binding 切换状态机

```text
active(instance A, binding X)
  -> proposed(instance B, binding X)
  -> awaiting_confirmation
  -> switching (transaction)
  -> active(instance B, binding X) + superseded(instance A as default)
  | failed (A remains active)
```

前置条件：

- B 为 `enabled`；
- B 的 `system_identity_type=core_ai`；
- B 的 `core_ai_binding=X`；
- B 的 Runtime Role 允许 `main_chat`；
- 切换由用户显式确认；
- 同一 binding 最多一个当前默认实例。

不变量：主线、Notebook 和公共记忆授权绑定到 X，不绑定到 A/B 的上游名称。失败必须回滚到 A，不能出现无默认或双默认的中间状态。

事件：`identity.core_binding.switch_requested.v1`、`identity.core_binding.switched.v1`、`identity.core_binding.switch_failed.v1`。

## 8. 状态机并发与审计通则

- 迁移使用乐观锁版本或等价并发控制。
- 所有修改命令带 `request_id`；可重试命令带 `idempotency_key`。
- 每个事件记录 before/after 状态，但先脱敏。
- UI 只发送意图，不可直接写状态字段。


## M15｜房间级外接 API 与作用域隔离

已新增 external_api_configs、external_model_outputs、模型实例 allowed_object_ids、房间/对象级外接模型作用域校验、外接模型输出隔离与第三人称摘要候选导出。外接模型仍不得读取 public_core_memory 或任何核心 AI 私人 Notebook，且不得因上游模型名称继承核心 AI 权限。
