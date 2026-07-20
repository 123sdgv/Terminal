# 私人 AI 终端：前端重写 Stage 2

这是从清理版独立建立的第一套正式模块化前端。默认地址 `/` 已由新前端接管，不再加载 round5f 的大型内联脚本或 `backend_adapter_v15.js`。

## 本阶段目标

- 保留旧 v15 中用户认可的黑白极简视觉。
- 建立唯一正式前端入口。
- 恢复主聊天、项目、设置、API 配置、CTX、连接桥和 MCP 的基础闭环。
- 给 Notebook 与 Canvas 提供固定入口。
- 在公共记忆右上角加入手动新增按钮。
- 不使用 localStorage 作为 Notebook、Canvas、公共记忆、Room 或世界书的业务数据库。

## 已实现

- 主聊天、模型选择、聊天历史、重命名、置顶、移动到项目、删除与批量操作。
- 真实 Core AI 聊天接口与历史 CTX 记录入口。
- Project 新建、编辑、删除、聊天关联、数据源登记列表、上下文开关。
- Project 上下文条数、temperature、top-p 设置持久化。
- 设置页：常规、世界书、供应商、Room、公共记忆、数据管理、日志、备份。
- 世界书和 Room 新增、编辑、删除；世界书启停。
- 公共记忆手动新增、关键词/日期筛选、激活提案与归档提案。
- API Key 安全引用、供应商模型拉取和模型实例创建。
- 连接桥新增、列表与撤销。
- MCP Server 新增与列表。
- 四个 Core AI Notebook 固定入口；旧调试清理误删容器时可自动修复空容器。
- Conversation / Project Canvas 固定入口和新增 Tab。

## 当前边界

本阶段是“可用前端基线”，不是全部高级能力的最终版本：

- 文件二进制上传、解析和索引尚未接入。
- Search Provider、STT/TTS、图片 Provider 尚未接入真实执行。
- MCP 当前完成配置与后端审批记录，尚未实现完整工具 Runner。
- Project 的 temperature/top-p 已保存，后续还需统一注入所有 provider 调用。
- 旧 M13/M25 演示页和演示 Canvas Tab 在新 UI 中不展示，但本阶段不会擅自删除用户数据库中的历史记录。

## 启动

请阅读 [RUN_STAGE2_WINDOWS.md](RUN_STAGE2_WINDOWS.md)。启动后只打开：

```text
http://127.0.0.1:8000/
```

旧地址 `/static/v4_frontend_backend_adapter.html` 已从正式运行目录移除。
