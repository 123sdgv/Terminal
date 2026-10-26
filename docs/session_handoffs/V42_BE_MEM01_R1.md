# V42-BE-MEM-01-R1 隔离实现交接

- 日期：2026-07-31
- 正式基线：POST-CAP01 只读快照 `db7ee19883a9f77732b9cd68cb361efad9ef3598a34b0612e4cba85e8c8deda0`
- 开发位置：隔离副本
- 正式项目写入：0
- 正式数据库迁移：0
- 前端修改：0
- 生产 Sidecar：未启用

## 实现

1. 新增 permission-first Memory Recall：先按模型身份、持久化 owner scope 和 Space/Object 边界过滤，再评分排序。
2. 新增版本化评分配置、Recall Run、候选排名、scoring_breakdown、未发送原因和 Context Build 绑定。
3. 写入时最多返回 3 条摘要关联候选，不自动建立边、不自动合并、不把 derived 当事实。
4. Context Builder 的本地 Space/Object 记忆保存 recall_run、排名、召回通道、评分分解与降级原因；实际发送后记录 activation。
5. 新增手动 Timeline Digest：保存来源快照、生成者、stale 状态和“不使用”归档；Digest 始终是 derived，不是事实源。
6. 新增 Future Hook 候选：只生成提醒候选，不启用调度器，不发送通知，不执行外部动作，不自动写正式记忆。
7. 新增 Activation/Decay：只改变 active/fading/archived/protected 主动浮现资格，不物理删除。
8. 新增 Recall Debug 后端合同；所有按 ID 的 Timeline、Hook、Decay 和 Top-3 路由在读取/修改前执行作用域检查。
9. Decay、Timeline 与 Future Hook 的公开正式写路由全部进入 PERM-01 Pending，要求作用域幂等键；确认前数据库不发生目标变更，确认后由统一事务应用并冻结复核。
10. 外接模型必须匹配持久化 Room/Object owner scope，并且只能读取显式 `allowed_memory_layers`；compression/tool/none 默认不获得通用记忆召回。
11. 当前没有真实 query embedding runtime；semantic_score 不伪造，明确记录 embedding 降级并使用关键词、元数据、时间、重要度、激活和边关系。

## 数据库

- 迁移：`20260731_0031_v42_memory_recall`
- 清洁库表数：104
- 新表：4
- 默认评分配置：`mem-recall-v1`

## 禁止误判

- 召回得分不等于读取权限。
- 手动选择不绕过权限。
- activation 不代表更真实。
- edge 不授予跨空间读取。
- timeline/future hook/digest 不自动成为正式事实。
- archived 不等于删除。
- “embedding 降级”不等于已经执行向量检索。
- 本阶段未修改前端、未启用定时器和生产 Sidecar。
