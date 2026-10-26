# V42-BE-DATA-01-R4 交接

- 后端版本：`0.23.0`
- 数据库版本：`20260728_0027_v42_retention_purge`
- 正式范围：Artifact 约半年检查日期、冻结 Review、显式事务 Purge、跨会话独立复制。
- Purge 前置条件：Review 已确认、快照未过期、Hash 一致、字面确认 `PURGE`。
- 原子性：所有 Artifact 正文清理在单个 SQLite immediate transaction 中；失败后不保留部分清理。
- 保留边界：聊天消息、消息版本、CTX、Reference Bridge Package 和会话本体不删除。
- 安全边界：日志只保存 ID、Hash、计数和状态，不保存被清理正文。
- 前端：未修改。
- Sidecar：未启用。
