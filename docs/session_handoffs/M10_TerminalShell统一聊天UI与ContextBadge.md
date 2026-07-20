# M10｜Terminal Shell、统一聊天 UI 与 Context Badge

## 1. 模块状态

M10 已生成增量包。

本模块不新增数据库迁移，继续使用：

```text
20260625_0008_m09_context_builder_records
```

## 2. 完成内容

1. 新增 Terminal Shell 后端聚合入口：

```text
GET /api/shell/bootstrap
```

2. 新增统一聊天 UI 所需聚合 API：

```text
GET /api/conversations/{conversation_id}/view
GET /api/messages/{message_id}/versions
POST /api/messages/{message_id}/edit
POST /api/conversations/{conversation_id}/regenerate
POST /api/conversations/{conversation_id}/truncate
POST /api/conversations/{conversation_id}/new-from-message
```

3. 新增黑白简洁静态前端：

```text
src/private_ai_terminal/web/static/index.html
src/private_ai_terminal/web/static/styles.css
src/private_ai_terminal/web/static/app.js
```

4. UI 三栏结构：

```text
左侧 Space Tree
中间 Top Status + Unified Chat Workspace
右侧 Context / Memory / Logs Panel
```

5. 统一聊天组件显示：

```text
消息内容
消息时间
文字数
token
编辑状态
版本摘要
分支 ID
Context Badge
```

6. Context Detail Modal 展示：

```text
模型身份字段
发送内容
未发送内容
未发送原因
来源状态
截断策略
token
请求时间
回复时间
```

7. 前端黑白简洁主题已用 CSS 变量集中控制，后续可改视觉。

## 3. 不做项

M10 不做：

```text
完整 Memory
完整 Notebook
Reference Bridge
具体业务房间页面
真实业务房间功能
前端判权
前端直连数据库
前端伪造 token
前端伪造上下文
前端构造假的核心身份
```

## 4. 架构边界

- UI 只展示后端返回的数据。
- 写操作通过后端 API 与 ConversationService。
- Context Badge 与 Modal 从 M09 `context_build_records` 和关联 invocation 读取。
- 外接模型的公共核心长期记忆 / 核心 AI 私人 Notebook 能力由后端能力摘要或 source status 决定。

## 5. 重要文件

新增：

```text
src/private_ai_terminal/api/shell.py
src/private_ai_terminal/api/chat_shell.py
src/private_ai_terminal/services/shell_service.py
src/private_ai_terminal/services/chat_shell_service.py
src/private_ai_terminal/web/static/index.html
src/private_ai_terminal/web/static/styles.css
src/private_ai_terminal/web/static/app.js
tests/test_m10_shell_api.py
tests/test_m10_conversation_view_api.py
tests/test_m10_chat_operations_api.py
```

修改：

```text
src/private_ai_terminal/api/app.py
src/private_ai_terminal/services/health_service.py
pyproject.toml
scripts/static_check.py
docs/project_state.md
docs/module_registry.md
```

## 6. 测试状态

沙盒已执行：

```text
python3 scripts/static_check.py
python3 -m compileall -q src tests scripts
node --check src/private_ai_terminal/web/static/app.js
```

结果均通过。

由于本沙盒只有 M08/M09 增量源码，不含完整 M01-M07 文件，完整 pytest / unittest 需在本地完整项目安装后执行。

## 7. 已知风险

1. `regenerate / truncate / new-from-message` 路由通过薄适配调用 M06 ConversationService 的既有方法。如果本地方法名与候选名不一致，会返回明确 501，需要按实际方法名补薄适配。
2. M10 前端是基础黑白版，后续可以改为更精致 UI，不影响后端边界。
3. 本模块只展示 Memory / Notebook 能力状态，不实现真实 Memory / Notebook。

## 8. 下一模块建议

M11 可以选择：

```text
继续强化聊天操作 API 的本地验证
补更细的右侧日志查询面板
开始接入第一类业务房间的只读壳
或进入 Memory / Notebook 的具体实现前置审计
```
