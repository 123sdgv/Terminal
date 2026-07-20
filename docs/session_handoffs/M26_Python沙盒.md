# M26｜Python 沙盒交接

日期：2026-06-29

## 本段目标

在 M25 Project、文件与 Canvas 后端基础上，接入 v3.12 的第一版 Python 沙盒能力：用户确认运行、隔离工作目录、stdout/stderr、生成文件登记、Canvas 回填和 CTX 记录。

## 已完成

- 新增迁移 `20260629_0018_m26_python_sandbox`。
- 新增 `python_sandbox_jobs` 与 `python_sandbox_files`。
- 新增 `PythonSandboxJobRepository` 与 `PythonSandboxFileRepository`。
- 新增 `PythonSandboxService`。
- 新增 `/api/python-sandbox/overview`。
- 新增 `/api/python-sandbox/jobs` 查询与创建。
- 新增 `/api/python-sandbox/jobs/{job_id}` 查询。
- 新增 `/api/python-sandbox/jobs/{job_id}/confirm-run`。
- 新增 `/api/python-sandbox/jobs/{job_id}/reject`。
- Context Builder 新增 `python_sandbox` source 与 CTX 计数。
- Shell bootstrap / health 增加 M26 状态。
- 静态前端 Sandbox 面板增加任务数、生成文件数和安全策略展示。

## 关键边界

- 创建任务不等于执行任务。
- 只有 `pending_confirmation` 任务能被用户确认运行。
- 被静态安全扫描阻断的任务状态为 `blocked`，不能执行。
- 沙盒运行结果进入上下文时只作为 `python_sandbox` source 的结果摘要进入。
- 生成文件登记到 `project_files`，但原始二进制不写入业务表。
- Canvas 只展示结果，不执行代码。
- 外接模型读取沙盒结果必须显式拥有 `allowed_tools` 中的 `python_sandbox`。

## 未完成

- 真实上传文件落盘与二进制读取。
- CSV/XLSX/PDF 的深度解析。
- 表格和图表的富 UI 渲染。
- Docker runner。
- 任意 pip install。
- 实时交互式 notebook。

## 测试

新增 `tests/test_m26_python_sandbox.py`，覆盖确认运行、阻断网络导入、Context Builder 记录、外接模型授权边界、Shell/health 状态和静态 UI 标记。
