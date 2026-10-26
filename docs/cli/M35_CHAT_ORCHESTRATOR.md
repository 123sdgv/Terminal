# M35 Chat Orchestrator → CLI 受控闭环

## 定位

M35 把聊天侧的 CLI 调用接入现有 Context Builder、Permission Kernel、审计和 M34 Change Set 边界。CLI Runtime 仍是执行子系统，不拥有系统身份、记忆、Room 权限或最终回复权。

协议保持 `pta.cli.v1`，新增任务契约 `pta.cli.orchestrator.v1`。

## 创建任务

只有显式注册为 `core_ai` 的模型实例可以创建 CLI Orchestrator Task。任务必须绑定：

- conversation / branch / trigger message；
- core AI binding；
- caller space；
- 可选 project；
- Context Builder record、plan hash、snapshot hash；
- backend 计算出的 scope profile 与 capability manifest；
- 一个已经授权或由用户确认的 workspace root。

Root Chat 必须逐次确认 workspace。Room 只能使用 Room 元数据绑定的 workspace。Project 只能使用已与当前 conversation 关联的 Project workspace。

## 上下文边界

CLI 任务准备只能请求：`system_identity`、`messages`、`space_memory`、`object_memory`、`reference_bridge`、`project_files`。

Runtime 不接收这些来源的正文。它只获得任务摘要、作用域、记录 ID 和不可逆哈希，用于审计和关联。

以下内容禁止作为 CLI 任务准备来源：私人 Notebook、公共核心长期记忆、之前的工具/CLI 结果、搜索、媒体、MCP、沙盒、活记忆派生层、压缩层和模型切换摘要。

## CLI 结果进入模型上下文

CLI 完成不等于结果自动进入模型上下文。必须同时满足：

1. 用户显式授予某个 CLI Orchestrator Task 的结果使用权；
2. 新一轮 Context Builder 明确请求 `cli_tool_results`；
3. metadata 明确列出本轮选择的 task id；
4. conversation 与 core AI binding 均与原任务一致。

送入上下文的是冻结结果快照和工具轨迹摘要。它不授予文件、命令、网络或其他权限。

## 变更与取消

Patch proposal 继续由 M34 创建 Change Set 和 Pending Change；M35 不能直接应用正式文件。长任务可取消，取消结果不会进入上下文。

## 当前关闭

- 真实 Provider/模型调用；
- 生产 Sidecar 开关；
- 正式数据库自动迁移；
- 前端自动触发 CLI；
- 任意 Shell 与网络访问。
