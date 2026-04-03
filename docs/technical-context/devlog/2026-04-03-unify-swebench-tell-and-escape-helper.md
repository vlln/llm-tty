## Context

实例 launcher 同时生成 `tell` 和 `escape` 两份 helper 脚本，虽然行为接近，但会造成两类问题：

- 退出链路出现双份实现，容易在一边修复后另一边继续漂移
- shell 字符串拼接量变大，运行时错误更隐蔽

## Change

- 保留单一的消息发送 helper 逻辑
- `tell` 作为真实可执行文件
- `escape` 只作为指向 `tell` 的别名入口
- helper 根据自身调用名决定发送普通消息还是 `__LLM_TTY_ESCAPE__`

## Result

- 退出路径和消息路径共享同一套实现
- launcher 注入逻辑更短，更容易检查
- 后续再改 tell transport 时，不需要同步维护两份脚本
