# V42-BE-CAP-01-R1 隔离实现交接

- 日期：2026-07-30
- 正式基线：POST-PERM01 只读快照 `be244a6e05d4e8c1902bc40f77d228acdd94a74466dcbef2d59f3d490792a7c7`
- 开发位置：隔离副本
- 正式项目写入：0
- 正式数据库迁移：0
- 前端修改：0
- 生产 Sidecar：未启用

## 实现

1. 新增统一 `capability_registry`，明确能力类型、生命周期、风险、网络与确认要求。
2. 新增 `space_capability_bindings`；Root 的挂载不自动继承给 Room。
3. 新增 `turn_capability_selections`，本轮只能启用当前空间已经显式挂载且全局可用的能力。
4. 新增 `capability_effective_snapshots`，冻结 configured / mounted / turn_enabled / model_allowed / actual_called 计算。
5. 新增 `capability_invocations`，实际调用只能由内部 Adapter 创建；公开 API 无伪造调用收据入口。
6. 外接模型有效能力与 `allowed_tools` 求交集；显示名称、Provider 或角色槽位不授予能力。
7. 注册表和挂载写入统一进入 PERM-01，要求可信调用者和幂等键。
8. 实际调用只保存输入/输出 Hash 和安全形状元数据，不保存原始正文。
9. Seed 状态诚实区分 available、shell、disabled 和 production-ready；不把 Search/MCP/Media 壳声称为真实执行。

## 数据库

- 迁移：`20260730_0030_v42_capability_registry`
- 清洁库表数：100
- `PRAGMA integrity_check`：`ok`
- 新表：5
- 默认注册能力：10

## 测试边界

- CAP-01 专项红测：未修改基线 18 项全部失败。
- CAP-01 专项绿测：18 项全部通过。
- 完整逐文件结果由最终验证总账冻结。

## 禁止误判

- “已注册”不等于“已挂载”。
- “已挂载”不等于“本轮启用”。
- “本轮启用”不等于“实际调用”。
- `shell` 不等于真实 Provider/进程已经执行。
- CLI Runtime 可用不等于生产 Sidecar 已启用。
- CAP-01 不修改前端。
