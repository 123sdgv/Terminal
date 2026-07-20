# M11｜Space / Object 记忆卡交接

## 已完成

M11 增量实现了局部记忆卡：

- `memory_cards`
- `memory_links`
- `/api/memory/*`
- Context Builder 的 `space_memory` / `object_memory` 接入
- Memory Panel 最小验收 UI
- PendingChange applier for memory card activation / update / archive / promotion shell
- memory access / write / update / archive / promotion logs

## 关键边界

M11 的记忆层只服务当前 Space / Object 局部上下文，不与公共长期记忆或核心 AI 私人 Notebook 混池。

`owner_scope` 允许：

```text
object
cabinet
app_room
public_core
```

其中 `public_core` 仅是 M11 晋级外壳候选，不做向量化、不做公共召回。

## Context Builder 规则

`memory_mode` 局部部分：

```text
0: 不读 memory_cards
1: 只读当前 object active cards
2: 读当前 object + parent cabinet + parent app_room active cards
3: M11 仍只读局部 cards，不接 public vector / notebook / bridge
```

默认只发送：

```text
title
summary
tags
owner_scope
```

全文展开必须显式进入 `metadata.memory_full_card_ids`，并写入 context item metadata：

```json
{
  "delivery_mode": "full_content",
  "full_content_sent": true
}
```

默认摘要模式：

```json
{
  "delivery_mode": "summary_only",
  "full_content_sent": false
}
```

## 写入规则

AI / compression worker / external model 生成的记忆写入 API 后端强制为：

```text
status = candidate
```

正式变更必须走：

```text
pending_changes
```

M11 新增 applier：

```text
memory_card.activate_candidate
memory_card.update
memory_card.archive
memory_card.promote_to_public_core_shell
memory_card.mark_deprecated
memory_card.mark_conflicted
```

## UI

M10 右侧 Memory tab 已扩为最小验收 UI：

- 显示 current Space / Object / Cabinet / App Room
- 按 status 过滤卡片
- 展开全文
- candidate 提议确认 active
- active 提议归档
- active 提议晋级 public_core shell

前端只调用后端 API，不直接读数据库，不自行判权。

## 测试

新增：

```text
tests/test_m11_memory_cards.py
```

覆盖：

- migration
- candidate 过滤
- sibling object 隔离
- memory mode 1/2
- summary/full context record 区分
- external model full read confirmation
- archive history/log preservation
- API + shell/health flags

## 下个里程碑注意

M12 可以继续公共核心长期记忆和向量召回，但不要复用 M11 的局部 retrieval 查询直接做 public memory RAG。

M13 私人 Notebook 不应存成 `memory_cards`，应单独建 notebook/page/block 体系。
