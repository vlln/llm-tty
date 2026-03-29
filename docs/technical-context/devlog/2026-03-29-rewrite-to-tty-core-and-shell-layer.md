# 2026-03-29 重写为 tty core + boundary detectors

## 目标

彻底移除“系统本体等于 bash runtime”的隐含假设，回到 `llm-tty` 的原始边界。

## 变更

- 重写 `pty_bridge.py`，改为纯 tty core
- 新增 `boundary_detectors.py`，把强边界检测移到独立层
- 重写 `runtime.py`，只编排 tty session
- `SYSTEM.md` 改回 tty-first 语义
- CLI 新增 `--command`，允许显式指定前台程序
- 新增 `session/<session_id>/events.jsonl`，作为会话主事件流
- `Ctrl+O` 的 `stream` 视图改为退出 curses，直接回放事件流中的 `tty.input` / `tty.output`

## 当前状态

- 默认会启用 boundary detector
- `python -q` 等其他程序：只走 tty core
- 用户通信：通过本地 HTTP tell endpoint + `curl`
- TUI：已删除 `dialog`，只保留单一 `stream`
- `stream`：只消费事件流里的 `tty.*`，不再是对话消息投影
- runtime 不再直接调用 TUI
- TUI 改为只 tail `events.jsonl`，并直接监听 tell 请求、回传用户回复
- TUI 增加了两个轻量 UX：LLM 生成时的底部 spinner、以及 tell 输入时固定 `> ` 前缀
- spinner 直接由 `context.message(role=user/assistant)` 推导，不再依赖额外事件
- spinner 所在的底行现通过滚动区域单独保留；同时修正了设置滚动区域时光标被错误重置到左上角的问题
- `tty.input` 现已收敛为“一次已提交输入的可见文本”；不再记录提交换行，也不再依赖 input echo 剥离
- boundary module 现在统一承载边界逻辑：内部同时处理通用 `idle/EOF` 与强边界检测
- 强边界检测已收窄为高置信 ready prompt；continuation prompt 不再直接结束一轮
- 启动时的初始 `curl ... tell=已就绪...` 改为真实送入 shell，同时写入 context，而不再伪造视图事件
- `phase.changed`、`control.ask_user`、`control.user_reply` 已从主事件协议中删除
- `assistant.output`、`user.input` 也已删除；会话语义统一只保留在 `context.message`

## 验证

- 默认 `bash` 会话中，模型执行 `curl -X POST ${LLM_TTY_TELL_URL} -d "tell=..."` 后，TUI 正常解锁
- `--command "python3 -q"` 会话中，模型可以直接与 Python REPL 交互并退出
