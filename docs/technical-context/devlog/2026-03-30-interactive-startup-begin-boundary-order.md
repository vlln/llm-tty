# 2026-03-30 interactive startup begin boundary order

## 背景

`docker` / `ssh` launcher 使用 `interactive_startup` 时，`runtime.complete_startup()` 会先把 PTY 原始输出直接写到当前终端，再进入 TUI 主循环。

此前 begin banner 只在 `TUI.run()` 里输出，因此交互环境的首个 prompt 会出现在 `----- llm-tty begin -----` 之前。

## 修复

- `main.py` 统一负责输出 begin/end banner
- `interactive_startup` 路径下，先输出 begin，再执行 `runtime.complete_startup()`
- `TUI` 不再负责任何会话边界输出，只负责会话内部事件流与 tell 交互

## 结果

- docker / ssh 环境的 begin banner 顺序与 local 环境一致
- 交互启动阶段的原始 PTY 输出不会再跑到 begin 前面
- begin/end 的 ownership 回到 `main`，边界更清晰
