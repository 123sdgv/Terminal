# CLI Engine

此目录用于放置经过裁剪和改造的代码代理引擎。

设计原则：

1. 产品和用户界面统一称为 CLI。
2. CLI 不是 Room，也不是第五个核心 AI。
3. CLI 是当前主房间和当前核心 AI 可调用的代码工程能力。
4. CLI 不直接读取私人记忆、Notebook 或数据库。
5. CLI 所有上下文由私人 AI 终端 Context Builder 提供。
6. CLI 文件修改必须在临时工作区完成。
7. 正式写入必须生成 change set，并进入 pending change 确认流程。
8. CLI 不拥有最终权限；Permission Kernel 是唯一裁决者。
9. 初期保持为独立子进程，不与 Python 后端源码硬编译在一起。
10. 原开源项目的 LICENSE、NOTICE 和第三方声明必须保留。
