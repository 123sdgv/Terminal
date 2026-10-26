# M31｜受控 CLI Runtime 持久化与通用 ACP Adapter

## 1. 定位

M31 把 Phase 2 的内存 Fake Runtime 升级为可持久化、可审计、可取消、可替换 Runtime 的后端基础。

私人 AI 终端继续拥有：

- 系统身份与 core_ai_binding；
- Context Builder 与 CTX；
- Permission Kernel 与待确认事项；
- Room / Project / Workspace 作用域；
- 系统日志、正式文件应用与最终回复。

Sidecar 只负责运行 Agent Loop、读取受权工作区、提出工具动作和返回结构化事件。

## 2. 新增数据对象

迁移 `20260723_0023_m31_cli_runtime` 新增：

- `cli_sessions`：调用空间、授权工作区、Capability Manifest、Runtime 类型和生命周期；
- `cli_runs`：任务、模式、状态、停止原因、最终文本和错误；
- `cli_events`：按 run 严格递增的 `pta.cli.v1` 事件；
- `cli_change_sets`：只保存待审查 Diff，不代表已正式写入；
- `cli_change_files`：逐文件哈希、操作类型和 unified diff。

所有表都有外键、状态约束和可逆 downgrade。

## 3. Runtime 抽象

M31 保留两类 Runtime：

- `fake`：默认启用，用于离线开发、API 和权限回归；
- `acp_sidecar`：通用 ACP stdio 适配器，已用本地 mock agent 验证，但生产开关默认关闭。

通用适配器不绑定 Grok 身份，也不要求 SuperGrok。任何满足已验证 ACP 子集的二改引擎都可以成为候选 Sidecar。

## 4. ACP 子集

当前验证：

1. `initialize`；
2. 可选 `authenticate`；
3. `session/new`；
4. `session/prompt`；
5. `session/update`；
6. `session/request_permission`；
7. `session/cancel`。

Sidecar 的消息会转换为 `pta.cli.v1`，前端和主编排层不直接依赖某个上游 CLI 的私有事件格式。

## 5. 安全边界

- 使用 `shell=False` 启动固定 argv；
- 子进程只继承最小环境变量白名单；
- Adapter 拒绝注入名称疑似 Token、Secret、Password、API Key 或私钥的环境变量；
- 每个 Session 必须指定绝对 `workspace_root`；
- `.env`、`.git`、`.venv`、`auth.json`、`data` 和 `secure_store` 默认受保护；
- 文件修改只产生 Change Set；
- Change Set 进入 `pending_changes`，本阶段不实现正式应用；
- 真实 Sidecar 默认关闭；
- 后端重启后不假装恢复已丢失的内存进程句柄。

## 6. API

- `GET /api/cli/overview`
- `POST /api/cli/sessions`
- `GET /api/cli/sessions`
- `GET /api/cli/sessions/{session_id}`
- `POST /api/cli/sessions/{session_id}/end`
- `POST /api/cli/sessions/{session_id}/runs`
- `GET /api/cli/runs`
- `GET /api/cli/runs/{run_id}`
- `GET /api/cli/runs/{run_id}/events`
- `POST /api/cli/runs/{run_id}/confirm`
- `POST /api/cli/runs/{run_id}/reject`
- `POST /api/cli/runs/{run_id}/cancel`

## 7. 本阶段明确不做

- 不启用真实 Grok/xAI 在线调用；
- 不要求 VPN、xAI 登录或 SuperGrok；
- 不把 CLI 当作核心 AI 身份；
- 不让 Sidecar读取公共长期记忆或任何私人 Notebook；
- 不自动应用补丁；
- 不接管主聊天最终回复；
- 不在 Windows 主项目中编译 Rust 引擎。

## 8. 下一步

M32 应建立 `terminal_cli_engine` 二改工作副本和 Engine Capability Manifest，移除或隔离 xAI 专属登录、遥测、更新和会话依赖，然后把它接入本通用 Adapter。之后再进入 Chat Orchestrator 与正式 Change Set Apply。


## M31.2 Windows 环境隔离补丁

Windows 子进程可能在缺少完整用户目录变量时，把系统缓存路径模板当成相对路径。M31.2 为每个 Sidecar 创建独立临时运行目录，并显式设置 HOME、USERPROFILE、APPDATA、LOCALAPPDATA、PROGRAMDATA、TEMP、TMP 与 XDG 路径。项目工作区仍只用于被授权的文件和命令操作。
