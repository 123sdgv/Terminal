# Grok Build 二改边界冻结

## 产品关系

私人 AI 终端是主体。Grok Build 只作为 Runtime / TUI / Agent 工程能力的实现来源和二改对象。

## 可以保留或抽取

- Agent Loop；
- ACP / stdio / headless 传输；
- Workspace 与文件工具；
- Shell 执行抽象；
- Diff、Checkpoint、任务状态；
- TUI 事件展示；
- 进程取消和清理。

## 必须由私人 AI 终端掌握

- Gemini、GPT、Claude、Grok 四类核心 AI 身份；
- Provider、模型实例与 API Key 引用；
- 公共长期记忆和四个私人 Notebook；
- Context Builder、CTX 和连接桥；
- Permission Kernel、待确认事项和审计；
- Root Chat、Room、Project 和授权路径；
- 正式补丁应用、版本、回滚和最终回复。

## 必须隔离或替换的上游专属部分

- xAI/Grok 账户作为 Runtime 身份；
- SuperGrok 订阅作为运行前提；
- 上游专属遥测、Trace 上传和自动更新；
- 上游专属云会话、长期记忆或配置作为系统事实；
- `--always-approve` 一类绕过主权限内核的生产配置。

## 工作目录

- 原版只读基线：`/home/administrator/work/grok-build`；
- 二改工作副本：`/home/administrator/work/terminal_cli_engine`；
- Windows 主后端：`D:\各种小项目\Terminal_v4_backend_clean`。

下载的 ZIP、CMD、测试工具和报告只放 Windows 下载目录或项目归档，不搬进 WSL。

## 启用原则

真实 Sidecar 只有同时满足以下条件才可打开：

1. 二改引擎来源和许可证记录固定；
2. 运行时不依赖 SuperGrok；
3. 进程 argv、环境、工作区和网络策略由后端生成；
4. 权限请求由 Permission Kernel 逐次裁决；
5. 修改只落入隔离工作区或 Change Set；
6. 取消、超时、退出和残留进程测试通过；
7. 日志不包含凭据正文；
8. 用户能够看见并拒绝正式副作用。
