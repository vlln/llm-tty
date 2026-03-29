# 2026-03-29 重写为 tty core + shell layer

## 目标

彻底移除“系统本体等于 bash runtime”的隐含假设，回到 `llm-tty` 的原始边界。

## 变更

- 重写 `pty_bridge.py`，改为纯 tty core
- 新增 `shell_layer.py`，把 bash 特化移到独立层
- 重写 `runtime.py`，只编排 tty session
- `SYSTEM.md` 改回 tty-first 语义
- CLI 新增 `--command`，允许显式指定前台程序
- 新增 `session/<session_id>/tty.log`，持久化 pty 原始输出
- `Ctrl+O` 的 `stream` 视图改为退出 curses，直接回放 `tty.log`
- 为了重建完整瀑布流，非 pty 的用户输入也会补记到 `tty.log`

## 当前状态

- `bash`：支持 shell layer
- `python -q` 等其他程序：只走 tty core
- 用户通信：通过本地 HTTP tell endpoint + `curl`
- `stream`：真实终端回放模式，不再是对话消息投影

## 验证

- 默认 `bash` 会话中，模型执行 `curl -X POST ${LLM_TTY_TELL_URL} -d "tell=..."` 后，TUI 正常解锁
- `--command "python3 -q"` 会话中，模型可以直接与 Python REPL 交互并退出
