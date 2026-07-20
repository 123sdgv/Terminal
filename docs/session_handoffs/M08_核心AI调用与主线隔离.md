# M08｜核心 AI 调用与主线隔离｜交接说明

## 1. 完成项

- 新增迁移 `20260625_0007_m08_core_ai_invocation_isolation`。
- 新增 `core_ai_invocation_records`，记录核心 AI 调用生命周期。
- 新增 `third_person_summary_slots`，预留用户确认后的第三人称摘要接口位。
- 新增 CoreAIResolver，核心身份只通过 `system_identity_type=core_ai` 与 `core_ai_binding` 显式解析。
- 新增 CoreAIInvocationService，统一串联 PolicyService、ContextBuilderService、ProviderGatewayService、消息落库、调用记录与审计日志。
- ProviderGatewayService 现在返回 `provider_invocation_record_id`；Provider 错误也通过安全 details 暴露该记录 ID。
- Provider 错误、超时、取消不会写入虚假的 assistant 完成消息。
- 新增 `/api/core-ai/identities`、`/api/core-ai/{core_ai_type}/current-model`、`/api/core-ai/{core_ai_type}/chat`。

## 2. 未完成项

- 不实现完整 Memory。
- 不实现 Notebook。
- 不实现 Reference Bridge。
- 不让外接模型进入核心主线。
- 不让模型名、Provider 名、显示名、上游模型 ID 决定核心身份。

## 3. 文件变更

新增：

- `src/private_ai_terminal/core_ai/__init__.py`
- `src/private_ai_terminal/core_ai/resolver.py`
- `src/private_ai_terminal/core_ai/invocation_service.py`
- `src/private_ai_terminal/repositories/core_ai_invocation_repository.py`
- `src/private_ai_terminal/api/core_ai.py`
- `src/private_ai_terminal/db/migrations/m08_0007_core_ai_invocation_isolation.py`
- `tests/test_m08_core_ai_invocation.py`

修改：

- `src/private_ai_terminal/db/migrations/__init__.py`
- `src/private_ai_terminal/db/uow.py`
- `src/private_ai_terminal/services/provider_gateway_service.py`
- `src/private_ai_terminal/services/health_service.py`
- `src/private_ai_terminal/api/app.py`
- `docs/module_registry.md`
- `docs/project_state.md`

## 4. 数据库迁移

- 新增：`20260625_0007_m08_core_ai_invocation_isolation`
- 不改写 M02-M07 历史迁移。
- 不删除数据库代替迁移。

## 5. 接口与数据契约

核心 AI 调用入口：

```http
POST /api/core-ai/{core_ai_type}/chat
```

成功响应包含：

- `request_id`
- `core_ai_type`
- `model_instance_id`
- `upstream_model_id`
- `user_message_id`
- `assistant_message_id`
- `core_ai_invocation_record_id`
- `context_build_record_id`
- `provider_invocation_record_id`
- `token_usage`
- `context_badge_summary`

失败时：

- Provider 错误只写 provider/core invocation/context/audit 记录。
- `assistant_message_id` 不会生成。

## 6. 测试命令与真实结果

- `python scripts/check_format.py`：Format check passed.
- `python scripts/static_check.py`：Static check passed.
- `python -m compileall -q src tests scripts`：OK.
- `python -m pytest -q`：90 passed, 103 subtests passed.
- `python -m unittest discover -s tests -p "test_*.py"`：Ran 19 tests: OK.

## 7. 已知风险

- 当前 Provider 真实外部 Key 未在沙箱中测试；验收依赖 fake provider。
- 核心调用已经接入 M09 Context Builder，但 M09 第一版只实现消息与系统身份来源。

## 8. 下一模块可依赖内容

- 四核心身份槽位。
- 核心身份显式解析。
- 核心调用生命周期记录。
- Provider invocation 业务关联。
- Provider 错误不落假 assistant 消息。

## 9. 下一模块禁止假设的内容

- 不得假设记忆召回已实现。
- 不得假设 Notebook 已实现。
- 不得绕过 ContextBuilderService 直接调用 Provider。

## 10. 冲突与保守处理

M08 与 M09 同 session 连续完成，但保留独立迁移与独立交接边界。M08 不建立临时上下文表，直接依赖 M09 Context Builder。
