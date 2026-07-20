# 私人 AI 终端：CLI 集成前交接卡

> 状态日期：2026-07-20  
> 当前阶段：后端整理完成，尚未开始 Grok Build / CLI 实际接入  
> 项目目录：`D:\各种小项目\Terminal_v4_backend_clean`

## 1. 当前稳定状态

- Git 分支：`master`
- 已验证提交：`276eb28`（`docs: normalize session handoff filenames`）
- 早期稳定标签：`backend-clean-v0.16.0`
- 后端版本：`0.16.0`
- Python：`3.12.10`
- FastAPI：`0.139.2`
- Starlette：`1.3.1`
- TestClient：`httpx2 2.7.0`
- 旧 `httpx 0.28.1`：已卸载
- 测试结果：`203 passed`
- 测试警告：`0`
- Git 工作区：`nothing to commit, working tree clean`

最终收口脚本执行后，应新增标签：

```text
backend-final-pre-cli-v0.16.0
```

该标签是后续 CLI 接入前的最终代码回滚点。

## 2. 已完成事项

### 后端基线

- 从 Stage2 版本建立独立干净工程。
- 创建独立 `.venv`。
- 补全测试依赖。
- 后端完整测试通过。
- 初始化 Git，并建立可回滚提交历史。
- 原始目录 `D:\各种小项目\Terminal` 未删除、未覆盖。

### 数据库

- 当前数据库：

```text
data\private_ai_terminal.sqlite3
```

- 当前迁移版本：

```text
20260629_0022_m29_mcp_compat
```

- 状态：

```text
database_exists = true
is_latest = true
```

- 离线备份：

```text
data\backups\private_ai_terminal_pre_cli_offline_20260720_213636.sqlite3
```

- 源数据库与离线备份 SHA256：

```text
B8B7065C79C7B89179439211D5C062B4887639A3F014C228A414C804BBA28188
```

两者哈希完全一致。

### Git 保护

已有提交：

```text
5167ff7  chore: establish clean backend baseline
c7a314d  fix: unify backend version reporting
47b85ec  fix: ensure unique OpenAPI operation IDs
c2a345c  chore: migrate test client dependency to httpx2
276eb28  docs: normalize session handoff filenames
```

已有 Bundle：

```text
D:\安装包备份\Terminal\Terminal_backend_clean_20260720_213148.bundle
```

该 Bundle 已通过：

```text
The bundle records a complete history.
...bundle is okay
```

最终收口脚本会再创建一份包含全部后续修复的新 Bundle。

### 已修问题

- `/health` 版本号从重复硬编码改为统一使用 `__version__`。
- OpenAPI Operation ID 冲突已修复。
- 增加 OpenAPI Operation ID 全局唯一性回归测试。
- Starlette TestClient 从旧 `httpx` 迁移至 `httpx2`。
- 测试已达到 `203 passed, 0 warnings`。
- M15、M23、M24、M25、M26、M27、M30 交接文档乱码文件名已恢复。
- Git 工作区已清理。

## 3. 根目录保留与清理规则

### 必须保留

```text
.git
.venv
data
docs
engines
frontend
runtime
scripts
src
tests
.env
.env.example
.gitignore
BACKEND_BASELINE.md
FINAL_RELEASE_REPORT_M21.md
FRONTEND_REWRITE_STAGE2.md
FRONTEND_RUNTIME_AUDIT_STAGE*.json
Makefile
PACKAGE_MANIFEST_STAGE2.txt
pyproject.toml
README.md
RELEASE_CHECKLIST_M21.md
run_backend_tests.ps1
RUN_STAGE2_WINDOWS.md
setup_stage2_windows.bat
SHA256SUMS_STAGE2.txt
start_backend.ps1
start_stage2_windows.bat
TEST_RESULTS_STAGE2.txt
```

说明：

- `.venv` 是当前可工作的 Python 环境。
- `data` 含当前数据库、备份目录和安全存储目录。
- `.env` 是本地配置，不进入 Git。
- `frontend`、`engines`、`runtime` 是后续 CLI 与前端工作的保留目录，即使暂时为空也不要删除。
- `FINAL_RELEASE_REPORT_M21.md` 等根目录证据文件属于当前测试与发布契约的一部分。
- `tests/test_m21_final_integration_security.py` 会直接读取根目录下的 `FINAL_RELEASE_REPORT_M21.md`，因此不能在不更新测试和发布约定的情况下移动或删除。
- 今后若要整理这些受 Git 跟踪的根目录文件，必须同步修改引用它们的测试、脚本和文档，并完整回归测试；CLI 接入前不做这种非必要结构调整。

### 可以安全删除的可再生缓存

```text
.pytest_cache
所有 __pycache__
所有 *.pyc
所有 *.pyo
src\private_ai_terminal.egg-info
```

这些内容会在测试、安装或运行时自动重建，不属于源码和交付证据。

### 临时辅助脚本

完成一次性操作后，可以删除项目根目录中由本次整理临时放入的脚本，例如：

```text
finalize_backend_pre_cli.ps1
```

不要删除正式启动、测试和数据库管理脚本。

## 4. 常用命令

### 启动后端

```powershell
cd "D:\各种小项目\Terminal_v4_backend_clean"
powershell.exe -ExecutionPolicy Bypass -File ".\start_backend.ps1"
```

### 运行完整测试

```powershell
cd "D:\各种小项目\Terminal_v4_backend_clean"
.\.venv\Scripts\python.exe -m pytest -q -W error
```

预期：

```text
203 passed
```

### 数据库迁移状态

```powershell
.\.venv\Scripts\python.exe .\scripts\db_manage.py status
```

### 升级数据库

```powershell
.\.venv\Scripts\python.exe .\scripts\db_manage.py upgrade
```

### 健康检查

```powershell
Invoke-RestMethod "http://127.0.0.1:8000/health" |
    ConvertTo-Json -Depth 10
```

### 检查 Git

```powershell
git status
git log --oneline --decorate -10
git tag
```

## 5. CLI 产品定位（已锁定）

系统中的名称：`CLI`

CLI 不是：

- 房间；
- 新的 AI 身份；
- 独立的记忆主体；
- 高于私人 AI 终端的调度器；
- 用户需要单独进入的完整应用。

CLI 是：

- 当前核心 AI 可调用的代码工程能力；
- 文件读取、工程搜索、代码编辑、命令执行、Git Diff、测试与任务运行引擎；
- 私人 AI 终端后端编排层下属的受控运行时。

最高控制权仍属于私人 AI 终端：

- 身份由私人 AI 终端管理；
- 记忆由私人 AI 终端管理；
- 上下文由私人 AI 终端构建；
- 权限由私人 AI 终端裁决；
- 待应用变更由私人 AI 终端管理；
- 审计由私人 AI 终端记录；
- 前端仍使用私人 AI 终端的统一界面。

## 6. Grok Build 二次开发原则

### 第一阶段先保留

- 代码库分析；
- 文件读取与编辑；
- 工程搜索；
- 命令执行；
- Git 操作；
- Diff 与变更集；
- 工作区管理；
- 任务事件流；
- 沙盒边界；
- 工具调用运行时。

### 后续裁剪或替换

- 原生 TUI；
- xAI 专属登录与认证入口；
- 原生会话身份系统；
- 原生长期记忆；
- 原生用户界面；
- 原生遥测；
- 原生自动升级；
- 与私人 AI 终端重复的权限、上下文和审计系统。

### 接入顺序

```text
0. 冻结当前后端
1. 单独获取并运行 Grok Build 原版
2. 建立 CLI 子进程/Sidecar 桥接
3. 建立结构化事件流
4. 接入工作区、Diff、待应用变更
5. 接入权限确认与审计
6. 接入核心 AI 编排和上下文
7. 最后再改前端展示
8. 压力测试与异常恢复
```

## 7. 明确禁止事项

- 不要删除旧目录 `D:\各种小项目\Terminal`。
- 不要直接把 Grok Build 源码硬拷进当前后端。
- 不要先改前端再补后端协议。
- 不要把 CLI 建成 Room。
- 不要把 CLI 建成 Core AI Identity。
- 不要让 CLI 直接写入长期记忆数据库。
- 不要绕过权限确认、待应用变更和审计。
- 不要让 CLI 进程崩溃拖垮主后端。
- 不要删除 `.env`、`data`、`.venv`。
- 不要使用 `git reset --hard`，除非明确决定丢弃后续工作。

## 8. 下一次继续工作的第一步

1. 确认最终标签：

```text
backend-final-pre-cli-v0.16.0
```

2. 确认最终 Git Bundle 已生成并通过验证。
3. 保持当前后端冻结。
4. 在单独目录获取 Grok Build。
5. 先完成原版运行与协议调查，不立即裁剪功能。
6. 编写 CLI 桥接协议草案后再开始改代码。

## 9. 当前结论

私人 AI 终端后端已经达到可冻结状态：

```text
203 项测试通过
0 个测试警告
数据库迁移最新
数据库离线备份已验证
Git 完整历史可恢复
源码工作区干净
```

可以结束本轮整理。后续工作从 `backend-final-pre-cli-v0.16.0` 开始。
