# V42-BE-VERIFY-01-R1

## 目标

在 POST-SANDBOX01 基线上统一可重复、只读、机器可读的后端验收入口。该阶段不修改数据库 schema 或运行时业务行为。

## 验证合同

- `scripts/run_verification.py` 是跨平台统一入口。
- `run_backend_verification.ps1` 是 Windows PowerShell 5.1+ 入口；默认报告目录为 `D:\Documents\Downloads`，无 D 盘时退回系统临时目录。
- 报告格式为 `V42_VERIFICATION_REPORT_V1`。
- 固定步骤为 format、static、compile、pytest、read-only guard。
- pytest 使用 `PYTHONDONTWRITEBYTECODE=1` 和 `-p no:cacheprovider`。
- compile 在内存中完成，不在源码树写入 `.pyc`。
- read-only guard 对验证前后全部项目管理文件比较路径、大小与 SHA256。

## 误报修复

- `pass` 只允许作为直接的异常清理处理器；普通占位 `pass` 仍失败。
- 前端网络边界只允许 `modules/api.js` 直接使用 fetch；其他模块若直接发起网络请求则失败。
- `app.js` 必须导入共享 API 模块。
- `docs/session_handoffs` 是历史封板记录，格式检查不改写其原始字节。

## 未包含

不做 GUI、TUI、视觉、完整交互、具体 Room、AI 沙盒游戏 Room、新数据库迁移、新业务 API、任意 Shell 或网络权限。
