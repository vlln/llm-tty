# ADR 0006: 分离 tty core 与 shell layer

## 状态

Accepted

## 背景

此前实现逐渐把系统中心从“tty”滑向了“bash runtime”：

- `PTYBridge` 直接假设启动的是 `bash`
- `tell` 被实现成 bash 注入逻辑
- runtime 中混入了 prompt、echo、shell 控制流等语义

这与项目原始目标不一致。`llm-tty` 应该先是 tty，再在少数环境上叠加 shell 特化。

## 决策

将架构明确拆成两层：

### tty core

职责：

- 启动任意前台程序
- 读写 pty
- 按静默超时与最大帧时长切帧
- 不解释 shell 语义

### shell layer

职责：

- 在支持的 shell 上做少量启发式
- 处理 prompt 检测
- 处理 echo 剥离

shell layer 是可选增强层，不是系统本体。

## 当前实现

- `pty_bridge.py` 是 tty core
- `shell_layer.py` 是 shell layer
- 当前只有 `bash` 启用 shell layer
- 用户通信不再依赖 shell 注入命令，而是通过本地 HTTP tell endpoint
- `session/<session_id>/tty.log` 保留 pty 原始输出，`stream` 视图直接消费这份日志

## 结果

优点：

- 架构边界清晰
- 可以运行任意 tty 前台程序，不再绑定 bash
- `stream` 终于基于真实 tty 输出，而不是对话消息投影

代价：

- 非 bash shell 需要后续单独适配
- `stream` 当前只做 ANSI 剥离后的文本展示，尚不解释复杂全屏控制序列
