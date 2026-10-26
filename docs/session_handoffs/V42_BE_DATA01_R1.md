# V42-BE-DATA-01-R1 交接：Artifact Kernel 与会话书页后端基础

## 范围

- 数据库版本：`20260728_0025_v42_artifact_archive`
- 后端版本：`0.21.0`
- 新增不可覆盖 Artifact 版本和来源链。
- 新增会话书页后端列表、详情、版本、预览、复制正文和来源消息接口。
- 新增只生成冻结清单的 retention review，不执行删除。

## 安全边界

- 所有公开请求继续经过可信本地会话和 Root/Room ScopeGuard。
- 写接口必须提供 `X-Idempotency-Key`。
- 不接受 `private_notebook` 或 `core_ai_notebook` 作为来源类型。
- 列表和详情不返回正文；正文只在用户明确调用预览或复制接口时返回。
- 主机 `storage_ref` 不通过公开 API 返回。
- 日志只保存类型、大小、Hash 和链接 ID，不保存 Artifact 正文。
- 本阶段没有 purge API，不物理删除任何历史。

## 验收

- 空数据库升级和 M35 既有数据升级均通过。
- 有 Artifact 数据的最新迁移降级演练通过，原聊天数据保留。
- 版本 1、失败版本和后续版本同时保留。
- Room A 不能读取或修改 Room B Artifact。
- Retention review 在后续 Artifact 增加后仍保持原冻结 Hash。
