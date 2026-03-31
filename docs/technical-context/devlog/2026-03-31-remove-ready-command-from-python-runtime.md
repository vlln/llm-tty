# 2026-03-31 remove ready_command from python runtime

`ready_command` 已从 Python 运行时与 launcher metadata 中移除。

原因：

- 该字段本质上是在让 Python 核心替 launcher 执行一条启动动作
- 这会把“环境描述”和“环境启动编排”混在一起
- print 模式引入后，这层逻辑更加不对称，也不利于后续做纯 launcher 驱动的 benchmark 接入

调整后：

- `EnvironmentSpec` 只保留环境描述字段
- `runtime` 不再在空 prompt 时自动发送 startup tell
- 是否在启动后主动请求任务，完全由 launcher 自己决定

这样 Python 核心只负责读取 metadata、启动环境、驱动 LLM turn loop，不再代替环境执行启动期动作。
