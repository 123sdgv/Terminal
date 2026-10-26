# V42-BE-SEARCH-01-R1｜真实 Search Provider Adapter 与可信搜索证据链

## 基线与范围

- 唯一源码基线：POST-EXEC01，ZIP SHA256 `2be6910c8b9691969a828d108ae3aaa66ece4012491dd8d92f4d367d0fe197db`。
- 基线数据库：`20260731_0034_v42_cli_runtime_readiness`。
- 目标数据库：`20260731_0035_v42_trusted_search_provider`。
- 后端版本：`0.31.0`。
- 最终前端、视觉与完整交互未修改；具体 Room、AI 沙盒游戏 Room 和 TUI 外观继续后置。

## 完成内容

1. 新增服务器内部 Search Provider 协议、注册表和 Brave Web Search Adapter。
2. Brave Adapter 固定官方 HTTPS 端点，不允许配置任意搜索 URL，不跟随重定向，不记录 API Key 或原始响应正文。
3. 真实搜索必须使用本地安全凭据引用、当前 Space 显式能力挂载、本轮启用和当前模型允许范围。
4. 每次真实搜索创建 `web_search` Capability Invocation；成功后冻结统一 `capability_context_result`，默认状态为 `available`，不会自动进入上下文。
5. `search_runs` 保存执行模式、Provider、调用/结果收据 ID、请求和响应 Hash、开始与完成时间。
6. 用户确认只授予该冻结结果进入上下文的资格，不扩大文件、网络、记忆、Notebook、Room、Project、Shell 或操作系统权限。
7. Context Builder 只接收明确指定的 `search_run_id`。可信结果还必须匹配同一 Space、Turn、模型、`granted` 状态和冻结 Hash。
8. 旧 `/api/search-runs` 客户端结果登记入口保留兼容，但永久标记为 `legacy_untrusted`，不能冒充可信 Provider 输出。
9. 搜索层只生成证据包，不生成最终回答，不做权限裁决。

## 可信执行链

```text
显式挂载 web_search
→ 本轮启用
→ 服务器读取 API Key 引用
→ 内部 Provider Adapter 执行
→ Capability Invocation 收据
→ 规范化来源与证据包
→ 请求/响应 Hash
→ 冻结 Capability Context Result
→ 用户显式确认/grant
→ 本轮显式选择 search_run_id
→ Context Builder 同 Space/Turn/模型/Hash 复核
→ 不可变 CTX
```

## 明确未完成

- 未提供或写入真实 Brave API Key。
- 未在测试或安装阶段发送真实联网搜索请求。
- 未实现 MCP Runner、Media Provider、长网页抓取、浏览器自动化或搜索最终 UI。
- 未启用生产 Sidecar。
- 未制作最终前端、具体 Room 或 TUI 外观。
