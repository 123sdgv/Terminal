# M09｜Context Builder 与不可变上下文记录｜交接说明

## 1. 完成项

- 新增迁移 `20260625_0008_m09_context_builder_records`。
- 新增 `context_build_records`、`context_build_record_items`、`context_source_status_records`。
- 新增 ContextBuildRequest、ContextBuildResult、标准来源与策略契约。
- 新增 ContextBuilderService，作为全系统唯一上下文入口。
- 支持 `recent_n`、`direct_truncate`、`summary_truncate`、`combined_truncate` 策略接口。
- 支持当前分支路径、当前消息版本解析。
- 旧消息版本记录为 `old_message_version_not_selected`。
- 支持 token budget，超预算项记录为 `over_token_budget`。
- 支持实际发送项、未发送项与原因记录。
- 支持 context badge summary：消息 30/40、来源数量、token、截断策略。
- 标准来源 Provider 接口位已建立；未实现来源显式返回 `not_implemented`。
- 外接模型请求公共核心记忆或私人 Notebook 在构建阶段 `permission_denied` 并写日志。
- 失败时不调用 Provider。
- Context record 保存 snapshot/hash，后续消息修改不改变旧记录。

## 2. 未完成项

- 不实现完整 Space/Object Memory。
- 不实现 Public Core Long-term Memory 检索。
- 不实现 Core AI Private Notebook 展开。
- 不实现 Reference Bridge。
- 不实现 Tool Result Provider。
- 不实现 Compression Layer 真调用。

## 3. 文件变更

新增：

- `src/private_ai_terminal/context_builder/__init__.py`
- `src/private_ai_terminal/context_builder/contracts.py`
- `src/private_ai_terminal/context_builder/service.py`
- `src/private_ai_terminal/repositories/context_repository.py`
- `src/private_ai_terminal/api/context_builds.py`
- `src/private_ai_terminal/db/migrations/m09_0008_context_builder_records.py`
- `tests/test_m09_context_builder.py`

修改：

- `src/private_ai_terminal/db/migrations/__init__.py`
- `src/private_ai_terminal/db/uow.py`
- `src/private_ai_terminal/api/app.py`
- `src/private_ai_terminal/services/health_service.py`
- `scripts/static_check.py`
- `tests/test_architecture_contracts.py`
- `tests/test_m02_health.py`
- `tests/test_m02_persistence.py`
- `tests/test_m03_space_tree.py`
- `tests/test_m04_model_instances.py`
- `tests/test_m05_provider_gateway.py`
- `tests/test_m07_audit_policy_pending.py`
- `docs/module_registry.md`
- `docs/project_state.md`

## 4. 数据库迁移

- 新增：`20260625_0008_m09_context_builder_records`
- 不改写 M02-M08 历史迁移。
- 不删除数据库代替迁移。

## 5. 接口与数据契约

构建上下文：

```http
POST /api/context-builds
```

读取不可变记录：

```http
GET /api/context-build-records/{record_id}
```

M09 第一版实现来源：

- `system_identity`
- `messages`

M09 第一版接口位来源：

- `space_memory`
- `object_memory`
- `public_core_memory`
- `private_notebook`
- `reference_bridge`
- `tool_results`
- `compression_layer`

## 6. 测试命令与真实结果

- `python scripts/check_format.py`：Format check passed.
- `python scripts/static_check.py`：Static check passed.
- `python -m compileall -q src tests scripts`：OK.
- `python -m pytest -q`：90 passed, 103 subtests passed.
- `python -m unittest discover -s tests -p "test_*.py"`：Ran 19 tests: OK.

## 7. 已知风险

- Token 计算为轻量估算，不是 provider tokenizer 精算。
- `summary_truncate` 与 `combined_truncate` 目前是接口与失败/回退边界，不调用 compression_worker。
- 未实现来源不会假装为空成功；被请求时显式记录 `not_implemented`，如为 required 则构建失败。

## 8. 下一模块可依赖内容

- 全系统唯一 ContextBuilderService。
- 当前分支与当前版本上下文解析。
- 不可变 context record、item、source status。
- 越权上下文构建拒绝。
- M08 核心调用已经强制经过 M09 Context Builder。

## 9. 下一模块禁止假设的内容

- 不要在房间中复制 Context Builder。
- 不要默认塞入全部历史或全部记忆。
- 不要让 compression_worker 决定权限。
- 不要让外接模型读取公共核心长期记忆或私人 Notebook。

## 10. 冲突与保守处理

M09 与 M08 同 session 交付，但保留独立迁移与文档。M08 调用链直接接入 M09，避免临时上下文表和后续返工。
