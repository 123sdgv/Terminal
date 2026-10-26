# 私人 AI 终端 CLI 协议草案

> 协议版本：`pta.cli.v1`
> 阶段：Phase 2（协议探针与 Fake Runtime）
> 约束：本阶段不启动真实 Grok Sidecar、不改前端、不写正式工作区、不接触数据库或私人记忆。

## 1. 目标

CLI 是私人 AI 终端后端下属的代码工程运行时，不是 Room、第五个 Core AI 或新的记忆主体。

主后端拥有最终控制权：

- 选择工作区；
- 构建并裁剪上下文；
- 对每次工具请求作 `allow_once / confirm / deny` 决策；
- 执行超时与取消；
- 保存审计事件；
- 接收统一 Diff；
- 生成 Change Set；
- 经用户确认后，才允许后续模块把变更应用到正式目标。

Sidecar 不获得 `.env`、数据库、Secure Store、私人 Notebook、长期记忆或工作区外路径。

## 2. 分层

```text
前端
  ↓
私人 AI 终端 API / Orchestrator
  ↓
Permission Kernel + Audit + Change Set
  ↓
CliRuntime 抽象
  ├─ FakeCliRuntime（Phase 2）
  └─ Grok ACP Sidecar Adapter（后续阶段）
```

`FakeCliRuntime` 只验证契约，不读取文件、不写文件、不启动进程。

## 3. 运行请求

`CliRunRequest`：

| 字段 | 说明 |
|---|---|
| `task` | 后端提供的受控任务文本 |
| `workspace_root` | 后端选定的唯一绝对工作区根目录 |
| `mode` | `read_only / propose_change / long_running` |
| `proposed_relative_path` | Fake Runtime 用于生成演示 Diff 的工作区内相对路径 |
| `metadata` | 不含凭据的结构化附加信息 |

路径规则：

- `workspace_root` 必须为绝对路径；
- 目标路径必须为工作区内相对路径；
- 拒绝绝对路径与 `..` 逃逸；
- `.env`、`.git`、`.venv`、`auth.json`、`data`、`secure_store` 与数据库路径默认拒绝。

## 4. 运行状态机

```text
created
  → running
  → completed
  → cancelled
  → failed

running
  → awaiting_confirmation
  → running/completed
  → cancelled
```

终止原因：

- `end_turn`
- `cancelled`
- `permission_denied`
- `error`

取消必须幂等。已完成、已取消或已失败的运行再次取消，不产生第二个 `run.cancelled` 事件。

## 5. 权限协议

每次工具能力使用前，Runtime 必须提交 `CliPermissionRequest`：

- `resource_type`
- `operation`
- `workspace_root`
- `relative_path`
- `reason`
- `metadata`

决策仅允许：

- `allow_once`：只对当前请求生效；
- `confirm`：等待用户明确确认；
- `deny`：立即阻断。

第一版不提供“永远允许”。真实 Sidecar 不使用 `--always-approve`。

Fake 规则：

- `workspace.read` → `allow_once`
- `workspace.write` / `command.execute` → `confirm`
- 受保护路径 → `deny`

## 6. 结构化事件

所有事件包含：

```json
{
  "protocol_version": "pta.cli.v1",
  "run_id": "...",
  "sequence": 1,
  "event_type": "run.started",
  "payload": {}
}
```

`sequence` 在单个 Run 内从 1 开始严格递增。

Phase 2 事件类型：

- `capability.snapshot`
- `run.started`
- `permission.requested`
- `permission.awaiting_user`
- `permission.resolved`
- `agent.thought.delta`
- `agent.message.delta`
- `change_set.proposed`
- `run.completed`
- `run.cancelled`
- `run.failed`

## 7. ACP 映射

后续真实 Grok Adapter 使用阶段 1 已验证的：

```text
initialize
→ authenticate(cached_token)
→ session/new
→ session/prompt
```

建议映射：

| Grok ACP | 私人 AI 终端事件 |
|---|---|
| `available_commands_update` | `capability.snapshot` |
| `user_message_chunk` | 后端输入确认，不直接作为最终回复 |
| `agent_thought_chunk` | `agent.thought.delta` |
| `tool_call` | `permission.requested` 或工具调用开始事件 |
| `tool_call_update` | 工具调用状态更新 |
| `agent_message_chunk` | `agent.message.delta` |
| `session/cancel` | 后端取消命令 |
| `stopReason=cancelled` | `run.cancelled` |
| 正常 stop reason | `run.completed` |

未经主后端许可，ACP 工具请求不得继续。

## 8. Change Set

Phase 2 的 Fake Runtime 只生成统一 Diff：

- 不写入工作区；
- 不修改正式目标；
- `status=proposed`；
- 包含每个文件的相对路径、操作类型、前后 SHA256 与统一 Diff；
- 标记 `requires_backend_review=true`；
- 标记 `applied_to_workspace=false`。

后续阶段将 Change Set 持久化，并通过 `PendingChangeService` 进入正式应用流程。

## 9. 错误与审计

Phase 2 使用的首个错误码：

- `PTA-CLI-PERMISSION-0403`：权限内核拒绝 CLI 操作。

真实接入时至少记录：

- Run 创建、完成、取消与失败；
- Permission 请求与决策；
- Sidecar 启动、退出、超时与残留进程；
- Change Set 创建、确认、拒绝与应用；
- 脱敏后的命令、路径和工具元数据。

不得记录 Token、`auth.json` 内容、`.env` 内容或数据库正文。

## 10. Phase 2 验收

必须通过：

1. 只读运行完成且无 Change Set；
2. 写入运行先停在 `awaiting_confirmation`；
3. 明确确认后只生成 Diff，不写文件；
4. 取消返回 `stop_reason=cancelled`；
5. 取消幂等；
6. 受保护路径在确认前被拒绝；
7. 事件协议版本固定、序号单调；
8. Probe 明确报告没有启动真实进程、没有触碰工作区文件。

## 11. 本阶段明确未实现

- 真实 Grok ACP 进程适配；
- SQLite CLI Run/Event/Change Set 持久化；
- SSE/WebSocket 前端事件推送；
- 正式 Change Set 应用；
- 主聊天自动路由到 CLI；
- 前端 CLI 面板。

这些工作需在 Fake Runtime 契约稳定后继续。
