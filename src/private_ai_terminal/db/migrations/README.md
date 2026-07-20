# 数据库迁移目录

M02 起正式启用 SQLite 迁移。迁移由 `private_ai_terminal.db.migration_runner.MigrationRunner` 按版本顺序执行，每个迁移都在独立 `BEGIN IMMEDIATE` 事务中完成；失败时回滚该迁移，不写入成功记录。

当前迁移：`20260625_0001_m02_base_persistence`。

约束：

- 不删除数据库重建。
- 不跳过 `schema_migrations`。
- 不把未来业务表提前塞入基础迁移。
- 不在 ORM hook 中隐藏业务规则。
- 任何后续表结构变化都必须新增迁移并补测试、文档和交接。
