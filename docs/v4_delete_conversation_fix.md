# v4 delete conversation fix

本补丁只修复后端会话删除：

- 新增 `DELETE /api/conversations/{conversation_id}`。
- 后端将会话 `status` 标记为 `deleted_soft`，因此 `GET /api/conversations?status=active` 不再返回它。
- 前端 `backend_adapter_v3.js` 只拦截后端会话的“删除聊天”菜单项。
- 若删除的是当前打开会话，前端自动切到空白新聊天状态。

不接管项目页、Canvas、数据源、上传、设置或供应商页。
