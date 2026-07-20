# Private AI Terminal v4 full-connect patch

这个补丁只做前后端接线，不重做 UI。

已连接：

- 聊天发送：`POST /api/core-ai/{core_ai_type}/chat`
- 会话列表：`GET /api/conversations?limit=50`
- 历史会话打开：`GET /api/conversations/{id}/view`
- 新建聊天：第一条消息时自动创建后端会话
- 重命名聊天：`PATCH /api/conversations/{id}`
- 删除聊天：`DELETE /api/conversations/{id}`，软删除
- 项目列表：`GET /api/projects`
- 新建项目：`POST /api/projects`
- 项目编辑：`PATCH /api/projects/{id}`
- 删除项目：`DELETE /api/projects/{id}`，软删除
- 移动聊天到项目：`POST /api/projects/{id}/conversation-links`
- 项目聊天列表：`GET /api/projects/{id}/conversation-links`
- 项目文件注册：`POST /api/project-files`，当前只注册文件元数据，不上传二进制
- Canvas 读取：`GET /api/canvas?owner_type=...&owner_id=...`
- 模型菜单读取：`GET /api/model-instances?include_disabled=true`
- 供应商页读取：`GET /api/provider-configs?include_disabled=true`

安装：

```powershell
cd D:\Terminal\private-ai-terminal-current
Expand-Archive D:\Terminal\patches\private_ai_terminal_v4_full_connect_patch.zip -DestinationPath . -Force
python scripts\run_dev.py
```

打开：

```text
http://127.0.0.1:8000/static/v4_frontend_backend_adapter.html
```

强制刷新：`Ctrl + F5`。

回滚：重新覆盖你之前保存的干净后端，或只恢复本补丁覆盖的文件。
