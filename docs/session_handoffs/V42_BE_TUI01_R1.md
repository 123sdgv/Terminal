# V42-BE-TUI-01-R1 交接

## 1. 完成项

- 唯一源码基线：三层核验通过并正式封板的 `POST-SKILL01`。
- 后端版本：`0.35.0`。
- 数据库保持 `20260801_0038_v42_skill_contracts`，本阶段不新增表或迁移。
- 新增后端持有的 `v42-tui01-v1` Capability Manifest 策略。
- Root Chat、Room、Project 使用同一 CLI/TUI Runtime 时获得不同的冻结作用域合同。
- Root 合同只声明治理能力应走后端控制面；Runtime 实际仍只允许工作区 list/read/patch proposal。
- Room 与 Project 合同显式拒绝一级 Room 创建、全局 MCP/Skill 配置、系统设置写入、其他 Room 读取和外部路径读取。
- 用户提交给低层 `/api/cli/sessions` 的 payload 不能伪造 `tui_contract`、策略版本或 Hash。
- TUI 合同保存进 `cli_sessions.capability_manifest_json`；每次 Runtime start 前重新核验 Hash、实际操作集合和非授权属性。
- 合同不是权限授权，不能扩大文件、命令、网络、记忆、Notebook、Room、Project 或操作系统权限。

## 2. 未完成项

- 不设计 TUI 外观。
- 不实现最终前端、视觉和完整交互。
- 不实现具体 Room 或 AI 沙盒游戏 Room。
- 不启用任意 Shell/命令执行。
- 不实现直接工作区写入；正式修改继续使用 M34 Change Set、逐文件确认、Hash 复核和可回滚应用。
- `room_project.run`、预览和快照只保留未来能力名，本阶段状态为不可用。

## 3. 文件变更

- `src/private_ai_terminal/services/tui_capability_manifest_service.py`
- `src/private_ai_terminal/services/cli_run_service.py`
- `src/private_ai_terminal/services/cli_orchestrator_service.py`
- `tests/test_v42_be_tui01_scope_manifests.py`
- `docs/architecture/TUI01_TUI_CONTRACT.json`
- `docs/architecture/contract_manifest.json`
- `docs/project_state.md`
- `docs/module_registry.md`
- `docs/history/CURRENT_RUNTIME_STATUS.txt`
- `pyproject.toml`
- `src/private_ai_terminal/__init__.py`

## 4. 数据库迁移

`N/A-TUI01-SCHEMA-UNCHANGED-0038`。继续使用现有 `cli_sessions.capability_manifest_json` 冻结合同。

## 5. 接口与数据契约

- `/api/cli-orchestrator/overview` 返回 TUI-01 策略版本和三个作用域 profile。
- 由 Chat Orchestrator 创建的 `cli_session.capability_manifest` 新增：
  - `manifest_policy_version`
  - `manifest_sha256`
  - `tui_contract`
- `tui_contract` 包含 profile、作用域、工作区绑定来源、实际 Runtime 操作、能力状态、明确拒绝项和安全断言。
- 低层公共 CLI 会话接口继续兼容，但其调用方字段只能进入非授权扩展，不能写入 TUI-01 受保护字段。

## 6. 测试命令与真实结果

本地隔离副本必须执行：

```text
python scripts/static_check.py
python scripts/check_format.py
python -m compileall -q src tests scripts
python -m pytest tests/test_v42_be_tui01_scope_manifests.py -q
python -m pytest tests/test_cli_m35_orchestrator.py -q
python -m pytest -q
```

最终数字记录在本阶段证据报告和事务包中。

## 7. 已知风险

- 低层旧 CLI session 不带 TUI-01 overlay，仍按原有 CLI 边界运行；它不能伪造 overlay，也不因此获得治理能力。
- 本阶段没有将控制面声明变成 Runtime 可执行操作；后续若实现必须单独经过 Permission Kernel 和事务阶段。
- 工作区绑定继续依赖 M35 的 Root 用户确认、Room metadata 和 Project tool settings。

## 8. 下一模块可依赖内容

- Root、Room、Project TUI scope profile 已有统一、可 Hash 校验的后端合同。
- 同一 Runtime 不再只靠显示 hint 区分权限。
- Room 和 Project 的禁止能力可以直接用于后续受限 TUI 或 Room 后端扩展测试。

## 9. 下一模块禁止假设的内容

- 不得把 Root 合同中的控制面声明当成 Runtime 已能创建 Room 或修改全局能力。
- 不得把 manifest 当作权限 token。
- 不得让 Room/Project profile 读取其他 Room 或外部路径。
- 不得假设命令执行、网络、预览、快照、最终 TUI 或具体 Room 已完成。

## 10. 冲突与保守处理

v4.2 文档列出的 Root TUI 能力包含高权限操作，但当前 Runtime 仅有受控工作区读取和 patch proposal。为避免伪造已实现能力，本阶段把治理能力标为 `control_plane_route_only`，把命令、运行、预览和快照明确标为不可用；Runtime 的真实允许操作始终以外层 `allowed_operations` 与冻结合同一致性核验为准。
