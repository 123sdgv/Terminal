# v4 Frontend Backend Integration Step 3

本阶段目标：在不重写 v4 单页 UI、不改设置页/供应商页视觉的前提下，把左侧“最近聊天”和当前会话历史接到后端。

## 已完成

- 新增 `GET /api/conversations`：返回后端会话列表，按 `updated_at DESC, created_at DESC, id DESC` 排序。
- 新增 `ConversationService.list_conversations()` 与 `ConversationRepository.list_conversations()`。
- 消息写入时同步更新 `conversations.updated_at`，让最近聊天排序能跟随新消息刷新。
- 新增 `/static/backend_adapter_v3.js`：
  - 页面启动后读取 `/api/shell/bootstrap` 和 `/api/conversations`。
  - 用后端会话覆盖左侧“最近聊天”静态列表。
  - 点击后端聊天行时请求 `/api/conversations/{conversation_id}/view`。
  - 将 `messages_on_active_path` 渲染回当前 v4 UI 的聊天区域。
  - 保留 step2 的发送拦截：`POST /api/core-ai/{core_ai_type}/chat`。
- 更新 `/static/v4_frontend_backend_adapter.html`，加载 `backend_adapter_v3.js?v=3`。

## 使用方式

```powershell
python scripts\db_manage.py upgrade
python scripts\seed_dev_core_models.py
python scripts\run_dev.py
```

然后打开：

```text
http://127.0.0.1:8000/static/v4_frontend_backend_adapter.html
```

## 验收点

1. 首次打开页面后，PowerShell 应出现：
   - `GET /api/shell/bootstrap 200 OK`
   - `GET /api/conversations?limit=50 200 OK`
2. 左侧“最近聊天”应来自后端数据库，而不是原 HTML 写死的五条模板。
3. 点击左侧某条聊天，应出现：
   - `GET /api/conversations/<id>/view 200 OK`
4. 当前聊天区应显示该后端会话的历史消息。
5. 发送新消息后，应出现：
   - `POST /api/core-ai/gpt/chat 200 OK`
   - 随后最近聊天列表刷新。

## 未做

- 供应商页面 UI 优化。
- 设置页颜色/字体/字号真实持久化。
- 会话重命名/删除的后端化。
- 项目聊天和会话的后端关联。
- 文件上传和 Canvas 的完整后端同步。
