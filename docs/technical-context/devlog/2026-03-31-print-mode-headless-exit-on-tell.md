# 2026-03-31 print mode headless exit on tell

新增 `-p/--print` 模式，用于脚本化和非 TUI 场景。

本次约束明确收窄为：

- print 模式不启动 TUI
- CLI prompt 直接作为首条用户消息
- 只把 `tty.output` 直接打印到 stdout
- 一旦环境内部触发 `tell`，会话请求停止并以正常退出结束

这样先提供一个最小 headless 接口，后续如需对接 benchmark 或 patch 导出，再通过新的 launcher / tell 出口协议继续扩展，而不是先把 `llm-tty` 主流程做成复杂的多模式执行器。
