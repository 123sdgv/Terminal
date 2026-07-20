# M25｜Project 文件与 Canvas 后端

## 1. 完成项

- 新增 Project、Project 会话链接、Project 文件注册表和 Canvas 状态表。
- 新增 ProjectWorkspaceService 与对应 API。
- 新增 Context Builder `project_files` source，记录文件进入上下文的来源、粒度和 raw binary 边界。
- Shell bootstrap、Health 与静态 Files 面板加入 M25 状态。

## 2. 未完成项

- 未实现真实文件上传落盘、解析、OCR、索引或搜索。
- 未实现 Python 沙盒执行。
- 未实现最终 Canvas 视觉体验。

## 3. 文件变更

- 新增 `m25_0017_projects_files_canvas.py`。
- 新增 `project_workspace_repository.py`、`project_workspace_service.py`、`project_workspace.py`。
- 修改 `SQLiteUnitOfWork`、`ContextBuilderService`、`ExternalModelScopeService`、`ShellService`、`HealthService` 与静态 Shell。
- 新增 `tests/test_m25_project_files_canvas.py`。

## 4. 数据库迁移

- 新增迁移：`20260629_0017_m25_projects_files_canvas`。
- 新增表：`projects`、`project_conversation_links`、`project_files`、`canvas_states`、`canvas_tabs`。

## 5. 接口与数据契约

- `GET /api/project-workspace/overview`
- `GET /api/projects`
- `POST /api/projects`
- `POST /api/projects/{project_id}/conversation-links`
- `GET /api/project-files`
- `POST /api/project-files`
- `PATCH /api/project-files/{file_id}/context`
- `GET /api/canvas`
- `POST /api/canvas/tabs`

## 6. 测试命令与真实结果

- `python scripts/static_check.py`：通过。
- `python scripts/check_format.py`：通过。
- `python -m pytest -q`：170 passed, 1 warning, 112 subtests passed。
- `python -m compileall -q src tests scripts`：通过。
- `python -m unittest discover -s tests -p "test_*.py"`：通过。

## 7. 已知风险

- 当前文件功能是注册表和上下文记录，不是完整文件处理系统。
- Canvas 当前是状态和 tab 快照，不是最终 UI 工作台。

## 8. 下一模块可依赖内容

- M26 可依赖 Project 文件归属、Canvas tab 状态和 Context Builder `project_files` 记录。
- M26 沙盒输出可注册为 `project_files.file_kind = sandbox_output` 或 Canvas tab。

## 9. 下一模块禁止假设的内容

- 不得假设 Project 文件已经完成真实解析、索引或二进制存储。
- 不得让沙盒、搜索、图片或 MCP 绕过 Context Builder 直接向模型塞内容。
- 不得让 Canvas 执行代码。

## 10. 冲突与保守处理

- M25 对文件进入上下文采取保守策略：未启用或未显式选择的文件不进入上下文。
- 外接模型读取 Project 文件需要显式工具授权。
