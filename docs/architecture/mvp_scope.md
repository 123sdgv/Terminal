# M00 范围冻结：MVP / 第一版完整 / 后期

状态：冻结（Architecture Contract v1）

## 1. MVP（可靠内核可运行）

MVP 目标是本地电脑上验证秩序边界，不追求完整产品体验。

必须包含：

1. Python + FastAPI、SQLite、FTS5、本地文件夹、简单网页壳。
2. schema migration 机制、备份/导入/导出基础能力。
3. Space 树、Object 归属与一个示范房间。
4. 四个 Core AI 身份槽位与 Model Instance 显式绑定/切换。
5. 上游模型 ID、显示名、System Identity Type、Core AI Binding、Runtime Role 全链路记录。
6. 统一 Conversation/Message Version/Branch，支持用户与 AI 消息编辑、重答、截断、新对话且保留旧路径。
7. Context Builder、不可变 Context Build Record、Context Badge/详情的基础展示。
8. Space/Object Memory Card、候选状态、确认写入和基础记忆模式。
9. Public Core Memory 基础表与 BGE v1.5 配置位；完整向量检索可暂不实现。
10. 每个 Core AI 一个 Private Notebook 首页及日记/表格雏形；重要写入确认。
11. Pending Change、Permission Service、总日志、空间日志和错误日志基础能力。
12. Compression Worker 配置位、可替换槽位、调用日志；不要求完整压缩工作流。
13. API Key 仅用引用，禁止明文回显与日志泄露。

MVP 不包含：完整房间级外接 API 工作流、完整向量检索、高级 Notebook 编辑、MCP、Agent 或云同步。

## 2. 第一版完整（v1 完整能力）

在 MVP 上增加：

1. 记忆晋级、归档、冲突处理和完整审计。
2. 手动 Reference Bridge，支持 one-turn/session/persistent 生命周期。
3. 房间级外接 API 配置、作用域、允许记忆层、访问日志。
4. Creative Desk 的 DeepSeek 类外接模型示例或等价示范。
5. 外接模型产物生成第三人称摘要候选，经确认导出给 Core AI。
6. 上下文总结截断及与最近 N 条截断组合。
7. Context Build Record 可查看实际发送和未发送内容。
8. 消息版本与对话分支完整 UI。
9. Public Core Memory 的 BGE v1.5 向量化、检索与来源展示。
10. Private Notebook 多数据库、页面块、装修和修改日志。
11. Compression Worker 的 JSON 校验/一次修复/超时/降级与搜索结果压缩流程。
12. 模型实例启停、绑定切换、上游切换及对应日志。
13. 日志筛选、权限确认、正式变更失败回滚与可追踪错误。

## 3. 后期范围

仅在可靠内核和第一版完整验收后评估：

- Private Notebook 高级模板、搜索和长期整理习惯。
- 更复杂的向量检索、rerank 或独立向量数据库。
- PWA、移动端、云部署、多设备同步。
- MCP、Skill、复杂工具房。
- 群聊、文字游戏、像素空间、模型兴趣房。
- 更强自动化，但仍不得绕过身份、权限、确认、上下文与日志内核。

## 4. 明确排除

MVP 和第一版完整均不做：

- 自动付款、自动下单、敏感账号登录、复杂桌面控制。
- 大规模自主 Agent、自主醒来、常驻模型私聊或“生命感”系统。
- 外接模型长期人格、全局主线、Public Core Memory 或 Private Notebook 直读。
- Compression Worker 最终回答、权限/风险判断、正式写入和记忆晋级裁决。
- 云同步、MCP、Skill 或其他总纲外扩展的提前实现。

## 5. 防范围膨胀规则

任何后续任务若不属于当前层级，必须：

1. 标记为 `out_of_scope`；
2. 不在当前模块顺手实现；
3. 如确需改变范围，先新增 ADR 并更新本文件、模块注册和验收矩阵；
4. 不得以“接口先留好”为由实现未授权的业务流程。
