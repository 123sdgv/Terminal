# M27｜搜索与 Evidence Pack 交接

日期：2026-06-29

## 本段目标

在 M26 Python 沙盒基础上，接入 v3.12 第一版搜索能力：搜索配置、原始结果登记、evidence pack 生成、用户确认、Canvas 回填和 CTX 记录。

## 已完成

- 新增迁移 `20260629_0019_m27_search_evidence`。
- 新增 `search_tool_configs`、`search_runs`、`search_evidence_items`。
- 新增 `SearchToolConfigRepository`、`SearchRunRepository`、`SearchEvidenceItemRepository`。
- 新增 `SearchService`。
- 新增 `/api/search-workspace/overview`。
- 新增 `/api/search-configs` 查询、创建和启停。
- 新增 `/api/search-runs` 查询、创建、详情、确认和拒绝。
- Context Builder 新增 `web_search` source 与 CTX 计数。
- Shell bootstrap / health 增加 M27 状态。
- 静态前端 Search 面板增加配置数、运行数、证据条目数和 source 展示。

## 关键边界

- 搜索运行创建后默认仍为 `pending_confirmation`。
- 只有用户确认后的 `succeeded` 搜索运行可以进入 `web_search` source。
- 搜索层只提供 evidence pack，不生成最终回答。
- 搜索层不做权限判断、事实最终裁决或正式写入。
- 外接模型读取搜索证据必须显式拥有 `allowed_tools` 中的 `web_search`。
- M27 不做真实联网搜索执行，只做配置、原始结果登记、整理、确认和上下文接入闭环。

## 未完成

- Tavily 或其他搜索 Provider 的真实联网调用。
- 小模型真实调用式去重和摘要。
- 搜索结果长文抓取与正文索引。
- 搜索报告最终 UI。
- 搜索日志 90 天自动清理任务。

## 测试

新增 `tests/test_m27_search_evidence.py`，覆盖搜索配置、搜索运行创建与确认、Canvas 回填、Context Builder 只注入确认后证据、外接模型工具授权边界、Shell/health 状态和静态 UI 标记。
