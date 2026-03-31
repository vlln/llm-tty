# 2026-03-30 tell URL should not come from external env

## 问题

此前 `main.py` 会直接读取外部 `LLM_TTY_TELL_URL` 并透传给 launcher。

这会导致 tell transport 和其他外部服务地址发生混淆：一旦环境变量被错误设置，shell 内的 `tell` 命令就会把请求发到完全无关的服务上，常见现象是返回 `405 Method Not Allowed`。

## 结论修正

远端 tell 部署仍然需要显式 URL，因此不能把 `LLM_TTY_TELL_URL` 降成内部细节。

最终收敛为：

- `LLM_TTY_TELL_URL` 是唯一真值
- 它必须是带显式端口的完整 URL
- 核心从该 URL 解析出 `LLM_TTY_TELL_HOST` / `LLM_TTY_TELL_PORT`
- launcher 只消费这组已解析好的派生值

## 结果

- tell 通道的唯一来源明确，不再出现 URL/PORT 双源冲突
- 一旦 URL 缺少端口，程序会在启动期直接报错，而不是在运行中把 tell 发错地方
