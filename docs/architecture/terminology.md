# M00 术语表

状态：冻结（Architecture Contract v1）
规范词：**必须**表示强制要求，**不得**表示禁止要求，**可以**表示可选实现。

## 身份与运行

### Core AI（核心 AI）
系统中的长期身份槽位，仅允许 `gemini`、`gpt`、`claude`、`grok` 四类。Core AI 可以延续自己的主线、读取公共核心长期记忆，并读取与自身 `core_ai_binding` 一致的 Private Notebook。Core AI 身份由显式绑定决定，不由上游模型名、显示名、Provider、URL 或 API Key 决定。

### Model Instance（模型实例）
系统实际调用和审计的最小模型单位。至少包含 Provider、API Base URL、API Key 引用、上游模型 ID、用户显示名称、System Identity Type、Core AI Binding、Runtime Role、所有者范围与启停状态。相同上游模型在不同权限或角色下必须使用不同实例，或在不可变调用记录中明确区分角色。

### System Identity Type（系统身份类型）
模型实例在系统内的身份类别，冻结取值为：

- `core_ai`
- `room_external_model`
- `compression_worker`
- `tool_model`
- `none`

该字段是授权决策的输入之一；模型名称字符串不得参与身份授予。

### Core AI Binding（核心 AI 绑定）
将 `system_identity_type=core_ai` 的模型实例显式绑定到一个长期身份槽位。冻结取值为 `gemini | gpt | claude | grok | null`。非 `core_ai` 实例的值必须为 `null`。切换同一槽位的底层模型实例，不得改变主线身份。

### Runtime Role（运行角色）
模型实例在一次调用或配置中的任务角色，例如 `main_chat`、`creative_assistant`、`html_code_helper`、`document_summary`、`search_compressor`、`title_generator`、`memory_candidate_generator`、`system_organizer`。Runtime Role 约束本轮行为，但不能提升 System Identity Type 的权限。

### System Protocol（系统协议）
由后端按版本生成并绑定 Hash 的模型调用上层协议，固定声明持久化身份、可见与不可见内容、同 Space/同 Turn 有效能力、正式写入和副作用闸门、跨模型摘要规则、Private Notebook 隔离与真实性要求。System Protocol 不是 Prompt 权限提升机制；用户可编辑的 `system_task_guidance` 只能作为版本化、同 Space、非权威的任务指导附加在强制协议之后，并必须在 Context Build Record 中冻结策略版本、Prompt 版本与内容 Hash。Root 指导不得向 Room 自动继承。

## 空间与内容

### Space（空间）
树状系统中的统一容器，可表示根、核心区、应用房间、柜子、项目、文档或系统区域。Space 是权限、日志、记忆和引用的主要作用域。父空间权限不得被子房间绕过。

### Object（对象）
Space 内被独立管理的具体工作对象，例如 OC、文档、HTML 项目、世界观或任务组。Object 必须隶属于一个 Space；对象级数据默认不得被其他对象读取。

### Worldbook Entry（世界书条目）
Room、Project 或 Object 所有的稳定背景规则条目。内容采用不可变版本，触发采用后端确定性关键词规则；实际进入模型上下文时必须由 Context Builder 冻结 entry/version、命中词、优先级、token 与内容 Hash。Worldbook Entry 不是公共核心长期记忆、Private Notebook 或权限主体，Root 不作为其 owner，也不得向 Room 自动继承。

### Memory Card（记忆卡片）
Space/Object 局部记忆和公共核心长期记忆的最小正式卡片外壳。状态至少支持 `candidate`、`active`、`archived`、`deprecated`、`conflicted`。候选转正式必须经过 Pending Change 与用户确认。Private Notebook 不得简化成 Memory Card 集合。

### Private Notebook（核心 AI 私人 Notebook）
每个 Core AI 独占的页面/数据库/块式私人空间。仅对应 Core AI 与用户本人可按规则读取；其他 Core AI、Room External Model、Compression Worker 和 Tool Model 均不得直接读取。重要长期判断、重要页面删除或向公共记忆晋级必须确认。

### Reference Bridge（引用桥）
两个 Space/Object 之间的授权引用关系。引用桥只授予指定方向、粒度、时限和主体的读取权；不合并记忆、不自动回写、不自动更新，也不让外接模型自动可见。

## 可追溯与写入

### Context Build Record（上下文构建记录）
每次模型请求前，由 Context Builder 产生的不可变快照记录，描述实际发送与未发送的消息版本、记忆、Notebook 引用、引用桥、工具结果、模型实例身份字段、截断策略、token、时间和压缩层参与情况。后续源数据变化不得改写历史记录。

### Pending Change（待确认变更）
所有正式写入的统一闸门。AI、外接模型、Compression Worker 或工具只能提出变更；系统在用户确认后才可应用。记录必须包含目标、补丁/前后值、风险等级、提出者、确认者、状态、幂等键、应用结果和审计关联 ID。

## 术语约束

1. `upstream_model_id != system_identity_type != core_ai_binding`。
2. `user_display_name` 只用于展示，不能用于授权。
3. `compression_worker` 是系统角色，不是特定模型品牌。
4. “正式写入”包括但不限于记忆、Notebook 持久页面/块/装修、HTML/文档正文、任务计划、Prompt、API 配置、权限配置和持久引用桥。模型或工具只能提出 Pending Change；用户直接手工编辑本身视为明确确认。
5. 任意房间调用模型前必须经过统一 Context Builder、Permission Service 和 Audit Service。
