# V42-BE-SANDBOX-01-R1

## 范围

在 POST-PROMPT01 基线上将 M26 受确认子进程升级为版本化 SANDBOX01 合同。执行前冻结代码、输入清单、owner、限制、Runner 源码和策略 Hash；执行时使用隔离解释器、最小环境、Python audit hook、工作目录边界、禁网、禁 subprocess/ctypes 与输出限额。

## 诚实边界

POSIX 使用 CPU、地址空间、文件大小、进程数和文件描述符限制。Windows 当前使用 timeout、audit hook、路径和输出限制，明确报告尚未附加 Job Object，因此不声称容器或 VM 级隔离。

## 权限与上下文

Sandbox 不是权限主体。可信结果仍必须绑定同 Space/Turn/Model 的统一调用收据，默认 available，只有用户显式 grant 且 Context Builder 明确选择后才能进入模型上下文。

## 未包含

不做最终前端、视觉、完整交互、TUI 外观、具体 Room、AI 沙盒游戏 Room、任意 pip install 或网络执行。
