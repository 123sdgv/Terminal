# V42-BE-EXEC-01-R2 隔离实现交接

## 基线

- 输入源码基线：POST-RUN01。
- 基线 ZIP SHA256：`b1c00dae3775bb8708ef76bf739c39cd2d00767e2f377f161513906ebe40e4fb`。
- 基线数据库：`20260731_0033_v42_trusted_runtime_results`。
- 目标数据库：`20260731_0034_v42_cli_runtime_readiness`。
- 后端版本：`0.30.1`。

## 本阶段边界

本阶段只处理 provider-neutral ACP/stdio CLI Sidecar 的真实执行边界和生产就绪审计。不修改最终前端、不设计 TUI 外观、不制作具体 Room、不启用 AI 沙盒游戏 Room、不接入真实 Search、MCP 或 Media Provider。

## 可依赖结果

- 新增短时有效、Hash 绑定的 Sidecar readiness report。
- 报告绑定命令来源、Engine/source Hash、工作目录映射、配置和协议探测结果。
- 生产真实 Sidecar 默认关闭；必须显式启用并持有新鲜匹配的通过报告。
- 任意显式命令在生产默认拒绝，除非另有明确受控配置。
- Sidecar 环境不继承 secret-like 变量，运行目录位于授权工作区之外。
- Sidecar 进程使用独立进程组；取消、超时和关闭使用有界的进程树清理。
- initialize 与 session/new 后产生 runtime.checkpoint 事件。
- readiness report 不是权限、文件、网络、Notebook、记忆或操作系统授权。

## Windows 实机修正

- 安装器和专项测试统一使用正式项目 `.venv`，不再把 Windows Store App Execution Alias 当作 Sidecar 测试命令。
- 安装前增加隔离环境子进程预检，确认项目解释器能在替换 `LOCALAPPDATA`、`USERPROFILE` 和临时目录后启动。
- 备份最新指针改为带 BOM 的 UTF-8，并增加 JSON 指针，兼容 Windows PowerShell 5.1 中文路径读取。
- R1 Windows 实机失败已自动精确恢复到 0033，R2 仍以 POST-RUN01 为唯一正式基线。

## 后续候选

在正式安装、独立复核、启动冒烟和 POST-EXEC01 快照完成后，再基于真实源码选择下一阶段。候选方向是可信 Search Provider Adapter；MCP Runner 与 Media Provider 仍需单独阶段。视觉、完整交互、具体 Room 和 TUI 外观继续后置。
