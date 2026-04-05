# ADR 0002: Prompt 与 Context 轨迹改为文件驱动

## 状态

Accepted

## 背景

第一版实现里，system prompt 和 compact prompt 写在 Python 代码中，运行中的消息历史也只存在内存里。

这带来两个问题：

- prompt 调整需要改代码，不利于快速实验
- compact 前后的上下文不可审计，不利于分析模型行为

## 决策

改为：

- 项目根目录的 `SYSTEM.md` 作为 system prompt
- 项目根目录的 `COMPACT.md` 作为 compact prompt
- 每个 session 将当前上下文持续写入 `session/<session_id>/trajectory/context.jsonl`
- compact 触发时，将旧的 `context.jsonl` 重命名为 `context-xxxx.jsonl`，再把 compact 后的新上下文重写到新的 `context.jsonl`

## 结果

优点：

- prompt 迭代不再需要改 Python 代码
- 可以直接查看 compact 前后的上下文演化
- session 行为具备可审计性

代价：

- runtime 引入了额外文件 I/O
- compact 后的 `context.jsonl` 不再是“完整原始历史”，而是“当前活跃上下文”
