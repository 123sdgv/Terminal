# 前端重写 Stage 2 交付说明

日期：2026-07-17

## 架构变化

正式前端拆分为：

```text
src/private_ai_terminal/web/static/
├─ index.html
├─ styles.css
├─ app.js
└─ modules/
   ├─ api.js
   ├─ icons.js
   ├─ state.js
   └─ ui.js
```

运行目录中不再存在：

```text
v4_frontend_backend_adapter.html
backend_adapter_v15.js
```

旧页面仅保存在 `archive/frontend_reference_round5f/`，不会被服务器入口加载。

## 用户截图对应实现

| 截图功能 | Stage 2 状态 |
|---|---|
| 主聊天布局 | 已重建 |
| 聊天右键菜单 | 已重建 |
| 批量选择浮层 | 已重建 |
| 设置弹窗及左侧栏目 | 已重建 |
| API 配置弹窗 | 已重建并接后端 |
| CTX 弹窗 | 读取历史 context record |
| Project 页面和项目菜单 | 已重建 |
| 连接桥 | 已接后端新增、列表、撤销 |
| MCP | 已接后端新增、列表 |
| 公共记忆右上角 `+` | 已新增 |
| Notebook | 固定顶部入口，可打开四个 Core AI Notebook |
| Canvas | 固定顶部入口，可按聊天或项目打开 |

## 数据原则

- 不再由旧 HTML 写入示例聊天、世界书、Room、日志、Notebook 或 Canvas。
- 不在浏览器存储 API Key。
- 世界书和 Room 通过后端 Settings API 持久化。
- 公共记忆、Notebook、Canvas、Project、连接桥、MCP 和日志均读取后端。
- CTX 仅在 AI 回复存在历史 `context_record_id` 时显示。

## 回归结果

见 `TEST_RESULTS_STAGE2.txt` 和 `FRONTEND_RUNTIME_AUDIT_STAGE2.json`。
