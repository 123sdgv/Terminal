# CLI 后端实施顺序

## Phase 1：协议与数据模型

- cli_sessions
- cli_runs
- cli_events
- cli_change_sets
- cli_change_files

## Phase 2：Python 适配层

- CliProcessService
- CliRunService
- CliRepository
- CLI API routes
- 权限拦截
- 日志与取消

## Phase 3：主聊天编排

现有 CoreAIInvocationService 是一次 provider 调用。
需要增加 ChatOrchestratorService：

1. 保存用户消息
2. 构建 Context
3. 判断 chat / cli / auto 模式
4. 调用 CLI 或普通 Provider
5. 接收工具事件
6. 将 CLI 结果作为受控上下文返回核心 AI
7. 保存最终回复和 CTX

## Phase 4：文件变更

- CLI 只改临时 workspace/worktree
- 生成 unified diff
- 保存 change_set
- pending_change 仅引用 change_set_id
- 用户确认后校验文件哈希并正式应用
