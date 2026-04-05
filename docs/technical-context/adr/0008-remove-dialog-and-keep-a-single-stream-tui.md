# ADR 0008: remove dialog mode and keep a single stream TUI

## 状态

Accepted

## 背景

此前前端同时维护：

- `dialog`：高层消息投影
- `stream`：尝试重放 `tty.input` / `tty.output`

两套视图共享同一会话，但语义并不一致：

- `dialog` 需要宿主控制事件参与渲染
- `stream` 只应该显示真实 tty 事件
- 在两种视图之间切换时，终端状态无法稳定重建

结果是长期出现：

- prompt 与命令重叠
- 相同内容在两种语义之间重复显示
- `curl tell` 的用户回复被错误混入 tty 流

## 决策

删除 `dialog`，只保留单一 `stream` 前端。

具体约束：

- TUI 只消费 `tty.input` / `tty.output`
- 用户回复控制不再通过 `events.jsonl` 传播
- TUI 直接监听 tell 请求，并把输入回复给 tell server
- 启动时的初始 `curl ... tell=已就绪...` 必须真实送入 shell，而不是伪造显示
- 等待用户回复时，TUI 只提供临时本地编辑态；真正进入 `stream` 的仍然是前台程序的 tty 事件

## 结果

优点：

- 只有一个前端语义，不再需要双视图同步
- `stream` 边界清晰，只忠于真实 tty
- 删除了大量为 `dialog` 服务的拼接和投影逻辑

代价：

- 不再提供聊天式消息视图
- 用户回复阶段的本地输入态只是 UI 临时行为，不是事件回放的一部分
