# M00 全局可测试不变量

状态：冻结（Architecture Contract v1）

每条底层铁律一对一映射为一个不变量。后续模块必须把相关不变量转成自动测试；不能只在 UI 文案中体现。

## 1. 全局强制回归 A–I 映射

| 回归项 | 对应不变量 | 最低测试类型 |
|---|---|---|
| A. 核心 AI 只有四类，显式绑定 | INV-001, INV-046–INV-051, INV-057 | 枚举/授权/模糊字符串 |
| B. 同一核心身份可换模型 | INV-011, INV-052 | 绑定切换集成/回滚 |
| C. 外接与压缩无核心权限 | INV-003–INV-010, INV-019, INV-053–INV-055 | 越权拒绝 |
| D. 编辑与重答保留旧版本/分支 | INV-025–INV-029, INV-031 | 持久化/分支集成 |
| E. 正式写入走待确认变更 | INV-023, INV-032, INV-033, INV-035, INV-037 | 事务/幂等/权限 |
| F. 上下文可追溯 | INV-013–INV-018, INV-024, INV-056 | Context Record schema/integration |
| G. API Key 不泄露 | INV-048 与错误/审计敏感规则 | secret redaction/日志扫描 |
| H. 重要操作有总日志与空间日志 | INV-041 | 审计集成/失败关闭 |
| I. 上层房间不能绕过统一内核 | INV-042, INV-045 | 依赖架构/接口契约 |

## 2. 57 条铁律映射

| 不变量 | 铁律 | 冻结断言 | 可执行验收判定 |
|---|---:|---|---|
| INV-001 核心身份枚举固定 | 1 | Core AI 类型集合必须严格等于 gemini/gpt/claude/grok。 | 枚举外值创建或绑定返回 PTA-IDENTITY-1001。 |
| INV-002 Grok 接入约束 | 2 | MVP/第一版的 Grok 核心实现必须通过已登记的 OpenRouter Provider 配置。 | 绑定 Grok 时 Provider 非 OpenRouter 的配置在该版本范围被拒绝或显式标记未支持。 |
| INV-003 非核心品牌不自动升级 | 3 | DeepSeek、Minimax、GLM、Qwen、本地模型默认不得成为 Core AI。 | 仅模型名含这些品牌且无显式 core_ai 绑定时，身份保持非核心。 |
| INV-004 非核心存在形式受限 | 4 | 非核心模型只能是 room_external_model、compression_worker、tool_model 或 none。 | 非核心实例申请主线/Notebook 权限被拒绝。 |
| INV-005 外接模型无全局主线 | 5 | Room External Model 不得拥有或延续全局主线。 | 其会话检索只命中 owner scope，跨房间主线请求返回 403。 |
| INV-006 外接模型无私人长期记忆 | 6 | Room External Model 不得拥有 Private Notebook 或模型私人长期记忆。 | 创建 notebook_owner=external_model 被数据库/服务拒绝。 |
| INV-007 外接模型无公共记忆默认读取权 | 7 | Room External Model 读取 Public Core Memory 必须永远拒绝，而非可确认。 | 权限矩阵结果为 deny，并产生 permission.access.denied.v1。 |
| INV-008 外接模型无 Notebook 读取权 | 8 | Room External Model 读取任意 Core AI Private Notebook 永远拒绝。 | 所有 notebook read API 对 external actor 返回 PTA-NOTEBOOK-1001。 |
| INV-009 压缩层不是最终回答模型 | 9 | Compression Worker 不得产生面向用户的最终 assistant reply。 | 最终回复提交者为 compression_worker 时服务拒绝。 |
| INV-010 压缩层无裁决权 | 10 | Compression Worker 不得决定权限、风险、正式写入、记忆晋级或最终事实。 | 其输出中的 decision/risk/active/apply 字段被忽略或拒绝，并记录降级/违规。 |
| INV-011 主线只由同一核心身份延续 | 11 | 当前 Core AI 只读取同一 core_ai_binding 主线。 | 切换上游实例但 binding 相同时可续；binding 不同时原始消息不可入上下文。 |
| INV-012 跨模型内容仅第三人称摘要 | 12 | 其他模型内容进入当前核心上下文前必须是用户确认的第三人称摘要。 | 原始跨模型消息 ID 进入 context build 时测试失败；已确认摘要可通过。 |
| INV-013 AI 不默认全知 | 13 | Context Builder 只发送显式策略选择的最小上下文。 | 未列入 messages_used/memories_used/reference 的内容不得出现在 payload。 |
| INV-014 上下文可查看 | 14 | 每次 AI 回复必须有可查询的 Context Build Record。 | assistant 消息缺 context_build_record 外键/关联时提交失败。 |
| INV-015 Context Badge 强制存在 | 15 | 每条 AI 回复必须可渲染 Context Badge。 | API 返回 assistant message 时必须含 context_record_id 和 badge summary。 |
| INV-016 上下文详情字段完整 | 16 | 详情必须含消息、Space/Object 记忆、公共记忆、Notebook、token、时间、截断与压缩层字段。 | 契约测试验证必填字段，缺一失败。 |
| INV-017 上下文条数可配置且可追踪 | 17 | 用户可设 N，记录实际使用数和最大数。 | actual<=configured，且两者写入记录。 |
| INV-018 局部记忆可见 | 18 | Space/Object Memory Card 的标题、摘要、ID和发送粒度可在上下文详情查看。 | 每个发送卡片都有可追踪记录。 |
| INV-019 公共记忆只给核心 AI | 19 | Public Core Memory 只允许显式绑定的 Core AI 读取。 | 非 core_ai actor 全部 deny。 |
| INV-020 公共记忆 embedding 契约 | 20 | 第一版公共记忆默认 embedding 配置必须支持 BGE v1.5。 | 配置注册与 context record 记录 embedding_model。 |
| INV-021 每个核心身份独有 Notebook | 21 | 四个 Core AI 槽位各自最多且至少一个逻辑 Private Notebook。 | 唯一约束 core_ai_type，初始化/迁移测试验证四槽。 |
| INV-022 核心 AI 不跨 Notebook | 22 | Core AI 只能读取与自身 binding 相同的 Notebook。 | binding!=notebook.core_ai_type 时 deny。 |
| INV-023 Notebook 重要操作确认 | 23 | 重要长期判断、重要页删除、晋级公共记忆必须 Pending Change。 | 无 approved pending_change 的写入事务回滚。 |
| INV-024 截断策略四态可表达 | 24 | 系统必须表达 none/truncate/summary/truncate_plus_summary。 | 枚举契约测试覆盖四态并记录实际策略。 |
| INV-025 用户消息可编辑 | 25 | 所有统一聊天页面必须通过 ConversationService 创建用户消息新版本。 | 编辑后版本数+1，旧内容不变。 |
| INV-026 AI 消息可编辑 | 26 | 用户可编辑 AI 消息并标记 user_edited_assistant_message。 | 新版本标志和审计事件存在。 |
| INV-027 编辑不覆盖旧内容 | 27 | 任何消息编辑都不得 UPDATE 旧 version 内容。 | 持久化前后旧版本哈希一致。 |
| INV-028 重答不覆盖旧回复 | 28 | AI 重答创建新 assistant branch/reply，旧回复保留。 | 旧 message/version 仍可查询。 |
| INV-029 编辑前和重答前内容保留 | 29 | 编辑与重答组合必须保留原用户版本、旧回复、新用户版本和新回复。 | 集成测试断言四个节点/版本可达。 |
| INV-030 消息统计完整 | 30 | 每条消息记录时间戳、token 数和文字数；未知 token 也需显式状态。 | 字段非缺失，未知值使用 null+reason 而非静默 0。 |
| INV-031 聊天支持截断和新对话 | 31 | 统一聊天组件必须提供从指定消息截断/开启新对话的服务命令。 | 命令创建分支/会话且原记录不删除。 |
| INV-032 长期记忆写入确认 | 32 | 长期 Memory Card 激活或重要更新必须批准 Pending Change。 | 绕过确认返回 PTA-MEMORY-1001。 |
| INV-033 正式修改确认 | 33 | HTML、文档、计划、Prompt、API、权限等正式变更必须批准 Pending Change。 | 直接 mutation API 被拒绝。 |
| INV-034 跨空间只用引用桥 | 34 | 跨 Space 读取必须有有效 Reference Bridge。 | 无桥或桥不匹配时 deny。 |
| INV-035 引用不自动回写 | 35 | Reference Bridge 默认 suggest_only，读取授权不等于写权限。 | 回写无独立 pending_change 时拒绝。 |
| INV-036 外接产物不自动外流 | 36 | External Model 原始产物不得自动进入 Core AI 上下文。 | context source 为 raw_external_output 时拒绝。 |
| INV-037 外接导出需确认摘要 | 37 | 外接产物给 Core AI 前必须生成第三人称摘要并经用户确认。 | 仅 approved summary artifact 可被 Context Builder 选入。 |
| INV-038 候选记忆状态强制 | 38 | Compression Worker 输出 candidate_memory 的 status 必须强制为 candidate。 | 输入 active 后持久化仍为 candidate并记录违规。 |
| INV-039 原始外流标志强制 | 39 | Compression Worker/外接输出的 must_not_export_raw 必须强制 true。 | 输入 false 被覆盖为 true。 |
| INV-040 压缩层失败降级 | 40 | 超时、非法 JSON、active、think 或编造检测必须触发降级。 | 每种故障测试产生 fallback event，原输出不进入最终上下文。 |
| INV-041 重要行为全部审计 | 41 | 模型、记忆、Notebook、工具、上下文、确认、变更、编辑、重答、截断、新对话、外接与压缩调用都写日志。 | 集成测试逐类验证成功/失败/拒绝事件。 |
| INV-042 上层房间不能破坏内核 | 42 | Room Runtime/UI 只能调用统一服务，不得直连受保护仓储。 | 架构测试扫描依赖方向并阻止 UI/room 导入 repository/db。 |
| INV-043 第一版本地优先 | 43 | MVP 必须能在本地电脑运行，不依赖强制云服务。 | 离线启动测试不要求 Cloudflare/Supabase。 |
| INV-044 第一版秩序优先 | 44 | MVP 不实现自主生命感或大规模 Agent。 | 范围清单和模块注册不得把这些标为已实现依赖。 |
| INV-045 新房间接统一内核 | 45 | 任何新 Room 必须接 Space/Memory/Reference/Log/Permission/Context Builder/Message Version。 | Room 注册契约缺任一能力声明时拒绝注册。 |
| INV-046 上游模型 ID 非身份 | 46 | upstream_model_id 不能决定 system_identity_type/core_ai_binding。 | 同模型 ID 可建不同角色实例，权限结果不同。 |
| INV-047 Provider 非身份 | 47 | provider_name 不能决定 Core AI 身份。 | 相同 Provider 的未绑定实例无核心权限。 |
| INV-048 URL和Key非身份 | 48 | API Base URL/API Key 引用不能决定 Core AI 身份。 | 共享 URL/Key 的不同实例按显式绑定隔离。 |
| INV-049 显示名非身份 | 49 | user_display_name 不能用于权限判断。 | 将显示名改为 Claude/GPT 不改变权限。 |
| INV-050 品牌字符串不授予身份 | 50 | 模型名含 Gemini/GPT/Claude/Grok 不自动获得 Core AI。 | 字符串模糊测试全部保持非核心。 |
| INV-051 核心身份必须显式绑定 | 51 | 只有用户显式设置 core_ai + binding 才能进入主线。 | 无确认绑定的实例 main_chat 请求被拒绝。 |
| INV-052 同身份换模型主线不变 | 52 | 同一 binding 切换上游实例保持主线和 Notebook 身份。 | 切换后历史按 binding 可达，实例 ID 仅用于调用审计。 |
| INV-053 核心品牌外接实例仍非核心 | 53 | 使用核心品牌模型的 room_external_model 不继承核心权限。 | Claude/GPT 系外接实例公共记忆/Notebook读取均 deny。 |
| INV-054 压缩层由角色定义 | 54 | 压缩层权限由 system_identity_type/runtime_role 决定而非品牌。 | 不同品牌 compression_worker 获得相同受限权限。 |
| INV-055 轻量模型不因承担压缩而升权 | 55 | 本地、Haiku、mini 或便宜模型承担压缩任务时不获 Core AI 权限。 | 角色切换为 compression_worker 后所有核心读取为 deny。 |
| INV-056 Badge 显示身份五元组 | 56 | Context Badge/详情必须显示 upstream_model_id、user_display_name、system_identity_type、core_ai_binding、runtime_role。 | API schema 五字段必填，null binding 显式显示无。 |
| INV-057 系统角色优先于真实名称 | 57 | 所有授权入口以显式模型实例角色为唯一身份事实。 | 权限代码不得调用名称匹配函数；契约/静态测试禁止此依赖。 |

## 3. 测试实施规则

1. **默认拒绝**：未知角色、未知资源层或未知操作必须 deny，不能默认为 allow。
2. **双层验证**：关键不变量同时在服务层和数据库约束/事务层实现；UI 校验不算安全边界。
3. **负路径优先**：权限测试必须覆盖名称伪装、跨 Space/Object、跨 Notebook、过期引用桥、未确认写入和审计失败。
4. **历史不可变**：版本、分支、Context Build Record 与审计事件必须验证重启后仍可追溯。
5. **失败关闭**：权限、审计、确认或迁移校验失败时，正式操作不得继续。
6. **密钥扫描**：测试日志、错误、Context Record、导出包中不得出现真实 API Key 或认证头。
7. **范围门禁**：后续模块注册必须声明它覆盖和回归的 INV 编号。
