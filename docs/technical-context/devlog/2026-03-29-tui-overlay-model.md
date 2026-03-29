# 2026-03-29 TUI 切换到正文缓冲区 + overlay 模型

## 背景

此前 `tui.py` 直接把 `tty.input` / `tty.output` 事件写回真实终端，再用 ANSI 光标控制临时绘制 spinner 和 tell 输入提示。该路径会与 shell prompt 争用同一套终端光标状态，反复出现 prompt 被覆盖、右移或消失的问题。

## 变更

- TUI 不再把事件 `raw_text` 直接 `os.write` 回终端
- 新增正文缓冲区：正文只由 `tty.input` / `tty.output` 事件追加生成
- spinner 和 tell 输入提示 `> ` 改为本地 overlay，只参与显示，不写回 PTY / events / context
- 每次重绘由 TUI 统一组合：正文层 + overlay 层

## 当前边界

- 目标是“看起来像真实 shell”，而不是严格逐字节复写真实终端状态
- 正文语义仍只来自事件流
- 本地 overlay 目前仅允许两种 UI：spinner 与 tell 输入提示
- 复杂 ANSI / 全屏程序仍不在当前前端的稳定支持范围内
