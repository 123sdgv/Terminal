# 私人 AI 终端 v4.2

私人 AI 终端是仅在本机回环地址运行的个人 AI 工作台。正式产品包含图形界面、受控终端界面、
本地持久化、上下文构建、记忆、Notebook、Worldbook、项目、能力注册、可信 Provider、MCP、
Media、受限 Python Sandbox，以及 Windows 后端到 WSL CLI Engine 的受控执行链。

## 轻量版（日常用这个）

双击 `start_lite.bat`，浏览器会自己打开 `http://127.0.0.1:8000/lite`。

- 只有四样东西：聊天、AI、记忆、模型接口。
- 每个 AI 有自己的名字、人设、聊天和记忆，互相看不到；“共享记忆”所有 AI 都能看到。
- 模型收到的内容就是：人设 + 共享记忆 + 它自己的记忆 + 当前聊天的最近 40 条消息。
- 数据在 `data/lite_chat.sqlite3`，备份就是复制这个文件。
- 下面写的完整工作台（权限内核、CLI、MCP、沙盒等）原样保留在 `http://127.0.0.1:8000/`。

## 安全边界

- 浏览器与 TUI 都是后端薄客户端，不直接访问 SQLite 或 WSL。
- 正式配置和治理写入经过 Permission Kernel 与 Pending Change。
- 文件修改经过 Change Set、逐文件审查、基线 Hash、快照和失败回滚。
- Reflection 只使用 approved lesson 形成约束，不授予权限。
- CLI Engine 只接受结构化动作，不提供任意 Shell。
- GUI 只监听 loopback，不开放局域网或公网入口。
- 运行时 `.env`、SQLite、字节码和凭据不进入便携发行源码。

## 安装

从正式发行 ZIP 解压后的目录运行：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\install_private_ai_terminal.ps1"
```

安装脚本绝不使用 `py -3`。新安装只在创建 `.venv` 时解析 `python.exe`，之后全部调用
`.venv\Scripts\python.exe`。带 wheelhouse 的正式发行包使用 `--no-index` 离线安装。

## 启动 GUI

```powershell
.\launch_private_ai_terminal.ps1
```

也可使用兼容入口：

```text
start_stage2_windows.bat
```

## 启动 TUI

先启动本地后端或 GUI，再在第二个 PowerShell 窗口运行：

```powershell
.\start_tui.ps1
```

TUI 只提供 `describe`、`list_workspace`、`read_file`、`propose_patch` 和
`long_running` 等结构化动作。

## Doctor

安装状态：

```powershell
.\.venv\Scripts\python.exe -m private_ai_terminal.distribution.launcher --project-root . doctor
```

CLI/WSL 就绪状态：

```powershell
.\start_backend.ps1 -Mode doctor
```

Doctor 与 readiness 都只是状态证明，不授予权限。

## 备份与恢复

创建一致性备份：

```powershell
.\backup_private_ai_terminal.ps1
```

恢复预检：

```powershell
.\restore_private_ai_terminal.ps1 -PackagePath "D:\path\backup.zip"
```

停机应用恢复：

```powershell
.\restore_private_ai_terminal.ps1 -PackagePath "D:\path\backup.zip" -Apply
```

恢复会校验包内容、要求显式确认、拒绝正在运行的本地监听器、创建安全备份，并使用同盘暂存、
SQLite checkpoint、sidecar 清理、原子替换和失败回滚。

## 构建 Windows 发行包

从已验证源码运行：

```powershell
.\.venv\Scripts\python.exe scripts\build_distribution.py --output-dir "D:\release-output"
```

构建器生成 Windows wheelhouse、文件清单、Release Info 和确定性 ZIP。`.env`、`.venv`、
SQLite 运行数据、缓存和 `.git` 不会进入发行包。

详细运维说明见：

```text
docs/distribution/V42_DIST01_OPERATIONS.md
```
