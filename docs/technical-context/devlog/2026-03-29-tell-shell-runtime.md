# 2026-03-29 tell 改为 shell runtime 注入

## 变更

将 `tell` 从“runtime 直接识别 LLM 输出文本”改为“启动 session 时向 bash 注入 shell function”。

## 实现要点

- 宿主在启动 pty 前创建控制管道
- 用 `bash --rcfile` 注入 runtime rcfile
- rcfile 中定义 `tell()`，通过 `LLM_TTY_CONTROL_FD` 向宿主发送控制消息
- `PTYBridge` 同时监听 pty 输出与控制管道
- runtime 收到 `tell` 事件后切换 TUI 到等待用户输入状态

## 动机

- 让 `tell` 成为真实 shell 环境的一部分
- 避免 pty 输出中混入控制哨兵
- 消除“shell 执行 tell 报错，但宿主又把它识别成 tell”的双重语义
