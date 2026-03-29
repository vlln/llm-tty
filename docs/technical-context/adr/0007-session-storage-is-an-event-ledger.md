# ADR 0007: session storage uses a single event ledger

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

会话主存储改为单一事件流：

- `session/<session_id>/events.jsonl`

每一行是一个顺序事件，最小字段为：

```json
{"ts":"2026-03-29T04:00:00.000000+00:00","type":"tty.output","data":{"text":"..."}}
```

当前事件类型至少包括：

- `session.started`
- `assistant.output`
- `user.input`
- `control.ask_user`
- `control.user_reply`
- `tty.input`
- `tty.output`
- `session.ended`
- `context.message`
- `context.reset`

## 派生视图

- `trajectory/context.jsonl` 不再是主存储
- 它由 `context.message` / `context.reset` 事件派生并重建
- `stream` 只消费 `tty.input` / `tty.output` 事件

## 结果

优点：

- 单一事实源，避免多处重复记录
- 可以同时支撑 `stream`、`dialog`、调试和上下文恢复
- 不再依赖 `seq`、也不默认依赖 `base64`

代价：

- `stream` 和 `context` 都要显式做派生
- 旧的 `tty.log` 模型被废弃
