# V42-CLI-FINAL-01-R2｜正式事务候选交接

## 1. 权威基线

- 唯一输入基线：`POST-REFLECT01`。
- 正式保留事务：`20260802_084055_49aa25c61c64`，状态 `installed`。
- 基线 managed source：447 files。
- 基线 managed SHA256：`498fa966aec6b1f1e98a9e79dde4067059def16042c90df57bf58dddb443510c`。
- 本交接描述从 POST-REFLECT01 安装 CLI-FINAL-01 的 R2 正式事务候选。只有事务状态为 installed 且三层封板通过后，POST-CLI-FINAL01 才成为权威基线。

## 2. 完成项

- 新增产品级 CLI doctor 的静态与有界主动诊断 API。
- 新增 Windows `development`、`production`、`doctor` 启动模式；生产模式不使用 reload。
- FastAPI lifespan 接入启动协调和全 Runtime 关闭清理。
- 后端重启后，对失去 live handle 的 active session、相关 transient run/task 执行 fail-closed、幂等协调。
- `AppError` 增加可选、脱敏的恢复对象；CLI 高频故障提供稳定恢复动作。
- CLI Orchestrator 在创建 session 前接入 approved-only、deterministic Reflection preflight。
- Reflection metadata 不保存 evidence，不向 WSL Runtime 发送匹配正文，不授予权限。
- 启动协调支持分页，不受 repository 单页 500 条限制。

## 3. 保持不变

- 无数据库迁移；数据库版本保持 POST-REFLECT01 状态。
- 后端版本暂保持 `0.39.0`。
- 不修改 `grok-build` 或 `terminal_cli_engine`。
- 不新增 arbitrary shell、网络、直接模型调用或正式工作区直接写入能力。
- Capability Manifest、Permission Kernel、Change Set、Pending Change 和结果上下文 grant 边界保持不变。
- Reflection 生命周期仍为 `candidate -> approved -> retired`，批准与退役继续走 Pending Change。

## 4. 新增文件

- `src/private_ai_terminal/cli/launcher.py`
- `src/private_ai_terminal/services/cli_doctor_service.py`
- `src/private_ai_terminal/services/cli_reflection_preflight_service.py`
- `src/private_ai_terminal/services/cli_startup_reconciliation_service.py`
- `tests/test_v42_cli_final01.py`
- `docs/cli/V42_CLI_FINAL01_OPERATIONS.md`
- `docs/session_handoffs/V42_CLI_FINAL01_R1.md`

## 5. 修改文件

- `.env.example`
- `start_backend.ps1`
- `docs/module_registry.md`
- `src/private_ai_terminal/api/app.py`
- `src/private_ai_terminal/api/cli_runtime.py`
- `src/private_ai_terminal/api/config.py`
- `src/private_ai_terminal/api/errors.py`
- `src/private_ai_terminal/cli/runtime_registry.py`
- `src/private_ai_terminal/domain/errors.py`
- `src/private_ai_terminal/repositories/cli_repository.py`
- `src/private_ai_terminal/services/cli_orchestrator_service.py`
- `src/private_ai_terminal/services/cli_run_service.py`
- `src/private_ai_terminal/services/cli_runtime_readiness_service.py`

## 6. 新接口

```text
GET  /api/cli/doctor
POST /api/cli/doctor/check
```

`/doctor/check` 使用非持久化 readiness probe；它不是激活 attestation。正式持久化 gate 仍为：

```text
POST /api/cli/readiness/check
```

## 7. 恢复与协调合同

稳定恢复码：

```text
PTA-CLI-RECOVERY-1001
```

协调只处理 active durable session 与 live registry handle 不一致的记录。它不恢复旧进程，
而是失败关闭并要求创建新 session；Change Set/Pending Change 不被自动应用或删除。

## 8. Reflection 接线合同

执行顺序：

```text
validate action/task
-> resolve trusted scope/workspace
-> approved-only Reflection match
-> store IDs/count/envelope hash only
-> build capability manifest and permission boundary
-> create structured CLI session/run
```

candidate/retired lesson 不参与；Reflection 不改变 action，不扩大 manifest，不授予权限。

## 9. 候选与正式验证状态

隔离 Linux 沙箱只能使用明确回退的 `python`；上传的 Windows `.venv\Scripts\python.exe`
不能在 Linux 执行。因此这些结果不是正式 Windows Verify，也不能替代正式事务验收。

候选隔离验证结果：

```text
format: passed
static: passed
compileall: passed
pytest collected: 522
pytest passed: 521
pytest skipped: 1
pytest failed: 0
```

68 个测试文件均完成。一次高并发分组执行中，MCP stdio 的 5 秒 probe 和 verification gate
的 1.5 秒时限受资源竞争影响超时；两项在无竞争环境单独复跑后分别 `7 passed` 和
`14 passed`。最终汇总不含失败。

候选 managed source：

```text
files: 454
added: 7
changed: 13
removed: 0
```

精确候选树 SHA256 由候选包外部 manifest 和正式 Verify 报告记录；本受管文件不嵌入
自身所属树的摘要，避免形成自引用漂移。

## 10. R2 事务修正与正式剩余工作

- 精确写集、专项 smoke、前后文件 SHA256 和只读差异已经冻结。
- 自包含事务候选包已经生成；不得手工复制或覆盖其中的 payload。
- 候选包只在隔离副本中验证，尚未在正式 Windows 根目录执行。
- 正式下一步只能通过单一 PowerShell 入口，由正式项目 `.\.venv\Scripts\python.exe`
  完成 precheck、安装、完整 Verify、specialty smoke、真实 rollback、回滚验证、保留重装和
  三层 `POST-CLI-FINAL01` 新封板。
- 正式事务全部通过之前，权威基线仍为 `POST-REFLECT01`。


## 11. R1 退役记录

R1 在正式 Windows 首次完整 Verify 中得到 `521 passed, 1 skipped`，但事务 Runner 随后错误地
要求获准动态运行材料的跨时间 runtime-visible SHA256 恒定，因此触发误报并自动回滚。
R2 保持受保护源码、Permission Kernel、Pending Change 与 WSL 边界不变，只修正事务校验：
受保护源码继续使用精确 manifest 和 managed-source SHA256 硬门槛；`.env`、Python bytecode 与
`data/` 下 SQLite 运行材料只做类别、路径和无未批准额外文件检查，不再跨时间固定其内容哈希。
