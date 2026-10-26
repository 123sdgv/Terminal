# M00 验收矩阵

状态：冻结（Architecture Contract v1）

| 验收 ID | 要求 | 证据文件 | 自动检查 | 通过条件 |
|---|---|---|---|---|
| ACT-001 | 12 个必需术语有规范定义 | `terminology.md` | `test_required_terms_present` | 全部术语出现且 Core AI/Binding 明确显式绑定 |
| ACT-002 | 不把模型名、显示名、Provider、URL/Key 当身份 | `terminology.md`、`global_invariants.md`、ADR-0001 | `test_identity_is_explicit_not_name_based` | 五类非身份字段均写入禁止推断清单 |
| ACT-003 | 消息版本、分支、记忆、待确认、引用桥、实例启停、绑定切换状态机明确 | `state_machines.md` | `test_all_state_machines_present` | 七类状态机、关键 guard 和审计事件齐全 |
| ACT-004 | 任意模块能回答谁能读什么 | `permission_matrix.md` | `test_external_models_are_denied_core_memory_and_notebooks` | 外接/压缩对公共记忆和 Notebook 为 D |
| ACT-005 | 任意模块能回答谁能写什么、何时确认 | `permission_matrix.md`、`state_machines.md` | `test_formal_writes_use_pending_change` | 正式写入均经 Pending Change |
| ACT-006 | 任意模块能回答何时日志 | `permission_matrix.md`、`error_and_audit_conventions.md` | `test_audit_rules_and_names` | allow/confirm/deny 与关键操作均可审计 |
| ACT-007 | 有实体关系草图和服务边界 | `domain_model.md` | `test_domain_services_and_no_ui_db_bypass` | 核心聚合、服务、强制调用链齐全，UI/Room 不直连 DB |
| ACT-008 | 错误码规则稳定 | `error_and_audit_conventions.md`、manifest | `test_error_code_pattern_and_examples` | 格式 `PTA-DOMAIN-NNNN`，核心错误码匹配 |
| ACT-009 | 审计事件命名稳定 | `error_and_audit_conventions.md`、manifest | `test_audit_rules_and_names` | 格式 `domain.entity.action.vN`，示例匹配 |
| ACT-010 | MVP/第一版完整/后期范围冻结 | `mvp_scope.md` | `test_scope_tiers_and_exclusions` | 三层范围及明确排除存在 |
| ACT-011 | 每条底层铁律有测试不变量 | `global_invariants.md`、manifest | `test_all_57_invariants_are_mapped` | INV-001 到 INV-057 连续且各映射铁律号 |
| ACT-012 | 全局强制回归 A–I 被覆盖 | `global_invariants.md` | `test_global_regression_a_to_i_present` | A–I 九项均出现 |
| ACT-013 | ADR 模板和首个架构决定存在 | `docs/adr/` | `test_templates_and_adr_present` | ADR-0001 与模板必填段落齐全 |
| ACT-014 | 模块交接模板和 M00 交接存在 | `docs/session_handoffs/` | `test_templates_and_handoff_present` | 交接必填十项齐全 |
| ACT-015 | 项目状态和模块注册更新 | `project_state.md`、`module_registry.md` | `test_project_tracking_docs_present` | M00 状态、缺失仓库事实、迁移状态明确 |
| ACT-016 | M00 不实现后续业务与数据库 | 全包 | `test_no_database_migrations_or_business_code` | 无 migration/sql/app 业务实现，迁移标记为 none |
| ACT-017 | 文档中不含 待办标记/pass/固定演示占位冒充完成 | 全包（模板除外允许 `<填写>`） | `test_no_forbidden_implementation_placeholders` | 非模板文件无禁止占位 |
| ACT-018 | 不泄露 API Key | 全包 | `test_no_secret_like_values` | 无疑似真实密钥、Bearer token、私钥块 |

## 人工验收场景

1. 给出一个名为 `claude-4.5-haiku` 的 `room_external_model`，矩阵必须明确其不能读 Claude Notebook 或 Public Core Memory。
2. 给出 Claude binding 的底层实例 A→B 切换，状态机必须保持 Claude 主线并在失败时回滚 A。
3. 编辑旧用户消息并重答，文档必须要求保留原用户版本、旧回复、新用户版本和新回复。
4. 外接模型建议修改 HTML，必须先生成 Pending Change，经用户确认、幂等应用并写总日志/空间日志。
5. Compression Worker 输出 `status=active` 或 `must_not_export_raw=false`，系统必须覆盖、拒绝或降级，绝不能正式写入。


## M15｜房间级外接 API 与作用域隔离

已新增 external_api_configs、external_model_outputs、模型实例 allowed_object_ids、房间/对象级外接模型作用域校验、外接模型输出隔离与第三人称摘要候选导出。外接模型仍不得读取 public_core_memory 或任何核心 AI 私人 Notebook，且不得因上游模型名称继承核心 AI 权限。

## V42-BE-MEDIA-01-R1｜可信 Media Provider

| 验收 ID | 要求 | 自动证据 | 通过条件 |
|---|---|---|---|
| MEDIA01-001 | 可信媒体任务只能由服务器内部 Provider Adapter 执行 | `test_trusted_provider_freezes_result_requires_explicit_grant_and_same_turn_context` | 生成 Capability Invocation 与冻结结果，客户端结果体不被信任 |
| MEDIA01-002 | 媒体二进制不得写入 SQLite 或直接进入模型上下文 | `test_upload_asset_content_is_server_owned_outside_database` | 文件由服务器所有路径保存，数据库只保存引用、大小与 SHA256 |
| MEDIA01-003 | 搜索式“最近成功结果”不得用于媒体上下文 | Context Builder 专项测试 | 必须显式指定 task ID，并核对同一 Space、Turn、模型与结果 Hash |
| MEDIA01-004 | Provider 网络端点和身份必须固定 | HTTP JSON Adapter 专项测试 | 远程只允许 HTTPS；响应身份必须与 Adapter 匹配 |
| MEDIA01-005 | 失败执行不得产生可授权上下文结果 | `test_provider_failure_closes_invocation_without_context_result` | Invocation 标记失败，结果和可信 task 不落地 |
