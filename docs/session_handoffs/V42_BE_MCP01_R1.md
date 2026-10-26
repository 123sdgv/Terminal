# V42-BE-MCP-01-R1 交接卡

- 基线快照：POST-SEARCH01
- 基线 ZIP SHA256：`8b58d8001e506d59e85c29fa2497e0140dd4bfb21f1a6912fb1c82cc31f18fcb`
- 基线数据库：`20260731_0035_v42_trusted_search_provider`
- 目标数据库：`20260731_0036_v42_trusted_mcp_runner`
- 后端版本：`0.32.0`

## 完成范围

1. 服务器所有的 MCP stdio / Streamable HTTP Runner。
2. MCP Server 使用 `env_key_refs` / `header_key_refs` 引用本地安全凭据，不保存明文。
3. 工具发现使用真实 Runner；旧 SSE Runner 明确禁用。
4. 可信工具执行必须先由用户批准，并绑定 Space、Turn、模型与统一 Capability Invocation。
5. 成功结果冻结 Hash，默认不自动进入上下文；用户另行 grant 后，Context Builder 仍要求显式 invocation id。
6. 客户端提交结果标为 `legacy_untrusted`，不能冒充 Runner 输出。
7. 超时、进程树终止、环境清理、远程 HTTPS、无重定向、大小限制、凭据回显清理和二进制省略。

## 明确未做

- 未修改最终前端或视觉交互。
- 未设计 TUI 外观。
- 未制作任何具体 Room。
- 未启用旧 HTTP+SSE 可信执行。
- 未接入真实 Media Provider。
- 未默认开启生产 Sidecar。

## 下一候选

`V42-BE-MEDIA-01-R1`：真实 Media Provider Adapter 与可信 Artifact / Context 收据链。必须先安装并核验本阶段，再以 POST-MCP01 快照作为唯一基线。
