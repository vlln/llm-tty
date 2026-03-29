# llm-tty

把 LLM 直接接进一个真实的 `tty`，让它像人一样坐在终端前操作 shell。

项目刻意不做 tool schema、函数调用封装、命令白名单或额外 agent 抽象。模型看到的是 shell 输出，模型回复会被直接作为键盘输入写回 pty。

## 当前实现

- 后端：Python 标准库 `pty` + `urllib`
- 前端：`curses` TUI
- shell：交互式 `bash`
- 人机切换协议：启动 session 时向 shell 注入 `tell` function
- 会话轨迹：落盘到 `session/<session_id>/trajectory/context.jsonl`

## 工作方式

主循环大致如下：

1. 启动交互式 `bash`
2. 读取 pty 输出，直到 prompt 出现或短暂无输出
3. 把 shell 输出追加进上下文
4. 调用 LLM chat completion
5. 若回复是 `tell "..."`，把控制权交还给用户
6. 否则把回复直接写回 pty，继续下一轮

`tell` 是当前唯一的人机切换命令。它不是宿主对 LLM 文本的特殊解析，而是在启动 shell 时注入的真正 shell function；函数通过独立控制管道把消息发回宿主，再由 runtime 通知 TUI。

用法：

- `tell "请提供下一步目标"`：暂停代理，等待用户输入
- `tell "问题已定位，建议修复 ..."`：向用户汇报阶段结论，继续等待用户决定

用户输入 `/exit` 会结束当前会话。

## 项目结构

```text
llm_tty/
  main.py          # 入口，启动 TUI 和 session worker
  runtime.py       # 会话主循环
  pty_bridge.py    # pty 创建、读写、shell 退出检测
  llm_client.py    # OpenAI-compatible chat completion client
  context.py       # conversation 追加与压缩
  frame.py         # 终端输出规范化
  tui.py           # curses TUI
  session_store.py # 轨迹持久化

SYSTEM.md          # 运行时 system prompt
COMPACT.md         # 长上下文压缩 prompt
docs/technical-context/
  adr/             # 当前架构决策记录
  design/          # 早期设计文档，部分已过时
```

## 运行要求

- Linux 或 macOS
- `python3`
- 可用的 LLM API key
- 终端支持 `curses`

当前实现使用 OpenAI-compatible `/chat/completions` 接口，依赖以下环境变量：

```bash
export LLM_API_KEY=...
export LLM_MODEL=...
export LLM_BASE_URL=...
```

仓库里如果已经有 `.env`，可以直接：

```bash
source .env
```

注意：当前环境里未必存在 `python` 命令，建议明确使用 `python3`。

## 启动

直接给首条任务：

```bash
source .env
python3 -m llm_tty.main "检查当前目录，确认你能操作 shell，然后 tell 给我。"
```

也可以不带 prompt 进入会话，等 TUI 解锁后再输入首条任务：

```bash
source .env
python3 -m llm_tty.main
```

## 交互说明

- `User>` 是真人输入
- `Agent>` 下的普通文本是模型原始回复
- `Agent>` 下带 `│` / `└` 前缀的是 shell 输出
- 底部显示 `tell>` 时，表示当前轮到用户输入
- 底部显示 `agent running; input locked` 时，表示代理正在自治执行

## 已知限制

- 仅支持 `bash`
- 当前默认前端只有 `curses` TUI，没有非交互 print-mode
- `tell` 依赖注入后的 shell runtime；目前只覆盖 `bash`
- 长输出目前只做了基础规范化和上下文压缩，没有完整的“结构感知终端屏幕模型”
- Windows 暂不支持

## 开发

按仓库约定的工作流：

1. 改代码
2. 测试
3. 同步文档
4. 提交

相关文档位置：

- 设计草案：[docs/technical-context/design](/home/vlln/Project/llm-tty/docs/technical-context/design)
- 架构决策：[docs/technical-context/adr](/home/vlln/Project/llm-tty/docs/technical-context/adr)
- 开发记录：[docs/technical-context/devlog](/home/vlln/Project/llm-tty/docs/technical-context/devlog)

其中早期 `design` 文档包含已废弃方案，当前行为以 `adr` 和实际代码为准。
