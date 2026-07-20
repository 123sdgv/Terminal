# M00 错误码与审计事件命名规则

状态：冻结（Architecture Contract v1）

## 1. 错误码

### 格式

```text
PTA-<DOMAIN>-<NNNN>
```

- `PTA`：Private AI Terminal。
- `DOMAIN`：大写英文域名。
- `NNNN`：四位稳定编号；发布后不得复用到其他含义。

冻结域名：`IDENTITY`、`AUTHZ`、`SPACE`、`MESSAGE`、`CONTEXT`、`MEMORY`、`NOTEBOOK`、`REFERENCE`、`CHANGE`、`MODEL`、`SECRET`、`AUDIT`、`MIGRATION`、`VALIDATION`、`CONFLICT`、`INTERNAL`。

### 响应契约

```json
{
  "error": {
    "code": "PTA-AUTHZ-1001",
    "message": "当前角色无权读取该资源。",
    "request_id": "opaque-request-id",
    "details": {
      "resource_type": "private_notebook",
      "operation": "read"
    }
  }
}
```

- `message` 可面向用户，但不得包含密钥、原始 Prompt、Notebook 正文或内部堆栈。
- `details` 只包含安全的结构化字段。
- 内部异常通过 `request_id` 与日志关联。

### 预留核心错误码

| 错误码 | 含义 | 建议 HTTP |
|---|---|---:|
| `PTA-IDENTITY-1001` | System Identity Type/Core AI Binding 组合非法 | 422 |
| `PTA-IDENTITY-1002` | 尝试按模型名推断核心身份 | 400 |
| `PTA-AUTHZ-1001` | 角色无资源读取权 | 403 |
| `PTA-AUTHZ-1002` | 操作需要用户确认 | 409 |
| `PTA-AUTHZ-1003` | 红区操作被禁止 | 403 |
| `PTA-CONTEXT-1001` | Room/UI 绕过 Context Builder | 403 |
| `PTA-CONTEXT-1002` | Context Build Record 不完整 | 500 |
| `PTA-MEMORY-1001` | 未确认即激活正式记忆 | 409 |
| `PTA-NOTEBOOK-1001` | 跨 Core AI Notebook 读取 | 403 |
| `PTA-REFERENCE-1001` | 引用桥过期、主体或粒度不匹配 | 403 |
| `PTA-CHANGE-1001` | Pending Change 未批准 | 409 |
| `PTA-CHANGE-1002` | 幂等键冲突 | 409 |
| `PTA-MODEL-1001` | 模型实例未启用或已退休 | 409 |
| `PTA-SECRET-1001` | API Key 明文读取/回显被拒绝 | 403 |
| `PTA-AUDIT-1001` | 强制审计写入失败 | 503 |
| `PTA-CONFLICT-1001` | 乐观锁版本冲突 | 409 |

## 2. 审计事件

### 格式

```text
<domain>.<entity>.<action>.v<major>
```

每段使用小写 `snake_case`；版本后缀必填。事件名描述已发生事实，不使用含糊的 `update` 代替具体动作。

示例：

- `identity.core_binding.switched.v1`
- `model.instance.enabled.v1`
- `conversation.message_version.created.v1`
- `conversation.branch.created.v1`
- `context.build.completed.v1`
- `context.badge.viewed.v1`
- `memory.card.activated.v1`
- `notebook.page.archived.v1`
- `reference.bridge.resolved.v1`
- `change.pending.applied.v1`
- `permission.access.denied.v1`
- `secret.reference.rotated.v1`

### 最小事件字段

| 字段 | 要求 |
|---|---|
| `event_id` | 全局唯一 |
| `event_name` | 符合命名规则 |
| `occurred_at` | 带时区时间 |
| `request_id` | 关联一次请求 |
| `actor_type/actor_id` | 真实发起主体 |
| `model_instance_id` | 有模型参与时必填 |
| `space_id/object_id` | 有作用域时必填 |
| `target_type/target_id` | 被操作资源 |
| `risk_level` | `green/yellow/red` |
| `decision` | `allow/confirm/deny/not_applicable` |
| `result` | `success/failure/partial/denied` |
| `before/after` | 脱敏快照、索引或哈希 |
| `error_code` | 失败/拒绝时填写 |
| `metadata` | 结构化扩展，不得存密钥明文 |

### 总日志与空间日志

审计事件只写一次，空间日志是对同一事件按 `space_id` 的查询视图或索引，不复制成无法关联的第二份事实。无 Space 的系统事件仍进入总日志。

### 敏感信息规则

- API Key 只记录 `api_key_ref` 和末尾最多四位的不可逆展示信息；不得记录完整值。
- Context 日志默认 `redacted_snapshot`。
- 用户临时开启 `full_snapshot` 也不得包含 API Key、认证头或 Secret Store 内容。
- 审计写入失败时，高风险或正式写入操作必须失败关闭；不得“业务成功但无日志”。
