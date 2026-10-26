# CLI Phase 2 实施报告

## 结论

本阶段采用“先稳定契约、后接真实 Sidecar”的保守路线。

新增内容均为加法式文件，不修改现有 FastAPI 路由、数据库迁移、前端、Provider、记忆、Notebook 或 Pending Change 逻辑。

## 新增

- `private_ai_terminal.cli.contracts`
- `private_ai_terminal.cli.fake_runtime`
- `private_ai_terminal.cli.probe`
- `scripts/run_cli_protocol_probe.py`
- `tests/test_cli_phase2_protocol.py`
- `docs/cli/CLI_PROTOCOL_DRAFT.md`

## 已验证能力

- 版本化事件；
- 单调事件序号；
- 只读运行；
- 单次权限；
- 写操作确认；
- 统一 Diff；
- 正式工作区零写入；
- 取消与幂等取消；
- 受保护路径阻断；
- Probe 汇总。

## 安全边界

Fake Runtime：

- 不启动子进程；
- 不联网；
- 不读取工作区文件；
- 不写工作区文件；
- 不读取 `.env`、数据库、Secure Store 或认证缓存；
- 不接触现有用户数据；
- 不注册到正式 API；
- 不改变原有业务行为。

## 下一阶段

Phase 3 建议按顺序实施：

1. 使用现有阶段 1 证据实现 Grok ACP Adapter；
2. 将 Adapter 置于 `CliRuntime` 抽象之后；
3. 增加 SQLite Run/Event/Change Set 持久化；
4. 接入 Audit 与 Pending Change；
5. 增加 API/SSE；
6. 最后接入主聊天编排，仍不先改前端。
