# 2026-03-31 add swebench harness

新增独立目录 `swebench_harness/`，把 SWE-bench 风格评测适配层从 `llm-tty` 主流程中拆开。

本次包含：

- `swebench_harness/SYSTEM.md`
- `swebench_harness/COMPACT.md`
- `swebench_harness/start-swebench.sh`
- `swebench_harness/run_instance.py`

设计点：

- `llm-tty` 核心继续只负责“launcher + PTY + tell/escape 退出”
- SWE-bench 语义通过独立 system prompt 和 launcher 约束，不把 patch 导出逻辑塞回主运行时
- 主入口新增 `--system-file` / `--compact-file`，允许这类外部 harness 复用同一个运行时，但替换提示文件

这样之后如果继续接更正式的 benchmark harness，也可以沿着“外层编排 + 独立提示/launcher”的方向扩展，而不是把 `llm-tty` 本体做成内置 benchmark 框架。
