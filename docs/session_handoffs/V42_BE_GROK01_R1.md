# V42-BE-GROK-01-R1｜Grok Build Runtime 来源与策略封印

## 1. 完成项

- 以 POST-TUI01 为唯一源码基线。
- 新增后端持有的 `GrokBuildRuntimeAttestationService`。
- 通过无 shell、最小环境、单次 WSL 子进程读取 Fork policy、SOURCE_REV、upstream baseline，并计算 stdio binary SHA256。
- 核验 Provider-neutral Engine 身份、ACP 协议、外部 Orchestrator 模式、动作白名单和危险能力关闭状态。
- 将 fork attestation SHA256 绑定到现有 CLI readiness report。
- 生产 Runtime 启动前重新读取并核验 fork evidence；源码、policy、binary 或配置漂移时 fail closed。
- 新增只读合同与 attestation API；attestation 本身不是权限授权，也不会启动 Runtime。

## 2. 未完成项

- 不启用任意 Shell。
- 不开放直接 Workspace 写入。
- 不制作最终 TUI 外观、最终前端或完整交互。
- 不实现具体 Room 或 AI 沙盒游戏 Room。
- 不宣称 Grok Build 上游全部 Provider crate 已从 Fork 源码树删除。
- 不在本阶段新增数据库迁移。

## 3. 文件变更

- 新增 `src/private_ai_terminal/cli/grok_build.py`。
- 新增 `src/private_ai_terminal/services/grok_build_runtime_service.py`。
- 新增 `tests/test_v42_be_grok01_runtime_attestation.py`。
- 修改 CLI readiness、CLI API、配置、版本及架构状态文档。

## 4. 数据库迁移

无。最新 schema 继续为 `20260801_0038_v42_skill_contracts`。

## 5. 接口与数据契约

- `GET /api/cli/grok-build/contract`
- `POST /api/cli/grok-build/attest`
- Policy version：`v42-grok01-v1`
- Attestation 只包含白名单 policy 字段、Hash、Source Revision 和检查结果，不读取或回传凭据。

## 6. 测试命令与真实结果

由本阶段最终测试报告记录；Windows 正式安装、Windows 实机复核和 POST-GROK01 快照必须在事务包安装后另行完成。

## 7. 已知风险

- 正式 Windows `.env` 中的 WSL Engine 路径必须指向被封印 Fork binary。
- Fork 重新编译后 binary SHA256 会变化；必须通过新阶段重新审计和更新封印，不能手工放宽。
- 源码树中仍保留上游 Provider crate；本阶段只证明受控 stdio binary 和 policy contract，不证明整棵源码树已完全解耦。

## 8. 下一模块可依赖内容

- Managed WSL Runtime 可在激活前证明其 fork policy、source revision 和 binary hash。
- Readiness report 会冻结 attestation SHA256。
- 生产启动会重新核验 evidence，漂移即拒绝。

## 9. 下一模块禁止假设的内容

- Attestation 不是 TUI、Room、Project、文件、命令或网络权限。
- 通过 attestation 不代表可以直接应用补丁或执行命令。
- 不得把 explicit test sidecar 冒充 Grok Build Fork。

## 10. 冲突与保守处理

遇到路径、policy、source revision、binary hash、动作集合或危险能力字段不一致时统一阻断，不自动降级为“可信 Grok Build”。
