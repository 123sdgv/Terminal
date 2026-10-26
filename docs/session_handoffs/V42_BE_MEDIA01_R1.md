# V42-BE-MEDIA-01-R1 交接

- 基线：POST-MCP01
- 目标数据库：`20260731_0037_v42_trusted_media_provider`
- 后端版本：`0.33.0`
- 范围：服务器所有的 Media Provider Adapter、二进制文件外置存储、统一 Capability Invocation / Context Result 收据、显式上下文授权。
- 可信 Provider：`http_json_media`。
- 支持任务：OCR、图片理解、图片生成、语音转文字、文字转语音。
- 旧客户端结果登记：继续保留，但永久标记为 `legacy_untrusted`。
- 二进制：不得写入 SQLite，不得直接送入模型上下文；只保存服务器所有文件、大小、类型与 SHA256。
- 上下文：成功执行不会自动进入上下文；必须确认、显式 grant，并且 Context Builder 核对同一 Space、Turn、模型及冻结 Hash。
- 明确未做：实时语音流、最终前端、具体 Room、TUI 外观、生产 Sidecar 默认启用。
