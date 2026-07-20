# NEW SESSION HANDOFF｜v3.12 M24

当前基线：v3.12 M24 模型切换摘要。

## 已完成

- M00-M16、M20-M21：本地内核、权限、记忆、Notebook、Reference Bridge、外接模型作用域、Compression Worker、备份导入导出和集成验收。
- M22：simple UI shell。前端只是功能入口壳，不是最终 UI。
- M23：供应商分组、供应商配置、模型列表缓存、模型角色槽位、模型角色分配。
- M24：确认式第三人称模型切换摘要桥。

## M24 关键边界

- M24 不新增数据库迁移，复用 `third_person_summary_slots`。
- 候选摘要必须确认后才可进入上下文。
- Context Builder 新增 `model_switch_summary` source。
- 只有 `core_ai` 目标模型可读取 `model_switch_summary`。
- 外接模型、工具模型、compression_worker 不能读取模型切换摘要。
- 目标核心 AI 不能直接读取其他核心 AI 原始 assistant 消息；这些消息仍被排除为 `other_core_ai_raw_message`。

## 主要文件

- `src/private_ai_terminal/services/model_switch_summary_service.py`
- `src/private_ai_terminal/api/model_switch_summaries.py`
- `src/private_ai_terminal/context_builder/contracts.py`
- `src/private_ai_terminal/context_builder/service.py`
- `src/private_ai_terminal/core_ai/invocation_service.py`
- `tests/test_m24_model_switch_summaries.py`
- `docs/session_handoffs/M24_模型切换摘要.md`
- `CHANGELOG_M24.md`

## 验证结果

- `python scripts/static_check.py`：通过。
- `python scripts/check_format.py`：通过。
- `python -m pytest -q`：166 passed, 1 warning, 112 subtests passed。
- `python -m compileall -q src tests scripts`：通过。
- `python -m unittest discover -s tests -p "test_*.py"`：通过。

## 下一步建议

继续 M25：Project、文件与 Canvas 后端。继续保持后端功能优先，前端只做占位入口。M25 不要开始最终 UI 精修。
