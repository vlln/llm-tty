# 2026-03-28 初始 E2E Smoke Test

## 目标

基于 `docs/technical-context/design/llm-tty_v0.1.md`，对当前已实现系统做第一轮端到端测试，验证以下链路是否可用：

- `source .env` 加载模型配置
- 启动 `llm-tty`
- 用户 prompt 进入上下文
- 模型输出被写回 shell
- shell 输出被回收并再次送回模型
- 模型通过约定协议向用户汇报

## 环境事实

- 当前仓库根目录：`/home/vlln/Project/llm-tty`
- `.env` 中已设置 `LLM_API_KEY`、`LLM_MODEL`、`LLM_BASE_URL`
- 运行命令需要使用 `python3`，当前 shell 没有 `python`

## 用例 1：最小可用链路

执行命令：

```bash
source .env && python3 -m llm_tty.main "请先执行 pwd 和 ls，仅确认你能操作 shell；确认后用 tell 简要汇报结果。"
```

观察结果：

- 会话正常启动并创建 `session/<session_id>/trajectory/context.jsonl`
- 模型成功执行 `pwd` 与 `ls`
- shell 输出被正确采集并进入上下文
- 模型最终输出 `tell "当前目录：..."`
- 用户输入 `/exit` 后会话正常结束

结论：

- 当前系统已经具备最基础的“用户 -> LLM -> shell -> LLM -> 用户”闭环

## 用例 2：仓库检查任务

执行命令：

```bash
source .env && python3 -m llm_tty.main "请阅读 docs/technical-context/design/llm-tty_v0.1.md 与 llm_tty/*.py，判断当前实现和设计文档相比还缺什么。你需要先自行检查文件，再用 tell 给出 2-3 个最关键差异。"
```

观察结果：

- 模型能够连续执行多轮 shell 命令，主动检查设计文档和源码
- 会话轨迹完整记录在 `session/20260328T154704250354Z/trajectory/context.jsonl`
- 模型在准备汇报时，先输出了 `tell "..."` 作为 shell 命令，触发 `Command 'tell' not found`
- 随后模型再次输出 `tell "..."`，这次被主程序拦截并转成用户可见消息

结论：

- 连续多步任务链路基本可用
- 但“模型回复文本”和“shell 命令”之间的边界仍然不稳定，当前 system prompt 还不足以稳定约束协议

## 当前发现

1. 设计文档 `v0.1` 中的 `ask_user` / `task_done` 命令协议尚未落地到当前实现。
2. 当前实现实际采用的是 `tell "..."` 协议和 curses TUI 交互，这与 `v0.1` 文档描述已经发生偏移。
3. `bin/` 目录虽然存在，但本轮测试未发现 `ask_user` / `task_done` 被接入运行主路径。
4. `python` 命令不存在，若模型默认使用 `python`，真实任务中会直接撞到环境错误。

## 下一步建议

- 先统一“设计文档协议”和“当前实现协议”，避免继续混用 `ask_user/task_done` 与 `tell`
- 增加一个非交互 smoke 脚本，固定验证启动、调用模型、执行一条 shell 命令、生成 session 轨迹
- 补一轮更贴近目标任务的 e2e：让模型在一个小仓库里读代码、改代码、跑测试，再观察停机行为
