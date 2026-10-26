# V42-BE-SKILL-01-R1 交接

- 唯一源码基线：经三层校验并补齐采集器误排除的 `private_ai_terminal/media` 源码闭包后的 POST-MEDIA01。
- 目标数据库：`20260801_0038_v42_skill_contracts`。
- 后端版本：`0.34.0`。
- 新增表：`skill_definitions`、`skill_versions`、`space_skill_bindings`、`skill_runs`。
- 正式写入：Skill 定义、版本和挂载均通过 PERM-01 Pending Change；Room 不能管理全局 Skill 定义。
- 空间边界：Skill 只在绑定的同一 Space 可用；Root 挂载不向 Room 继承。
- 运行边界：准备运行时重新核对 `skill_runtime` 和每个能力步骤的注册、挂载、本轮启用与模型允许范围。
- 执行边界：仅冻结 `contract_only` 计划；`tool_execution_count=0`；没有步骤级 invocation，没有 Shell 或任意命令入口。
- 上下文边界：成功计划产生统一 Capability Result，初始为 `available`；只有用户显式 grant 且 Context Builder 明确选择后才进入上下文，并标记为流程合同而非工具输出。
- 明确未做：最终前端、视觉、完整交互、TUI 外观、具体 Room、AI 沙盒游戏 Room、真实 Skill 工具执行。
- Room 扩展：保留 `space_skill_bindings` 和 API 作为后续 Room 后端扩展接口，不提供具体 Room 实现。
