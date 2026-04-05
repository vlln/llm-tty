# ADR 0006: 分离 tty core 与 boundary detectors

## 状态

Accepted

## 背景

此前实现逐渐把系统中心从“tty”滑向了“bash runtime”：

- `PTYBridge` 直接假设启动的是 `bash`
- `tell` 被实现成 bash 注入逻辑
- runtime 中混入了 prompt、echo、shell 控制流等语义

这与项目原始目标不一致。`llm-tty` 应该先是 tty，再在少数环境上叠加强边界检测。

## 决策

将架构明确拆成两层：

### tty core

职责：

- 启动任意前台程序
- 读写 pty
- 按静默超时与最大帧时长切帧
- 不解释 shell 语义

### boundary detectors

职责：

- 在识别到已知环境特征时做少量启发式
- 处理 prompt 这类强边界检测

boundary detectors 是可选增强层，不是系统本体。

## 当前实现

- `pty_bridge.py` 是 tty core
- `boundary_detectors.py` 是强边界检测层
- 当前只内置了针对常见 shell prompt 的 detector
- 用户通信不再依赖 shell 注入命令，而是通过本地 HTTP tell endpoint
- `events.jsonl` 保留会话事件，`stream` 视图直接消费其中的 `tty.input` / `tty.output`

## 结果

优点：

- 架构边界清晰
- 可以运行任意 tty 前台程序，不再绑定 bash
- `stream` 终于基于真实 tty 输出，而不是对话消息投影

代价：

- 强边界检测目前仍然偏向常见 shell prompt
- `stream` 当前仍不解释复杂全屏控制序列
