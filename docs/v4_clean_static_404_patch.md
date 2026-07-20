# v4 clean static 404 patch

只清理 `v4_frontend_backend_adapter.html` 中旧模板遗留的外部静态资源引用：

- `/Static/css/Global.css`
- `/Web/css/Global.css`
- `/Web/css/XYChatGPT.css`
- `/Static/js/jquery.js`
- `/Static/js/Global.js`
- `/Web/js/Global.js`
- `/Web/js/XYChatGPT.js`
- Cloudflare beacon 脚本产生的 `/cdn-cgi/rum`

不修改 UI 样式主体、不修改后端接口、不修改聊天/会话逻辑。

应用方式：

```powershell
cd D:\Terminal\private-ai-terminal-current
Expand-Archive D:\Terminal\patches\private_ai_terminal_v4_clean_static_404_patch.zip -DestinationPath . -Force
python scriptsun_dev.py
```

浏览器打开后按 `Ctrl + F5`。
