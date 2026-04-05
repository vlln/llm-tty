# 2026-03-30 shell tell 命令包装

## 背景

shell 示例环境此前直接把：

```bash
curl -X POST "$LLM_TTY_TELL_URL" -d "tell=..."
```

暴露给 agent。

这在 transport 上能工作，但语义有偏差：

- `curl` 看起来像一次普通网络请求
- tell 在实际语义上却是一个同步控制点
- 它的本质是“交还控制权并等待用户回复”，不是“抓取一个可能超时的 HTTP 资源”

## 本次改动

- 仓库内置 shell launcher 不再直接把 `curl` 暴露给环境
- local / ssh / docker 三个 shell launcher 都会在启动时注入一个临时 `tell` 可执行文件
- `tell` 对 shell 来说是环境原生命令；其底层 transport 仍可继续使用 tell server + HTTP
- 默认 local shell 的 startup ready command 改为 `tell "请提供当前任务或下一步目标"`

## 当前边界

- `llm-tty` 核心仍只负责提供 tell server 与中性信道坐标
- “如何把 tell server 映射成环境原生交互方式”仍属于 launcher / environment 责任
- shell 环境当前选择映射成 `tell` 命令
- 其他环境可以映射成游戏内命令、日志触发器、DSL 指令或 sidecar 代理
