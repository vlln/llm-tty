# ADR 0004: `tell` 是唯一的人机切换命令

## 状态

Accepted

## 背景

之前的实现区分了 `ask_user` 和 `task_done`，但新的交互模型不再把“向用户提问”和“任务告一段落”视为两类不同控制动作。

在这个模型里，一旦模型要把控制权交还给用户，本质上都是暂停自治执行，等待用户决定下一步。

## 决策

移除 `ask_user` / `task_done` 主路径，只保留：

- `tell "question"`
- `tell "结论"`

`tell` 通过 shell 命令输出哨兵行，宿主进程检测到后：

1. 在 TUI 中展示 `tell` 内容
2. 暂停代理执行
3. 解锁输入，等待用户下一条消息
4. 将用户消息追加到当前 conversation context
5. 继续同一会话

上下文持久化只保存标准 chat transcript：

- `role`
- `content`

不额外保存 `source` 或隐藏前缀；TUI 渲染与 resume 恢复依赖 `tell` 语义和消息时序推断“这条 user 是真人输入还是 shell 输出”。

用户若输入 `/exit`，则结束当前会话。

`resume` 只支持显式传入 `session_id` 恢复，不提供交互式 session 选择器。

## 结果

优点：

- 用户接管语义统一
- 支持“任务结束后继续追问”这类连续对话
- 交互模型更接近 coding agent

代价：

- 不再有“模型主动终止整个程序”的单独命令
- `--resume` 恢复的是 conversation context，不是原始 shell 进程状态
