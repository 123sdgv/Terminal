# M04｜模型实例与核心 AI 身份绑定

## 1. 模块目标

M04 在 M03 Space 树、Settings API、Prompt Version API 基础上，新增模型实例注册表与四个核心 AI 身份槽位。它解决的是“系统把一个可调用上游模型当成什么身份”的问题，而不是“怎样真实请求模型”。

本模块坚持显式绑定：`upstream_model_id`、`user_display_name`、`provider_name`、`api_base_url` 都不能决定核心身份。只有 `system_identity_type = core_ai` 且 `core_ai_binding` 明确为 `gemini`、`gpt`、`claude`、`grok` 之一时，实例才属于对应核心 AI。

## 2. 新增数据库实体

### 2.1 model_instances

`model_instances` 是所有未来可调用模型的注册记录。M04 不调用 Provider，只登记调用所需引用与系统身份边界。

关键字段：

- `provider_name`
- `api_base_url`
- `api_key_ref`
- `upstream_model_id`
- `user_display_name`
- `system_identity_type`
- `core_ai_binding`
- `runtime_role`
- `owner_scope_type`
- `owner_space_id`
- `owner_object_id`
- `enabled`
- `is_default_for_binding`
- `allowed_memory_layers`
- `allowed_tools`
- `capability_policy_json`
- `cost_profile_json`
- `metadata_json`

数据库约束：

- `system_identity_type` 只能是 `core_ai`、`room_external_model`、`compression_worker`、`tool_model`、`none`。
- `core_ai_binding` 只能是 `gemini`、`gpt`、`claude`、`grok` 或 `NULL`。
- `runtime_role` 只能是 M04 明确登记的运行角色。
- `owner_scope_type` 只能是 `global`、`app_room_scoped`、`cabinet_scoped`、`object_scoped`、`tool_scoped`、`one_turn_scoped`、`none`。
- 只有 `system_identity_type = core_ai` 才能设置 `core_ai_binding`；非核心实例设置该字段会被服务层和数据库双重拒绝。
- 启用且设为默认的核心实例，在同一个 `core_ai_binding` 下只能有一个。

### 2.2 core_ai_identities

`core_ai_identities` 固定 seed 四行：

- `core-ai-gemini`
- `core-ai-gpt`
- `core-ai-claude`
- `core-ai-grok`

每行代表一个长期核心身份槽位，不代表某个固定上游模型。`current_model_instance_id` 可以切换，但 `id`、`core_ai_type`、`mainline_identity_key`、`mainline_space_id`、`private_notebook_space_id` 保持不变。

## 3. 默认模型切换规则

当 Claude 核心从 `claude-4.5-sonnet` 切换到 `claude-4.6-sonnet` 时：

1. 两个实例都必须是 `system_identity_type = core_ai`。
2. 两个实例都必须是 `core_ai_binding = claude`。
3. 服务先清除 Claude 绑定下旧默认实例的 `is_default_for_binding`。
4. 服务把新实例启用并设为默认。
5. 服务更新 `core_ai_identities.current_model_instance_id`。
6. Claude 的 `mainline_identity_key = core_ai:claude` 不变。
7. 变更写入 `logs`，可审计。

这保证“同一核心身份更换底层模型”不会变成“新建另一个 Claude 主线”。

## 4. 名称欺骗防护

M04 不通过字符串识别身份。

以下实例即使名字包含 Claude，也不是 Claude 核心 AI：

```text
upstream_model_id = claude-4.5-haiku
user_display_name = Claude Haiku room helper
system_identity_type = room_external_model
core_ai_binding = NULL
runtime_role = creative_assistant
```

能力计算结果中，它不能：

- 进入 Claude 主线；
- 继承 Claude 主线；
- 读取公共核心长期记忆；
- 读取 Claude 私人 Notebook；
- 获得任何核心身份能力。

## 5. 能力计算接口

M04 新增能力计算接口，但只返回能力结果，不读取任何资源。

能力结果包括：

- 是否可进入核心主线；
- 是否可读取公共核心长期记忆；
- 是否可读取自身核心 AI 私人 Notebook；
- 是否可继承核心 AI 主线；
- 是否可作为房间外接模型；
- 是否可作为 compression worker；
- 是否可作为工具模型；
- 是否可生成压缩候选；
- 是否可准备用户可见最终回答；
- 是否可决定权限、风险等级、正式写入、记忆晋级、最终事实；
- 是否可调用 Provider。

M04 中 `can_invoke_provider` 永远为 `false`，因为本模块不实现模型请求。

## 6. API 契约

### model_instances

- `GET /api/model-instances`
- `POST /api/model-instances`
- `GET /api/model-instances/{model_instance_id}`
- `PATCH /api/model-instances/{model_instance_id}/enable`
- `PATCH /api/model-instances/{model_instance_id}/disable`
- `PATCH /api/model-instances/{model_instance_id}/enabled`
- `POST /api/model-instances/{model_instance_id}/make-default`
- `GET /api/model-instances/{model_instance_id}/capabilities`

### core_ai_identities

- `GET /api/core-ai-identities`
- `GET /api/core-ai-identities/{core_ai_type}`

## 7. 审计事件

M04 写入以下审计事件：

- `model_instance.create`
- `model_instance.enable`
- `model_instance.disable`
- `model_instance.default_switch`

事件进入既有 `logs` 表，不新增独立审计表。

## 8. 明确不做

M04 不做：

- 不调用 OpenRouter、Ollama、自建中转或其他 Provider；
- 不实现真实聊天；
- 不实现 Context Builder；
- 不实现记忆召回；
- 不实现 Notebook 页面系统；
- 不实现房间外接 API 配置页；
- 不让外接模型获得核心权限；
- 不通过模型名称、显示名称或 Provider 名称自动推断核心身份。

## 9. 回归不变量

M04 直接覆盖并回归以下不变量：

- A. 核心 AI 只有四类，身份由显式绑定决定。
- B. 同一核心身份可以更换上游模型而不改变主线身份。
- C. 房间外接模型与 compression worker 无核心权限。
- G. API Key 不明文泄露，业务表仅保存 `api_key_ref`。
- H. 重要模型实例变更有日志。
- I. 上层房间不能绕过统一服务层获得核心身份能力。

消息版本、Pending Change、Context Builder 的完整实现仍属于后续模块。
