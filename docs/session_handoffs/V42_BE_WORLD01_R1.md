# V42-BE-WORLD-01-R1｜版本化 Worldbook 与确定性 CTX 来源

## 1. 完成项

- 以 POST-GROK01 为唯一源码基线。
- 新增 Room、Project、Object 三类 owner 的版本化 Worldbook。
- 内容版本不可覆盖；entry 只移动 active version 指针。
- 创建、增加版本、启停全部经过 PERM-01 Pending Change。
- 确定性关键词触发和只读预览。
- Context Builder 新增 `worldbook` 来源并冻结完整溯源。
- Root 不作为 owner，不向 Room 继承；Project/Object 使用持久化关系判定边界。

## 2. 未完成项

- 不制作最终前端、视觉、完整交互或 TUI 外观。
- 不实现具体 Room 或 AI 沙盒游戏 Room。
- 不做语义触发、模型自主触发或后台自动触发。
- 不授予文件、网络、Shell、记忆、Notebook 或跨 Space 权限。

## 3. 文件变更

- 新增迁移、Worldbook repository/service/API、合同文档与专项测试。
- 修改 UOW、Pending Change apply、Context Builder、外接模型 source scope、版本和架构状态。

## 4. 数据库迁移

- `20260801_0039_v42_worldbook_contracts`
- 新表：`worldbook_entries`、`worldbook_versions`。
- 支持 restore drill 降级回 `20260801_0038_v42_skill_contracts`。

## 5. 接口与数据契约

- `GET /api/worldbook/entries`
- `GET /api/worldbook/entries/{entry_id}`
- `GET /api/worldbook/entries/{entry_id}/versions`
- `POST /api/worldbook/entries`
- `POST /api/worldbook/entries/{entry_id}/versions`
- `POST /api/worldbook/entries/{entry_id}/enabled`
- `POST /api/worldbook/preview`
- Context source：`worldbook`。

## 6. 测试命令与真实结果

结果由最终测试报告记录；Windows 正式安装、Windows 实机复核和 POST-WORLD01 快照必须通过事务包另行完成。

## 7. 已知风险

- 当前触发是确定性关键词子串，不是语义匹配。
- 每条内容按 entry token budget 截断；超长内容不会完整发送。
- SQLite 由服务层维护 active version 合同；禁止绕过 repository 直接写表。

## 8. 下一模块可依赖内容

- Worldbook 版本不可变且可审计。
- Context Builder 能冻结精确触发来源。
- Room、Object、Project owner 边界可由持久化关系证明。

## 9. 下一模块禁止假设的内容

- Worldbook 不是长期记忆、Notebook 或能力授权。
- Root 不向 Room 自动继承。
- 不得把用户提交的 Space/Project/Object id 当作可信边界。

## 10. 冲突与保守处理

owner、Room 层级、Project link、外接模型 scope、版本 Hash 或 Context Builder 记录不一致时统一 fail closed，不自动扩大可见范围。
