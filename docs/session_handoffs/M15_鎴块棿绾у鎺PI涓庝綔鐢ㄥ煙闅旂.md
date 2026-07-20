# M15｜房间级外接API与作用域隔离

本模块新增房间级外接 API 配置与作用域隔离。外接模型只能作为 room_external_model 或 tool_model，不能继承核心 AI 主线、公共核心长期记忆或任何核心 AI 私人 Notebook。

## 已实现

- 新增 `20260626_0013_m15_external_api_scopes` 迁移。
- 新增 `external_api_configs` 与 `external_model_outputs`。
- `model_instances` 新增 `allowed_object_ids`。
- 新增外接 API 配置服务、仓储、API 路由。
- 配置 create/update/enable/disable 进入 yellow pending_changes。
- Context Builder 对 room_external_model/tool_model 执行后端作用域校验。
- 外接模型硬拒绝 public_core_memory 与 private_notebook。
- 外接模型原始输出默认隔离，只能生成第三人称摘要候选。
- Context Badge 显示 system_identity_type、core_ai_binding、runtime_role 与外接作用域状态。

## 不做

- 不给外接模型长期主线。
- 不让外接模型读取公共核心长期记忆。
- 不让外接模型读取核心 AI 私人 Notebook。
- 不让外接模型原始输出直接进入核心 AI Context Builder。
- 不通过模型名、显示名、provider 名推断核心 AI 身份。
