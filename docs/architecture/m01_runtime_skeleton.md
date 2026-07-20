# M01 运行骨架契约

状态：Accepted
模块：M01｜仓库与本地运行骨架
日期：2026-06-25

## 1. 范围

M01 只提供可运行、可测试、可检查的最小仓库骨架：

- FastAPI 应用工厂。
- 配置加载和环境区分。
- 健康检查。
- 统一错误响应。
- request_id 贯穿请求和响应。
- 静态占位首页。
- 本地启动、测试、格式检查和静态检查命令。
- 最小 CI。

M01 不实现真实聊天、模型调用、记忆、Notebook、Context Builder、外接模型、Compression Worker 或业务数据库表。

## 2. 目录契约

| 目录 | 当前用途 | M01 约束 |
|---|---|---|
| `src/private_ai_terminal/api` | FastAPI 工厂、路由、中间件、错误响应、配置 | API 层不得直接访问未来受保护数据库表 |
| `src/private_ai_terminal/domain` | 领域错误对象 | 只放稳定领域契约 |
| `src/private_ai_terminal/services` | 健康检查服务 | 跨模块行为必须由服务层承接 |
| `src/private_ai_terminal/repositories` | 本地运行事实读取 | M01 不创建业务表 |
| `src/private_ai_terminal/db` | 未来迁移占位 | 数据库变化必须走正式迁移文件 |
| `src/private_ai_terminal/providers` | 未来 Provider 边界占位 | M01 不暴露模型调用函数 |
| `src/private_ai_terminal/web` | 静态占位入口 | 前端不得绕过服务层访问数据 |
| `tests` | M00 回归与 M01 运行时测试 | 每个模块必须补自动测试 |
| `docs` | 架构、状态、注册和交接 | 每个模块必须同步更新 |

## 3. HTTP 契约

### `GET /health`

成功响应结构：

```json
{
  "status": "ok",
  "service": {
    "name": "私人 AI 终端",
    "version": "0.1.0",
    "environment": "development"
  },
  "components": {
    "configuration": {
      "status": "ok",
      "debug": false,
      "optional_ai_keys_configured": false
    },
    "storage": {
      "status": "ok",
      "data_dir_configured": "data",
      "database_schema": "not_created_in_m01",
      "migration": "N/A-M01-RUNTIME-SKELETON"
    }
  },
  "business_features": {
    "chat": "not_implemented_in_m01",
    "model_invocation": "not_implemented_in_m01",
    "memory": "not_implemented_in_m01",
    "notebook": "not_implemented_in_m01"
  },
  "request_id": "..."
}
```

### `GET /`

返回静态占位 HTML，只说明 M01 当前边界。

## 4. 错误响应契约

统一错误结构：

```json
{
  "error": {
    "code": "PTA-HTTP-0404",
    "message": "Not Found",
    "request_id": "..."
  }
}
```

规则：

- 所有响应带 `X-Request-ID`。
- 客户端提供合法 `X-Request-ID` 时沿用；缺失或非法时生成 UUID。
- 500 错误只暴露通用消息，不暴露环境变量、路径、密钥或堆栈。
- 校验错误只暴露错误数量，不回显用户原始输入。

## 5. 配置契约

配置读取 `.env`，环境变量前缀为 `PTA_`。

| 配置 | 默认值 | 说明 |
|---|---|---|
| `PTA_APP_ENV` | `development` | 可选 `development`、`test`、`production` |
| `PTA_DEBUG` | `false` | 安全默认关闭 |
| `PTA_HOST` | `127.0.0.1` | 本地优先 |
| `PTA_PORT` | `8000` | 本地端口 |
| `PTA_DATA_DIR` | `./data` | 本地数据目录配置，不在 M01 初始化 schema |
| `PTA_OPENROUTER_API_KEY` | 空 | 可选，M01 不依赖 |
| `PTA_OPENAI_COMPATIBLE_API_KEY` | 空 | 可选，M01 不依赖 |
| `PTA_LOCAL_OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | 可选，M01 不调用 |

## 6. 数据库和迁移

- 迁移编号：`N/A-M01-RUNTIME-SKELETON`。
- M01 不创建 SQLite schema，不写业务表，不删除或迁移历史数据。
- `src/private_ai_terminal/db/migrations/README.md` 仅记录后续迁移要求。
- 后续任何数据库变化必须新增可重复执行、可审计、可降级说明的迁移文件，不能只改初始化 SQL。

## 7. 验收命令

```bash
python -m pytest -q
python scripts/check_format.py
python scripts/static_check.py
python -m compileall -q src tests scripts
```
