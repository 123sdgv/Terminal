# 私人 AI 终端后端基线

创建时间：2026-07-20 20:00:51

来源：
$SourceRoot

目标：
$DestinationRoot

## 基线选择理由

- Stage 2 的后端与 current / Stage 1 主体高度一致。
- Stage 2 额外包含 Private Notebook 空容器恢复修复。
- Stage 2 拥有完整的 API、迁移、服务、仓储与测试目录。
- Stage 2 前端仅作为临时可运行壳，不被认定为最终前端。

## 本次未复制

- archive
- 历史失败前端
- 重复项目快照
- egg-info
- __pycache__
- .pytest_cache
- .bak
- 构建缓存

## 重要原则

原始 Terminal 目录尚未删除。
只有新基线测试、数据库迁移和后端启动全部通过后，才处理旧目录。
