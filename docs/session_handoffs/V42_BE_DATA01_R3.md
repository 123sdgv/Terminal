# V42-BE-DATA-01-R3：连接桥冻结 TXT 与来源版本

- 后端版本：`0.22.0`
- 数据库版本：`20260728_0026_v42_reference_bridge_packages`
- 新增选择会话、选择项、冻结包和包项目四张表。
- 只允许服务器解析的 `message_body` 与显式 `bridgeable=true` 的本地活动记忆文本。
- 后端拒绝 Notebook、CoT、CTX、工具轨迹、文档、图片、代码包、Canvas 和任意客户端正文注入。
- 选择期间阻止目标会话发送消息。
- 确认后生成不可变 TXT，并保存为 `reference_bridge_txt` Artifact。
- 附加只返回输入附件对象，不自动授予模型上下文。
- 旧 M14 HTTP 路由已安全关闭；内部历史读取兼容逻辑保留。
- 本阶段不实现事务 Purge，不修改前端。
