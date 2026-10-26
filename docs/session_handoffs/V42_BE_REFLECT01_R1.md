# V42-BE-REFLECT-01-R1｜可审查的错误反思记忆合同

## 1. 完成项

- 在既有 `memory_cards`、`memory_links`、`memory_activation_logs`、Audit 与 Pending Change 基础上增加 `v42-reflection-v1` 合同。
- 增加候选反思捕获、去重证据累积、显式批准、显式退役和确定性匹配 API。
- 反思候选永不自动批准；只有 `approved` 状态可以参与匹配。
- 作用域采用设备、操作系统、Shell、项目、Space、工具和路径 glob 的显式约束。
- Trigger 只支持可解释的 literal/regex 精确匹配，不启用模糊或语义匹配。
- 捕获证据统一经过既有 RedactionService；API Key、Bearer、Token 和 secret-like 字段不进入反思记忆正文。
- 批准和退役继续通过 PERM-01 Pending Change，反思规则不授予任何权限。

## 2. 未完成项

- 本阶段不把反思结果注入 Context Builder 或 CLI 提示；该接线留给下一阶段。
- 本阶段不启用自动衰减、自动合并、LLM 蒸馏、Edit 反转检测或自动批准。
- 本阶段不实现 GUI/TUI 反思管理界面。

## 3. 文件变更

新增：

- `src/private_ai_terminal/api/reflections.py`
- `src/private_ai_terminal/services/reflection_service.py`
- `tests/test_v42_be_reflect01_reflection_memory.py`
- `docs/session_handoffs/V42_BE_REFLECT01_R1.md`

修改：

- `src/private_ai_terminal/api/app.py`
- `src/private_ai_terminal/services/pending_change_service.py`
- `docs/module_registry.md`

## 4. 数据库迁移

无新迁移。后端版本保持 `0.39.0`，数据库保持：

```text
20260801_0039_v42_worldbook_contracts
```

反思合同复用已经封板的记忆卡、记忆链接、Alive Memory 与审计表。

## 5. 接口与数据契约

新增接口：

- `POST /api/reflections/candidates`
- `GET /api/reflections/lessons`
- `GET /api/reflections/lessons/{lesson_id}`
- `POST /api/reflections/lessons/{lesson_id}/propose-approve`
- `POST /api/reflections/lessons/{lesson_id}/propose-retire`
- `POST /api/reflections/match`

生命周期：

```text
candidate -> approved -> retired
```

候选重复出现只增加脱敏证据，不自动进入 `approved`。匹配规则为：所有作用域约束同时满足，并且至少一个 approved lesson trigger 精确命中。

设计参考了 `dankefox/claude-code-reflection-hook` 的候选池、scope、trigger 和“宁可漏掉，不可误报”原则；未复制其 Claude Code Hook 实现，也未采用第二次出现自动升级。

## 6. 测试命令与真实结果

本地隔离副本专项测试：

```text
7 passed
```

格式检查和静态检查通过。完整统一验证结果由 Windows 正式事务包执行后记录。

## 7. 已知风险

- R1 最多从公共核心记忆中读取 500 张候选卡进行反思筛选；规模明显增长后应增加专用索引或版本化迁移。
- regex trigger 仍应保持短小、具体；R1 限制长度但不提供独立进程级正则超时。
- 反思证据是“报告的证据”，不是自动认定的真相；批准仍需用户确认。

## 8. 下一模块可依赖内容

- 可依赖 `v42-reflection-v1` 的候选、批准、退役和确定性 match 结果。
- 可依赖 approved-only、显式 scope、脱敏证据和 Pending Change 审批边界。
- CLI/Context Builder 可在下一阶段调用 `/api/reflections/match` 或内部 ReflectionService。

## 9. 下一模块禁止假设的内容

- 不得假设匹配结果自动拥有权限或可以直接执行命令。
- 不得假设候选出现两次就自动正确。
- 不得把模糊审美、偶然网络失败或模型自述当成稳定根因。
- 不得绕过 Context Builder 直接把反思全文塞入模型上下文。

## 10. 冲突与保守处理

多个 approved lesson 冲突时，本阶段只按 weight、confidence 和稳定 ID 排序，不自动选择真理。调用方必须保留来源和触发原因；用户可通过 Pending Change 退役错误规则。
