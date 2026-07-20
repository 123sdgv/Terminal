# M02｜数据库、迁移与持久化基础

## 1. 范围

M02 建立本地 SQLite 持久化地基，只实现任务卡要求的公共基础表和访问边界。它不实现聊天、模型调用、记忆卡、公共核心长期记忆、核心 AI 私人 Notebook、Context Builder、引用桥或待确认变更业务流。

## 2. 数据库位置

运行数据库路径由配置决定：

- `PTA_DATA_DIR`：运行数据目录，建议放在 D 盘或 E 盘。
- `PTA_DATABASE_FILENAME`：数据库文件名，默认 `private_ai_terminal.sqlite3`。
- 计算路径：`Settings.database_path = data_dir / database_filename`。

## 3. SQLite 连接规范

所有数据库连接必须通过 `connect_sqlite(database_path)` 创建，并统一启用：

- `PRAGMA foreign_keys = ON`
- `PRAGMA busy_timeout = <timeout>`
- `PRAGMA journal_mode = WAL`
- `row_factory = sqlite3.Row`

写事务使用 `BEGIN IMMEDIATE`，避免多个写入者同时进入半完成状态。拿不到写锁时抛出安全错误 `PTA-DB-0001`，由上层决定是否重试。

## 4. 迁移规范

正式迁移入口：`private_ai_terminal.db.migration_runner.MigrationRunner`。

当前迁移编号：`20260625_0001_m02_base_persistence`。

迁移元数据表：`schema_migrations`。

字段：

| 字段 | 说明 |
|---|---|
| `version` | 迁移编号，主键 |
| `name` | 迁移名称 |
| `checksum` | 迁移内容校验 |
| `applied_at` | UTC 应用时间 |
| `execution_ms` | 执行耗时 |
| `success` | 成功标记；失败迁移不会写入成功记录 |

每个迁移在独立事务中执行。迁移失败时回滚该迁移，不留下业务表半成品，不登记成功版本。

## 5. M02 基础表

### settings

用于系统级、空间级或对象级的基础配置。M02 只提供表和仓储，不实现未来权限 UI。

关键字段：`id`、`scope_type`、`scope_id`、`key`、`value_json`、`value_type`、`is_secret`、`is_archived`、`archived_at`、`created_at`、`updated_at`、`metadata_json`。

活跃配置通过局部唯一索引保护：同一 `scope_type + scope_id + key` 只能有一条未归档记录。

### prompts 与 prompt_versions

用于提示词与提示词版本基础管理。M02 只提供不可覆盖旧版本的版本表，不实现模型调用或 Prompt 编辑 UI。

`prompts.current_version_id` 指向当前版本；旧版本仍留在 `prompt_versions` 中。

### logs

日志骨架表，覆盖总纲中要求的关键日志字段。M02 只提供追加式插入仓储，不实现所有未来日志类型的业务触发。

### backups

备份元数据骨架表。M02 另外提供最小本地快照和恢复演练工具，用于验证数据库可复制恢复。

## 6. ID、时间戳、JSON 与软删除规范

| 项目 | M02 规范 |
|---|---|
| ID | `TEXT` 主键，使用 UUID4 hex，不从模型名、文件名或表名推断身份 |
| 时间戳 | UTC ISO-8601，微秒精度，尾部 `Z` |
| JSON | SQLite `TEXT` 保存，所有 JSON 字段都有 `json_valid(...)` 约束 |
| 归档 | 可变业务基础表使用 `is_archived` + `archived_at`；不物理删除旧数据 |
| 日志 | 追加式插入；M02 不提供更新或删除日志的仓储方法 |
| 密钥 | 业务表不保存 API Key 明文；如需保存引用，后续模块应使用 `api_key_ref` 类引用字段 |

## 7. Repository / Unit of Work 边界

所有写入通过仓储和 Unit of Work 完成：

- `SQLiteUnitOfWork`
- `SettingsRepository`
- `PromptRepository`
- `LogRepository`
- `BackupRepository`

Unit of Work 退出时如果未显式 `commit()`，会回滚并抛出错误，防止误把半完成写入当作成功。

UI、房间运行层或未来模型调用层不得绕过服务层直接写数据库。

## 8. 命令契约

```bash
python scripts/db_manage.py status
python scripts/db_manage.py upgrade
python scripts/db_manage.py backup
python scripts/db_manage.py restore-test
```

`init` 与 `upgrade` 等价，都是升级到最新 schema。重复执行 `upgrade` 不破坏已有数据。

## 9. 与全局不变量的关系

M02 确认但不实现未来业务：

- A/B/C：未新增模型身份表或模型调用，因此没有字符串身份推断或外接模型越权路径。
- D：`prompt_versions` 先落实“版本不覆盖”基础模式；聊天消息版本留给后续模块。
- E：未实现正式业务写入，未来正式写入仍必须走 Pending Change。
- F：未实现 Context Builder，但没有绕过统一上下文记录的替代路径。
- G：配置和业务表不展示或保存真实密钥。
- H：迁移和备份会写入 `logs` 骨架；后续重要操作必须继续补日志。
- I：没有给上层房间开放直连数据库入口。
