# V42-CLI-FINAL-01｜CLI 最终产品边界与运维合同

## 1. 基线与状态

本实现只能建立在 `POST-REFLECT01` 之上。它不修改 WSL `grok-build` 或
`terminal_cli_engine` 源码，不新增数据库迁移，也不扩大结构化动作集合。

本文件描述的是 Windows 后端的 CLI 最终产品边界：doctor、启动/关闭生命周期、
重启后的 fail-closed 协调、恢复型错误，以及命令生成前的 approved-only Reflection
preflight。

## 2. Windows 启动入口

唯一 Windows 包装入口为根目录 `start_backend.ps1`。脚本为 ASCII-only，兼容
PowerShell 5.1，并只调用：

```text
.\.venv\Scripts\python.exe
```

不得使用 `py -3`。包装脚本接受三种模式：

```powershell
.\start_backend.ps1 -Mode doctor
.\start_backend.ps1 -Mode development
.\start_backend.ps1 -Mode production
```

- `doctor`：输出 JSON 诊断结果，不启动 Web 服务。
- `development`：允许 Uvicorn reload，仅用于开发。
- `production`：要求 `PTA_APP_ENV=production`，并要求静态 doctor 为 `ready`；不启用 reload。

启动器不执行数据库迁移、不修改正式工作区，也不自动启用 Sidecar。

## 3. Doctor 合同

静态诊断：

```text
GET /api/cli/doctor
```

可带只读查询参数 `workspace_root`，用于检查最新 readiness report 是否绑定当前工作区和
配置。静态 doctor 不运行 Sidecar probe，不创建 readiness report，不创建 session/run，
并固定返回：

```json
{
  "authority_grant": false,
  "formal_write_performed": false
}
```

有界主动诊断：

```text
POST /api/cli/doctor/check
```

它复用 readiness probe，但使用 `persist=false`，因此不会产生可用于生产激活的持久化
attestation。正式生产激活仍只接受：

```text
POST /api/cli/readiness/check
```

产生的新鲜、配置 Hash 绑定、工作区绑定并通过的持久化 readiness report。

Doctor 检查至少覆盖：

- 数据库是否存在且迁移为最新；
- Windows `.venv\Scripts\python.exe` 与包装脚本合同；
- production 与 real Sidecar 显式 opt-in；
- 需要 WSL 时的 distro、user、engine path；
- 封印的 Grok source revision 与 binary SHA256；
- durable active sessions 与 live runtime handles 是否精确一致；
- readiness 是否存在、新鲜、允许激活并匹配工作区和当前配置；
- approved-only Reflection preflight 是否启用。

总体状态为 `ready`、`degraded` 或 `blocked`。Doctor 结果永远不是权限、文件访问、
网络访问、Pending Change 批准或 Sidecar 激活授权。

## 4. 启动与关闭生命周期

FastAPI lifespan 在启动时运行 `CliStartupReconciliationService`。只有数据库存在且为最新
迁移时才执行协调。

进程内 Runtime handle 不能跨后端重启恢复。因此，启动协调只处理数据库中仍显示 active，
但当前进程 registry 没有对应 live handle 的记录：

- session 标记为 `failed`；
- 依赖该 session 的 transient run 标记为 `failed`；
- 依赖该 session/run 的 transient orchestrator task 标记为 `failed`；
- 写入 `PTA-CLI-RECOVERY-1001` 和恢复 metadata；
- completed、cancelled、already failed 记录保持不变；
- Change Set 和 Pending Change 保持不变；
- 不自动应用任何变更。

协调是幂等的，并分页处理超过 500 条的记录。

关闭时调用 `GLOBAL_CLI_RUNTIME_REGISTRY.shutdown_all()`。Registry 会先摘除 handle，再逐个
调用 Runtime 已有的 shutdown 合同；一个 Runtime 的关闭失败不会阻止其他 Runtime 的清理。

## 5. 用户恢复型错误

`AppError` 支持可选 `recovery` 对象。所有公开字符串继续经过脱敏。恢复对象可包含：

```json
{
  "recoverable": true,
  "retry_allowed": false,
  "recommended_action": "...",
  "doctor_check": "...",
  "next_endpoint": "...",
  "next_method": "GET",
  "authority_grant": false
}
```

本阶段为以下场景提供稳定恢复指引：

- 后端重启后 live Runtime handle 丢失；
- session 已结束或失败；
- real Sidecar 未显式启用；
- production Sidecar 未显式启用；
- readiness 缺失、过期、blocked 或配置/launch-plan 漂移；
- Grok source/binary attestation 漂移；
- WSL/Sidecar launch bridge 失败。

恢复提示不会自动修改配置、重试危险动作、批准 Pending Change 或授予权限。

## 6. Reflection preflight

CLI Orchestrator 在创建 session 和结构化 Runtime envelope 之前调用
`CliReflectionPreflightService`。

输入只使用服务器解析或验证后的值：

- resolved Space 与可选 Project；
- `tool_name=terminal_cli_engine`；
- 结构化 action；
- 已验证的 task summary；
- 规范化相对路径；
- 仅来自可信配置的 device/OS/shell 字段。

匹配继续由 POST-REFLECT01 的 `ReflectionService.match()` 完成：只使用 approved lesson，
采用确定性 literal/regex exact matching。candidate 和 retired lesson 不进入 preflight。

Task metadata 只保存 lesson ID、数量、合同标识和约束 envelope SHA256；不保存 evidence，
不把 Reflection 正文发送到 WSL Runtime。Preflight 固定声明：

```text
permission_grant=false
content_forwarded_to_runtime=false
```

Reflection 不得扩大 Capability Manifest、动作 allowlist 或 Permission Kernel 决策，也不得
自动批准或应用 patch。

## 7. 保持不变的安全边界

- WSL Engine 仍只接受既有结构化动作；不新增任意 Shell。
- Sidecar 不直接修改正式工作区。
- Patch proposal 继续进入 Change Set、逐文件审查和 Pending Change。
- CLI 结果仍需用户显式 grant，才能被 Context Builder 在后续轮次选择。
- 本阶段无数据库迁移，无 WSL 源码修改，无自动生产激活。

## 8. 正式落地条件

隔离候选代码不能手工复制进正式根目录。正式落地必须使用自包含事务，并完成：

```text
precheck -> install -> full verify -> specialty smoke
-> real rollback -> rollback verification -> retained reinstall
-> final verify/smoke -> three-layer POST-CLI-FINAL01 seal
```
