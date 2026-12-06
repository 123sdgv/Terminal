# Private AI Terminal v4.2 | 私人 AI 终端

A local-first, multi-model AI workspace for Windows, with a backend-owned permission system and controlled agent execution.

**Project status:** Personal research and development project · AI-assisted development · Source available · Under active validation.

## Overview

Private AI Terminal explores how conversational AI, persistent memory, model providers and coding agents can share a single workspace without giving every component unrestricted access to user data or the host system.

The project is independently designed and maintained with AI-assisted development. The focus is on explicit architecture, reproducible behavior, permission boundaries and user-controlled changes rather than building another simple chat interface.

## Key capabilities

| Area | Implementation |
| --- | --- |
| Multi-model workspace | Explicit model identity bindings, provider adapters, model roles, conversation branches and message versions |
| Context and memory | Centralized context construction, immutable context records, scoped memory, private notebooks, Worldbook and authorized cross-space references |
| Controlled agent execution | ACP/stdio runtime integration, Windows-to-WSL bridge, structured workspace actions and task lifecycle management |
| Permission and change management | Backend-owned Permission Kernel, pending approvals, change sets, per-file review, baseline hashes, snapshots, rollback and audit logs |
| Tool integrations | MCP, search and evidence, media providers, skill contracts and restricted Python execution |
| Local operation | FastAPI backend, SQLite migrations, browser GUI, TUI, Windows installation, diagnostics and backup/restore tooling |

## Grok Build runtime integration

The project includes an experimental integration boundary for a separately managed Grok Build-derived CLI engine. Grok Build is an engineering runtime dependency, not the identity or permission authority of the application.

- Runtime attestation verifies the expected source revision, binary SHA-256, policy and supported structured actions.
- Runtime readiness is checked before activation; configuration or integrity drift causes activation to be refused.
- Workspace access and formal file changes remain subject to the application's permission and approval system.
- The external engine is not bundled in this repository. A real runtime requires separate installation, configuration and validation, in accordance with applicable upstream terms and licensing.

See the [Grok Build integration boundary](docs/cli/GROK_BUILD_FORK_BOUNDARY.md), [runtime attestation contract](docs/architecture/GROK01_RUNTIME_ATTESTATION_CONTRACT.json) and [implementation handoff](docs/session_handoffs/V42_BE_GROK01_R1.md).

## Architecture

```text
Browser GUI / TUI
        |
Local FastAPI backend
        |
Context Builder + Permission Kernel
        |
        +-- Model provider gateway
        +-- SQLite / scoped memory / project state
        +-- MCP / search / media / restricted sandbox
        +-- CLI orchestrator / controlled external runtime
```

The clients are thin interfaces. The backend owns authorization, context assembly, execution state and formal changes. Runtime diagnostics and attestation are evidence, not grants of authority.

## Getting started

Windows with Python 3.11 or newer and PowerShell is the documented target environment. WSL and a compatible external engine are needed only for the corresponding real CLI runtime. See the original Chinese installation instructions below and the [distribution operations guide](docs/distribution/V42_DIST01_OPERATIONS.md).

Additional documentation: [Architecture and acceptance matrix](docs/architecture/acceptance_matrix.md) · [CLI operations](docs/cli/V42_CLI_FINAL01_OPERATIONS.md) · [GUI operations](docs/gui/V42_GUI_FINAL01_OPERATIONS.md) · [TUI operations](docs/tui/V42_TUI_FINAL01_OPERATIONS.md) · [Tests](tests/).

## Development status and limitations

The repository contains implementation code, architecture contracts, migration history and regression tests. Some capabilities remain experimental or contract-level; real external runtimes and providers require environment-specific validation. The interface is still evolving. This is not a hosted service or an independently audited security product.

This is an independent project, not an official xAI product. Product and provider names identify integration targets. Third-party components remain subject to their respective licenses; no general open-source license is asserted for this repository.

---

## 中文安装与运维说明

私人 AI 终端是仅在本机回环地址运行的个人 AI 工作台。正式产品包含图形界面、受控终端界面、
本地持久化、上下文构建、记忆、Notebook、Worldbook、项目、能力注册、可信 Provider、MCP、
Media、受限 Python Sandbox，以及 Windows 后端到 WSL CLI Engine 的受控执行链。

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
