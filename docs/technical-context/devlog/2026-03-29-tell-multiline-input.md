# 2026-03-29 tell 输入态支持多行编辑

## 背景

`tell` 等待用户回复时，TUI 原先退回 canonical mode 并调用 `readline()`，只能提交单行输入，无法把 `Ctrl+J` 当作显式换行。

## 变更

- `llm_tty/tui.py` 的 tell 输入态改为 raw 模式下逐字节处理
- `Enter` 继续作为提交键
- `Ctrl+J` 映射为插入 `\n`
- 本地重绘输入缓冲区时，首行显示 `> `，后续行显示两个空格，保证视觉对齐

## 验证

- 新增 `tests/test_tui.py`
- 覆盖空缓冲区和多行缓冲区的格式化输出

## 后续修正

- 初版实现使用了 `ESC[J` 从 reply 锚点清到屏幕末尾，导致输入区下方已有内容被一并擦除
- 后续改为按 reply 已渲染行数逐行清理，只更新当前输入块
- 进一步修正启动路径：无 CLI prompt 时，首条任务改回由 TUI 本地采集，再启动 session；避免 shell prompt 闪现后立刻被 tell 输入态覆盖
