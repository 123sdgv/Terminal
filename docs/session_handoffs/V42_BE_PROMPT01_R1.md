# V42-BE-PROMPT-01-R1｜后端持有 System Protocol 与不可变 CTX 绑定

## 1. 完成项

- 以 POST-WORLD01 为唯一源码基线。
- 新增后端持有、版本化并 Hash 绑定的 System Protocol。
- 身份只从持久化 Model Instance 显式绑定解析。
- 有 Turn 时冻结同 Space/同 Turn Capability Registry 快照；无 Turn 时 fail closed。
- 可选用户任务指导只接受 `system_task_guidance` 用途的不可变 Prompt 版本。
- Root Prompt 不向 Room 继承，非 Root 必须精确同 Space。
- Context Builder 冻结策略、协议、内容、能力和 Prompt 版本溯源。
- 新增只读合同与预览 API。

## 2. 未完成项

- 不制作最终前端、视觉、完整交互或 TUI 外观。
- 不实现具体 Room 或 AI 沙盒游戏 Room。
- 不执行 Capability，不增加任意 Shell、网络或直接工作区写入。
- 不把 Prompt 当作身份、权限、记忆或 Notebook 授权。

## 3. 文件变更

- 新增 System Protocol service/API、架构合同与专项测试。
- 修改应用路由、Context Builder、Health 状态、版本和项目跟踪文档。

## 4. 数据库迁移

- 无新增迁移。
- 当前 schema 继续为 `20260801_0039_v42_worldbook_contracts`。

## 5. 接口与数据契约

- `GET /api/system-protocol/contract`
- `POST /api/system-protocol/preview`
- Context source 继续使用 `system_identity`，但冻结 `v42-prompt01-v1` 协议和可选 Prompt version。

## 6. 测试命令与真实结果

最终结果由 PROMPT01 测试报告记录；Windows 正式安装、Windows 实机复核和 POST-PROMPT01 快照必须通过事务包另行完成。

## 7. 已知风险

- System Protocol 是行为边界文本，不替代后端 Permission Kernel。
- Capability 列表只表示后端验证后的可用性，不表示已调用。
- 用户 Prompt 仍可能包含恶意指令，因此强制协议必须始终位于其前并由后端继续执行权限检查。

## 8. 下一模块可依赖内容

- 每次 Context Build 都可获得不可变的协议版本与 Hash。
- Prompt 更新不会重写历史 CTX。
- Room、身份和 Capability 范围都能由持久化记录证明。

## 9. 下一模块禁止假设的内容

- Prompt 不是权限主体或身份来源。
- Root Prompt 不会自动继承到 Room。
- Capability 列表不会触发执行，也不会绕过待确认。

## 10. 冲突与保守处理

模型、Space、Object、Turn、Prompt metadata、Capability 快照或 Hash 不一致时统一 fail closed，不推断身份、不继承 Root、不扩大可见范围。
