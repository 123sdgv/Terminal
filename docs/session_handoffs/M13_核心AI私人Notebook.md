# M13｜核心 AI 私人 Notebook

## 1. 完成项

- 实现四套核心 AI 私人 Notebook：Gemini、GPT、Claude、Grok。
- 新增 `private_notebooks`、`private_notebook_databases`、`private_notebook_pages`、`private_notebook_blocks`、`private_notebook_decorations`。
- 每个 `core_ai_binding` 唯一一个 Notebook。
- 每本 Notebook 初始化首页、日记页、表格页。
- 支持 icon、cover、标题、排序、布局、折叠和 decoration 记录。
- 绿区装修可自动应用。
- 重要页删除和晋级公共核心长期记忆进入 Pending Change。
- Context Builder 增加 `private_notebook` source，只注入页面摘要 / 块引用。
- Context Detail 可通过 record item metadata 展示 notebook/page/block 与发送粒度。
- API 与 Shell 最小面板完成。

## 2. 未完成项

- 未实现复杂 Notion 富文本编辑器。
- 未实现跨 Notebook 引用桥。
- 未实现 Notebook 向量检索或 rerank。
- 未实现 M14 级长期整理逻辑。
- 未实现最终版 UI。

## 3. 文件变更

详见 `DELTA_FILE_MANIFEST_M13.txt`。

## 4. 数据库迁移

新增迁移：

```text
20260626_0011_m13_private_notebooks
```

从 M12 升级后 latest schema 应为：

```text
20260626_0011_m13_private_notebooks
```

## 5. 接口与数据契约

新增 API：

```text
GET    /api/private-notebooks
GET    /api/private-notebooks/{notebook_id}
GET    /api/private-notebooks/{notebook_id}/pages
POST   /api/private-notebooks/{notebook_id}/pages
GET    /api/private-notebooks/pages/{page_id}
PATCH  /api/private-notebooks/pages/{page_id}
PATCH  /api/private-notebooks/pages/{page_id}/decoration
POST   /api/private-notebooks/pages/{page_id}/blocks
PATCH  /api/private-notebooks/blocks/{block_id}
POST   /api/private-notebooks/pages/{page_id}/delete-proposal
POST   /api/private-notebooks/pages/{page_id}/promote-to-public-core
POST   /api/private-notebooks/context-snippets
```

权限契约：

```text
system_identity_type = core_ai
core_ai_binding = notebook.core_ai_type
```

以上二者同时成立时，模型才可访问自己的 Notebook。不得从 API model id、显示名或品牌字符串推断核心身份。

## 6. 测试命令与真实结果

```text
PYTHONPATH=src pytest -q tests/test_m13_private_notebooks.py
9 passed

PYTHONPATH=src pytest -q
120 passed, 1 warning, 100 subtests passed

PYTHONPATH=src python scripts/static_check.py
Static check passed.

PYTHONPATH=src python scripts/check_format.py
Format check passed.
```

## 7. 已知风险

- Shell 面板是最小验收入口，不是最终 Notebook UI。
- 当前 Notebook context provider 使用摘要/块引用的轻量匹配，不是向量检索。
- 重要长期判断的细粒度 UI 仍待后续模块增强。

## 8. 下一模块可依赖内容

- 可依赖四套 Notebook 专表和初始页面。
- 可依赖后端显式身份判权。
- 可依赖 non-core 全路径拒绝。
- 可依赖绿区装修自动应用与日志区分。
- 可依赖重要页删除和晋级 public_core 的 Pending Change 闸门。
- 可依赖 Context Builder `private_notebook` 摘要/块引用记录。

## 9. 下一模块禁止假设的内容

- 不要假设 Notebook 已有复杂富文本编辑器。
- 不要假设 Notebook 有向量检索。
- 不要假设核心 AI 可以互读 Notebook。
- 不要假设外接模型或 compression_worker 可以读取 Notebook。
- 不要假设 UI 隐藏按钮等于权限安全。

## 10. 冲突与保守处理

- 如显示名称、上游模型 ID 与 `core_ai_binding` 冲突，以 `core_ai_binding` 为准。
- 如模型名包含 Claude/GPT/Gemini/Grok 但未显式绑定为对应 core_ai，按非核心模型处理。
- 如 Notebook 晋级 public_core 与 M12 规则冲突，以 M12 的 candidate/active 确认机制为准。
