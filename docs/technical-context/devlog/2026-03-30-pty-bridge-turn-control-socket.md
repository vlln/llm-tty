# 2026-03-30 PTYBridge turn control socket

## 背景

此前 runtime 直接持有 `TellHub` / `TellServer`，并通过 `tell_hub.is_busy()` 阻止空闲帧被当作一轮结束。

这有两个问题：

- runtime 知道了本不该知道的 tell 细节
- tell 等待用户回复的状态是进程内共享对象，不利于继续把入口收敛成更薄的启动器

## 本次改动

- 删除 runtime 对 `TellHub` / `TellServer` 的直接依赖
- `PTYBridge` 新增本地 Unix socket 控制面
- tell 子系统通过极小协议控制 bridge 的 turn 流控：
  - `pause_turn`
  - `resume_turn`
  - `shutdown`
- tell server 收到请求后先通知 bridge 暂停 turn 结束判定，等 TUI 提交回复后再恢复

## 结果

- runtime 重新只关心 PTY 输入输出与边界
- tell server 与 PTYBridge 之间改为显式 IPC，而不是共享 Python 状态
- `main.py` 更接近纯装配器，后续继续收敛成语言无关启动器会更直接
