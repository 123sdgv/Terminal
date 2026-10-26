# CLI / TUI Runtime 实施顺序

本路线对应《私人 AI 终端 v4.2》总路线中的 Phase 9–10。CLI 是受控能力，不是系统身份，也不是独立 Grok 客户端。

## 已完成 A：原版能力基线

- 固定 Grok Build 原版来源、许可证和二进制；
- 验证 ACP initialize/auth/session/prompt/update/cancel；
- 验证只读、隔离修改、测试、外部终止和无残留进程；
- 原版目录保持为只读参照，不作为最终产品依赖。

## 已完成 B：`pta.cli.v1` 与 Fake Runtime

- 版本化事件、状态、权限和 Change Set 契约；
- Fake Runtime 离线闭环；
- 保护路径与单次权限；
- 不修改正式工作区。

## 已完成 C：M31 持久化与通用 ACP Adapter

- `cli_sessions`、`cli_runs`、`cli_events`、`cli_change_sets`、`cli_change_files`；
- CLI API；
- 审计和 pending change 关联；
- 通用 ACP stdio 进程适配器；
- 最小环境白名单、超时、取消和进程回收；
- provider-free mock sidecar probe；
- 真实 Sidecar 默认关闭。

## 下一步 D：M32 二改引擎工作副本

- 从只读基线创建 `/home/administrator/work/terminal_cli_engine`；
- 独立 Git 历史和来源记录；
- 建立 feature flags；
- 隔离 xAI 登录、遥测、自动更新和云会话；
- 保留 ACP、Agent Loop、Workspace、Tools、Shell、Diff、Checkpoint；
- 增加私人 AI 终端 Capability Manifest；
- 使用 mock/provider-neutral 模式完成真实二改二进制探针。

## 后续 E：Chat Orchestrator

1. 保存用户消息；
2. 通过 Context Builder 构建上下文；
3. 根据 chat / cli / auto 和调用空间生成 Capability Manifest；
4. 启动受控 Sidecar；
5. 将工具和权限事件写入日志、待确认和 CTX；
6. 将 CLI 结果作为受控上下文返回当前核心 AI；
7. 由核心 AI 生成最终回复；
8. 保存消息版本、Artifact 和不可变 CTX。

## 后续 F：正式文件应用

- Sidecar 只写隔离 workspace/worktree；
- 生成 unified diff 与文件哈希；
- `pending_change` 只引用 `change_set_id`；
- 用户确认后重新校验目标哈希；
- 创建快照，再原子应用；
- 冲突时拒绝应用并保留旧 Change Set；
- 应用、拒绝、失败和回滚全部审计。

## 不可违反

- 不要求 SuperGrok；
- Provider 和模型名称不授予系统身份；
- Sidecar 不读取 Notebook、其他 Room 或未授权目录；
- Sidecar 不绕过 Context Builder、Permission Kernel 或 Log Kernel；
- 生产环境不得使用全局自动批准。
