# ADR 0001: shell 控制命令通过哨兵行与宿主协作

## 状态

Superseded by ADR 0004

## 背景

`llm-tty_v0.1.md` 把 `ask_user` 和 `task_done` 设计成 PATH 中的普通命令。

直接按这个形式实现会遇到两个硬问题：

- `task_done` 作为子进程执行时，`exit 0` 不能结束父 shell
- `ask_user` 在 pty 内读取标准输入时，读到的是模型所在 tty，而不是启动 `llm-tty` 的真实用户终端

如果不先解决，第一版闭环无法成立。

## 决策

保留“LLM 通过 shell 命令触发控制动作”的外部形态，但命令本身只负责输出约定的哨兵行，由宿主进程识别并处理：

- `ask_user "问题"` 输出 `__LLM_TTY_ASK_USER__:问题`
- `task_done "原因"` 输出 `__LLM_TTY_TASK_DONE__:原因`

宿主进程检测到：

- `ASK_USER` 时，在真实用户终端提示输入，再把答案写回 pty
- `TASK_DONE` 时，记录原因并主动结束 shell 会话

## 结果

优点：

- 仍然保持“命令即协议”，没有引入 JSON tool schema
- 能实现第一版真正可运行的用户交互闭环
- shell 侧脚本非常简单

代价：

- 控制动作不再只靠 shell 自身完成，而是需要宿主进程配合
- 宿主进程需要在送给模型前剥离哨兵行，避免污染上下文
