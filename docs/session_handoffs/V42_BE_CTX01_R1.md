# V42-BE-CTX-01-R1 隔离实现交接

- 日期：2026-07-31
- 正式基线：POST-KEY01 只读快照 `3ee414aaa034ef8b3ee7ab5318e1708148fadf7159dbd6d8a4de771af3fa0ee3`
- 开发位置：隔离副本
- 正式项目写入：0
- 正式数据库迁移：0
- 前端修改：0
- 生产 Sidecar：未启用

## 实现

1. 新增 `capability_context_results`，每个结果唯一绑定一个成功的 `capability_invocation`。
2. 结果正文与结构化上下文以 canonical SHA256 冻结；同一 invocation 只能幂等登记同一结果，不能事后替换。
3. 可信结果登记只提供内部 Service，不提供公共创建 API；客户端不能把自报正文伪装为 Provider/Runner 输出。
4. 用户可对已有结果执行显式 `grant-context` 或 `revoke-context`；该状态只表示允许作为上下文候选，不扩大文件、网络、Notebook、记忆或 OS 权限。
5. Context Builder 新增 `tool_results` source，只接受本轮显式 result id，并强制同一 Space、Turn、成功收据、模型绑定兼容、授权状态和 Hash 复核。
6. 没有 result id 时返回空集；不按时间自动选择“最近成功结果”。
7. 实际发送的结果在 CTX 中冻结 result id、invocation id、capability key、原来源、Space、Turn、输入/输出 Hash 和 context Hash。
8. 保留旧工具 source 作为兼容路径；本阶段不把 Search/MCP/Media shell 的客户端自报结果标成可信统一结果。

## 数据库

- 迁移：`20260731_0032_v42_capability_context_results`
- 清洁库表数：105
- `PRAGMA integrity_check`：`ok`
- 新表：1
- 可逆降级：删除 0032 后保留 0031 Memory Recall 数据；重新升级恢复 0032。

## 验证

- 基线相关测试：59 passed。
- 新增 CTX-01 专项：4 passed。
- 迁移/架构专项：92 passed，112 subtests passed。
- 全仓分段：399 passed，1 skipped（非 Windows 环境跳过真实 CurrentUser DPAPI）。
- `python -m compileall -q src tests scripts`：通过。
- 静态/格式检查：未新增失败；仅复现 POST-KEY01 基线既有问题。

## 禁止误判

- `granted` 不等于授予新的工具或系统权限。
- capability invocation 成功不等于结果自动进入上下文。
- 结果存在不等于本轮已选择。
- 旧工具 source 仍存在不等于已完成全部 Adapter 迁移。
- Search/MCP/Media shell 不等于真实 Provider/Runner。
- 本阶段未修改前端、未启用生产 Sidecar、未触碰正式项目或正式数据库。
