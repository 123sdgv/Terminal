# M04｜模型实例与核心 AI 身份绑定 交接单

## 1. 完成项

- 新增正式迁移 `20260625_0003_m04_model_instances_core_ai_identities`。
- 新增 `model_instances` 表。
- 新增 `core_ai_identities` 表并 seed Gemini、GPT、Claude、Grok 四个核心身份槽位。
- 新增数据库枚举与约束：`system_identity_type`、`core_ai_binding`、`runtime_role`、`owner_scope_type`。
- 数据库约束保证只有 `system_identity_type = core_ai` 才能设置 `core_ai_binding`。
- 数据库唯一索引保证每个核心绑定最多只有一个启用中的默认模型实例。
- 新增 `ModelInstanceRepository` 与 `CoreAIIdentityRepository`。
- 新增 `ModelInstanceService`，统一处理实例创建、启用、禁用、默认切换、身份读取、能力计算。
- 新增模型实例与核心身份 API。
- 新增能力计算接口，接口只返回能力，不读取任何资源。
- 新增名称欺骗测试：名称或上游模型 ID 中出现 GPT、Claude、Gemini、Grok 不会授予核心权限。
- 新增非核心实例设置 `core_ai_binding` 的服务层和数据库双重拒绝测试。
- 新增 Claude 默认模型切换测试，确认核心身份、主线 key、主线 Space 与私人 Notebook Space 不变。
- 新增房间 Haiku 实例不能获得 Claude 核心能力测试。
- 新增审计事件测试。

## 2. 未完成项

- 不调用真实模型 Provider。
- 不实现 OpenRouter、自建中转、Ollama 或其他 Provider 客户端。
- 不实现房间外接 API 配置页。
- 不实现聊天、消息版本、对话分支、Context Builder、记忆检索、Notebook 页面系统或 Pending Change 运行流。
- 不实现 API Key 加密存储，只保留 `api_key_ref` 引用字段；真实密钥管理属于后续模块。

## 3. 文件变更

新增：

- `src/private_ai_terminal/db/migrations/m04_0003_model_instances_core_ai_identities.py`
- `src/private_ai_terminal/repositories/model_instance_repository.py`
- `src/private_ai_terminal/services/model_instance_service.py`
- `src/private_ai_terminal/api/model_instances.py`
- `tests/test_m04_model_instances.py`
- `docs/architecture/m04_model_instances_core_ai_identities.md`
- `docs/session_handoffs/M04_模型实例与核心AI身份绑定.md`
- `M04_TEST_RESULTS.txt`

修改：

- `src/private_ai_terminal/db/migrations/__init__.py`
- `src/private_ai_terminal/db/uow.py`
- `src/private_ai_terminal/api/app.py`
- `src/private_ai_terminal/services/health_service.py`
- `src/private_ai_terminal/__init__.py`
- `src/private_ai_terminal/web/static/index.html`
- `pyproject.toml`
- `tests/test_m01_runtime.py`
- `tests/test_m02_health.py`
- `tests/test_m02_persistence.py`
- `tests/test_m03_space_tree.py`
- `docs/project_state.md`
- `docs/module_registry.md`
- `README.md`

## 4. 数据库迁移

新增迁移：

```text
20260625_0003_m04_model_instances_core_ai_identities
```

新增表：

- `model_instances`
- `core_ai_identities`

新增索引：

- `model_instances_one_active_default_core_idx`
- `model_instances_identity_idx`
- `model_instances_owner_scope_idx`
- `core_ai_identities_current_model_idx`

降级策略：

- 仅用于隔离恢复演练；会删除 M04 新增表和索引，回到 M03 schema。
- 不改写 M02/M03 历史迁移。

## 5. 接口与数据契约

新增接口：

- `GET /api/model-instances`
- `POST /api/model-instances`
- `GET /api/model-instances/{model_instance_id}`
- `PATCH /api/model-instances/{model_instance_id}/enable`
- `PATCH /api/model-instances/{model_instance_id}/disable`
- `PATCH /api/model-instances/{model_instance_id}/enabled`
- `POST /api/model-instances/{model_instance_id}/make-default`
- `GET /api/model-instances/{model_instance_id}/capabilities`
- `GET /api/core-ai-identities`
- `GET /api/core-ai-identities/{core_ai_type}`

关键契约：

- 非 `core_ai` 实例不得设置 `core_ai_binding`。
- `core_ai` 实例必须设置 `core_ai_binding`。
- `make-default` 只能用于匹配绑定的核心 AI 实例。
- 能力计算不读取 Space、记忆、Notebook、日志正文或任何业务资源，只根据模型实例注册字段计算能力。
- M04 中 `can_invoke_provider` 永远为 `false`。

## 6. 测试命令与真实结果

最终真实结果以 `M04_TEST_RESULTS.txt` 为准。

已通过：

- `python -m pytest -q`
- `python scripts/check_format.py`
- `python scripts/static_check.py`
- `python -m compileall -q src tests scripts`
- `python -m unittest discover -s tests -v`

## 7. 已知风险

- `api_key_ref` 只是引用字段，不等于完整密钥管理；后续需要 SecretReferenceService 或等价密钥管理边界。
- 当前能力计算是 M04 静态能力计算，不是最终权限系统；后续仍需 PermissionService、Context Builder 和 Pending Change 共同兜底。
- `allowed_memory_layers` 作为配置字段保留，但 M04 不根据它授予核心记忆或 Notebook 能力。
- 当前不校验 `current_model_instance_id` 与 `core_ai_type` 的数据库级匹配关系；服务层负责默认切换一致性，测试覆盖主路径与越权路径。

## 8. 下一模块可依赖内容

- 可以依赖 `model_instances` 与 `core_ai_identities` 表存在。
- 可以依赖四个核心身份槽位已 seed。
- 可以依赖核心身份由 `system_identity_type + core_ai_binding` 显式决定。
- 可以依赖默认核心模型切换不会改变核心身份主线 key 和主线 Space。
- 可以依赖名称欺骗不会授予核心能力。
- 可以依赖模型实例启用、禁用、默认切换写入审计日志。
- 可以依赖能力计算接口只返回能力，不读取资源。

## 9. 下一模块禁止假设的内容

- 不得假设 M04 已能真实调用模型。
- 不得假设已有聊天表、消息表、消息版本表或对话分支表。
- 不得假设已有记忆卡、公共长期记忆向量检索、Notebook 页面系统或 Context Builder。
- 不得让房间外接模型绕过能力计算、权限系统或未来 Context Builder。
- 不得通过模型名、显示名、Provider 名、API Base URL 推断核心身份。
- 不得把 `allowed_memory_layers` 当成最终授权结果；最终授权仍应由权限系统和上下文构建结果决定。

## 10. 冲突与保守处理

- 总纲中模型实例字段较多，M04 只实现身份绑定、默认切换和能力计算所需字段；未来成本统计、真实调用、限额和密钥管理需要追加迁移。
- `core_ai_identities.current_model_instance_id` 可以为空，表示该核心身份槽位存在但暂未绑定可用默认模型。
- 非核心实例即使用户显示名称写成 Claude、GPT、Gemini 或 Grok，也保持非核心能力。
- M04 保守地把 `can_decide_permissions`、`can_decide_risk_level`、`can_apply_formal_write`、`can_promote_memory`、`can_decide_final_fact` 设为 `false`，等待后续权限和确认机制实现。
