# M12｜Public Core Long-term Memory 公共核心长期记忆交接

## 1. 完成项

- 新增 `embedding_models`、`public_memory_chunks`、`public_memory_embeddings` 三张表。
- 默认登记 Ollama BGE 模型：`qllama/bge-small-zh-v1.5:latest`。
- public_core memory 继续复用 `memory_cards.owner_scope = public_core` 作为卡片外壳。
- public_core candidate 不进入上下文。
- public_core active 必须通过 Pending Change 确认后才创建 chunk 并进入检索。
- public_core update 会创建新版本 chunk，旧 chunk 标记 stale。
- public_core archive 会把 chunk 标记 archived，旧 context record 仍保留快照。
- 新增 `PublicMemoryRepository`、`PublicMemoryService`、`/api/public-memory/*`。
- Context Builder 接入 `public_core_memory` provider。
- 只有显式 `system_identity_type = core_ai` 且 `core_ai_binding` 为四核心之一时，`memory_mode = 3` 才能读取 public_core_memory。
- `room_external_model`、`compression_worker`、`tool_model`、`none` 对 public_core_memory 检索全路径后端拒绝。
- 没有 ready embedding vector 时返回 degraded，并使用标题/摘要词面召回；不伪造向量结果。
- 检索日志记录分数、发送粒度、源卡、chunk、embedding 模型与 degraded 状态。
- health 与 shell bootstrap 增加 M12 标记。
- `qwen-local-summary` 的设计边界固定为 one-shot compression_worker：不继承历史 session、不读取 public_core_memory、不判权、不正式写入。

## 2. 未完成项

- 未实现 Core AI Private Notebook。
- 未实现 Reference Bridge。
- 未实现复杂向量数据库。
- 未实现 rerank。
- 未实现 Compression Worker 正式任务编排。
- 未重搓最终用户体验 UI。

## 3. 文件变更

新增：

- `src/private_ai_terminal/db/migrations/m12_0010_public_core_memory.py`
- `src/private_ai_terminal/repositories/public_memory_repository.py`
- `src/private_ai_terminal/services/public_memory_service.py`
- `src/private_ai_terminal/api/public_memory.py`
- `tests/test_m12_public_core_memory.py`
- `docs/session_handoffs/M12_PublicCore长期记忆.md`
- `CHANGELOG_M12.md`
- `INSTALL_M12.md`
- `M12_TEST_RESULTS.txt`
- `DELETE_FILES_M12.txt`
- `DELTA_FILE_MANIFEST_M12.txt`

修改：

- `src/private_ai_terminal/db/migrations/__init__.py`
- `src/private_ai_terminal/db/uow.py`
- `src/private_ai_terminal/repositories/memory_repository.py`
- `src/private_ai_terminal/services/memory_service.py`
- `src/private_ai_terminal/services/pending_change_service.py`
- `src/private_ai_terminal/services/policy_service.py`
- `src/private_ai_terminal/services/health_service.py`
- `src/private_ai_terminal/services/shell_service.py`
- `src/private_ai_terminal/context_builder/contracts.py`
- `src/private_ai_terminal/context_builder/service.py`
- `src/private_ai_terminal/api/app.py`
- `scripts/static_check.py`
- `pyproject.toml`
- `src/private_ai_terminal/__init__.py`
- `docs/project_state.md`
- `docs/module_registry.md`
- `docs/architecture/contract_manifest.json`
- `tests/test_m02_health.py`
- `tests/test_m02_persistence.py`
- `tests/test_m03_space_tree.py`
- `tests/test_m03_settings_prompts_api.py`
- `tests/test_m04_model_instances.py`
- `tests/test_m05_provider_gateway.py`
- `tests/test_m07_audit_policy_pending.py`
- `tests/test_m08_core_ai_invocation.py`
- `tests/test_m11_memory_cards.py`
- `tests/test_architecture_contracts.py`

## 4. 数据库迁移

新增迁移：

`20260626_0010_m12_public_core_memory`

新增表：

- `embedding_models`
- `public_memory_chunks`
- `public_memory_embeddings`

默认 seed：

- `model_key = bge-small-zh-v1.5`
- `provider_name = ollama`
- `provider_base_url = http://127.0.0.1:11434`
- `provider_model_id = qllama/bge-small-zh-v1.5:latest`

## 5. 接口与数据契约

新增 API：

- `GET /api/public-memory/embedding-models`
- `GET /api/public-memory/cards`
- `POST /api/public-memory/cards/candidates`
- `POST /api/public-memory/cards/{card_id}/propose-activate`
- `POST /api/public-memory/cards/{card_id}/propose-update`
- `POST /api/public-memory/cards/{card_id}/propose-archive`
- `POST /api/public-memory/cards/{card_id}/rebuild-chunks`
- `POST /api/public-memory/retrieve`
- `POST /api/public-memory/embeddings/rebuild`

Context item 记录：

- `source_type = public_core_memory`
- `source_id = memory_card_id`
- `source_version_id = memory_card.version`
- `metadata.chunk_id`
- `metadata.retrieval_score`
- `metadata.delivery_mode`
- `metadata.embedding_model_key`
- `metadata.degraded`

## 6. 测试命令与真实结果

```powershell
python scripts/static_check.py
pytest -q
```

结果：

```text
Static check passed.
111 passed, 1 warning, 101 subtests passed
```

## 7. 已知风险

- 当前没有强制依赖真实 BGE 向量；没有 ready vector 时会 degraded，使用标题/摘要词面召回。
- Ollama embedding rebuild 是 best-effort，失败时不会阻止应用启动。
- M12 仍是工程验收 UI，不是最终聊天 UI。
- `qwen-local-summary` 只能作为 one-shot compression worker 使用，不能继承 session。

## 8. 下一模块可依赖内容

- public_core 卡片外壳已存在。
- public_core chunk 与 embedding 元数据已分层。
- public_core 检索权限已经由后端硬拒绝非核心模型。
- Context Builder 已能记录 public_core_memory 的发送快照和分数。
- health latest schema 已能升级到 M12。

## 9. 下一模块禁止假设的内容

- 禁止假设 Private Notebook 已实现。
- 禁止假设 Reference Bridge 已实现。
- 禁止假设 public_memory_embeddings 一定有 ready vector。
- 禁止让 room_external_model 或 compression_worker 通过任何间接 API 读取 public_core_memory。
- 禁止让 candidate 未确认进入上下文。

## 10. 冲突与保守处理

- 如果 BGE 未运行或 embedding 调用失败，系统返回 unavailable/degraded，不伪造向量。
- 如果 model identity 不明确，public_core_memory 检索直接拒绝。
- 如果 public_core 卡为 candidate、archived、deprecated、conflicted，Context Builder 不召回。
