# 2026-03-30 submit echo was being fed back to llm

## 背景

shell 环境里，AI 发送的命令会先被前台 shell 回显到 PTY，再真正执行。

此前 `PTYBridge` 只会在很窄的场景下清理一段换行前缀，没有把“刚刚由 runtime 送进去的那条命令回显”从输出流里剥掉。

## 现象

- startup `ready_command` 的 `tell "..."` 会先以 `tty.output` 回来
- runtime 把这段回显当作新的 user 输出写进 trajectory
- LLM 看到的上一条 user 内容不是 Superviser 的回复，而是它自己刚发送过的 `tell`
- 之后就会继续编造新的 `tell` / shell 命令，看起来像“状态没有锁定”

## 修复

- `PTYBridge.send_text()` 记录本次提交期望出现的 shell 回显字节
- 读取 PTY 输出时，优先剥离这段 submit echo
- 该逻辑支持回显跨多个 chunk 分片，不依赖“必须在第一块输出中完整出现”
- 删除了之前围绕 `control grace` 增加的错误补丁

## 结果

- `tell "..."` 不再以 user 身份回流到上下文
- 普通 shell 命令回显也不会再污染 LLM 视角
- 状态锁定重新只依赖 tell 子系统本身，而不是额外的竞态补丁
