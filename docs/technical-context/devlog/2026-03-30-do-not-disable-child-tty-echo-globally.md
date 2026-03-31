# 2026-03-30 do not disable child tty echo globally

## 背景

此前 `PTYBridge.start()` 在子进程启动后，会直接关闭从属 tty 的 `ECHO`。

这样虽然能减少 shell 命令回显，但副作用更大：

- `interactive_startup` 阶段用户输入 `ssh yes/no` 确认时看不到自己的输入
- 这破坏了“startup handoff 尽量接近原生前台交互”的目标

## 判断

全局关闭 child tty 的 `ECHO` 是错误策略。

shell 命令回显是否进入 LLM 视角，应该由 `PTYBridge` 的 submit echo 过滤负责，而不是靠修改整个前台 tty 的交互语义。

## 修复

- 删除 `PTYBridge.start()` 中对子 tty `ECHO` 的关闭
- 保留 `handoff_stdio_until_boundary()` 的本地 raw 模式控制，避免本地终端双重回显

## 结果

- SSH 首次连接确认提示重新具备原生输入回显
- 密码是否回显继续由前台程序自行决定
- 普通 shell 命令回显仍由 submit echo stripping 过滤
