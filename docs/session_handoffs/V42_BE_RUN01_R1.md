# V42-BE-RUN-01-R1 隔离实现交接

## 正式基线

- 输入快照：POST-CTX01
- 输入 ZIP SHA256：`9fb22def3577dfeff596eb9d37a4ce90a3b003c4c88bbfdcbfad9058c3d62683`
- 输入数据库版本：`20260731_0032_v42_capability_context_results`
- 目标数据库版本：`20260731_0033_v42_trusted_runtime_results`
- 后端版本：`0.29.0`

## 本阶段完成

1. Python Sandbox 可信运行在执行前创建 `python_sandbox` Capability Invocation，并把 invocation/result id 持久绑定到 job。
2. CLI Runtime 可信运行在执行前创建 `cli_runtime` Capability Invocation，并把 invocation/result id 持久绑定到 run。
3. 成功结果由内部 Bridge 冻结到 `capability_context_results`，默认不 grant。
4. 失败、阻断、取消均关闭 invocation，不创建上下文结果。
5. Python Sandbox 与 CLI 的旧 Context Builder source 仅作为兼容别名，必须解析到统一结果；不再自动捞取最近成功记录。
6. M35 CLI result grant/revoke 委托给统一 `CapabilityResultService`。
7. 旧不带 Space/Turn/model 的执行保留为 `legacy_untrusted`，可以执行但不能进入上下文。

## 明确未做

- 未修改最终前端或视觉交互。
- 未制作任何具体 Room，包括 AI 沙盒游戏 Room。
- 未设计 TUI 外观。
- 未启用生产 Sidecar。
- 未接入真实 Search Provider、MCP Runner 或 Media Provider。
- 未把执行结果授权误当作文件、Shell、网络、记忆、Notebook、Room、Project 或操作系统权限。

## 下一阶段候选

在正式安装并核验 POST-RUN01 快照之后，优先审计真实执行边界与生产 Sidecar 恢复条件；Search/MCP/Media 只能在真实 Adapter 存在后接入统一结果链。具体阶段必须以安装后的真实源码重新判断。

## 隔离验证

- 全仓分批测试：`405 passed, 1 skipped`；跳过项仅为必须在真实 Windows CurrentUser 环境运行的 DPAPI 测试。
- Architecture Contracts：`20 passed, 112 subtests passed`。
- Python `compileall`：通过。
- 新阶段专项与 Sandbox/CLI 回归：`37 passed`。
- 静态检查报告与 POST-CTX01 基线一致：仅包含既有 CLI 占位 `pass`、测试前端静态模块不直接调用 API 等历史项；本阶段未新增。
- 格式检查报告与 POST-CTX01 基线一致：仅历史交接文档 `PRE_CLI_HANDOFF_20260720.md` 两处尾随空格；本阶段未修改。
