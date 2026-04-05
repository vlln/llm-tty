# ADR 0007: session storage is split into events and context

## 状态

Accepted

## 背景

此前实现同时维护了：

- `trajectory/context.jsonl`
- `tty.log`
- TUI 内部对话投影

这会导致同一事实在多个位置重复记录，再依赖 prompt 猜测、echo 剥离和补写逻辑去拼装 `stream`。结果是：

- 命令和 prompt 双重显示
- `curl tell` 响应被误当作普通 user 输出
- `Ctrl-C` 等控制输入难以正确建模

## 决策

执行事实使用单一事件流：

- `session/<session_id>/events.jsonl`

每一行是一个顺序事件，最小字段为：

```json
{"ts":"2026-03-29T04:00:00.000000+00:00","type":"tty.output","data":{"raw_text":"..."}}
```

当前主事件类型收敛为：

- `session.started`
- `runtime.error`
- `session.ended`
- `tty.input`
- `tty.output`

上下文单独写入：

- `session/<session_id>/trajectory/context.jsonl`

## 派生视图

- `stream` 只消费 `tty.input` / `tty.output` 事件

## 结果

优点：

- 执行事实和上下文各写一次，不再双写到事件流
- `stream`、调试和上下文恢复的职责更直接
- 不再依赖 `seq`、也不默认依赖 `base64`
- 不再重复记录 `assistant.output` / `user.input` 等旧事件

代价：

- 存储不再是单一文件
- 用户回复控制不再通过事件协议表达，而改走 TUI 与 tell server 的直接通道
- 旧的 `tty.log` 模型被废弃
