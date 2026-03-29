# llm-tty

把 LLM 直接接进一个真实的 `tty`。

项目的本体是 tty，不是某个固定 shell。默认前台程序可以是 `bash`，也可以显式换成 `python`、`sqlite3` 或其他交互程序。宿主只负责把 LLM 的回复写进 pty，并把帧化后的终端输出送回 LLM。

## 架构

当前实现分两层：

- `tty core`
  - 启动任意前台程序
  - 读写 pty
  - 按静默超时切帧
  - 不解释 shell 语义
- `shell layer`
  - 可选增强层
  - 只在支持的 shell 上启用少量启发式
  - 目前只做 prompt 检测与 echo 剥离

这意味着：

- 默认 `bash` 会启用 shell layer
- `python -q`、`sqlite3` 等其他程序只走 tty core

## tell

`tell` 不是系统内建命令，也不是宿主私有协议。

如果模型需要与用户通信，应使用环境里的普通能力，例如：

```bash
curl -X POST 127.0.0.1:9595 -d "tell=请提供下一步目标"
```

会话运行期间，`llm-tty` 会在本机启动一个 `127.0.0.1:9595` HTTP endpoint。响应正文就是用户输入。

## TUI

- 默认视图是对话式 `dialog`
- 按 `Ctrl+O` 切换到 `stream`
- `dialog` 和 `stream` 都直接 tail `session/<session_id>/events.jsonl`
- runtime 不直接驱动 TUI；它只写事件，并通过独立输入通道等待用户回复
- `stream` 会暂时离开 curses，直接回放 `session/<session_id>/events.jsonl` 中的 `tty.input` / `tty.output` 事件
- `stream` 不显示 `control.ask_user` / `control.user_reply` 这类宿主控制事件，只显示真实 tty 输入输出
- `events.jsonl` 是主记录，按文件顺序保存会话事件
- `trajectory/context.jsonl` 现在是从事件流派生出来的兼容视图，不再是主存储
- `tty.input` 记录的是一次已提交输入的可见文本，不包含提交换行；`stream` 会按“已提交输入”语义显示它
- 启动时的第一条 `curl ... tell=已就绪...` 由系统真实送入 shell，但在 `dialog` 中归类为 `System>`，不算 LLM 输出

## 运行要求

- Linux 或 macOS
- `python3`
- 可用的 LLM API key
- 支持 `curses` 的终端

环境变量：

```bash
export LLM_API_KEY=...
export LLM_MODEL=...
export LLM_BASE_URL=...
```

如果仓库里已有 `.env`：

```bash
source .env
```

## 启动

默认目标程序：

```bash
source .env
python3 -m llm_tty.main "检查当前环境，然后告诉我你的计划。"
```

显式指定前台程序：

```bash
source .env
python3 -m llm_tty.main --command "python3 -q" "输出 6*7，然后退出。"
```

## 交互说明

- `Agent>` 下的普通文本是模型原始回复
- `Agent>` 下带 `│` / `└` 前缀的是 tty 输出，以及通过 `curl ... tell=...` 触发的用户回复
- 底部显示 `input>` 时，表示当前轮到用户输入
- 底部显示 `agent running; input locked` 时，表示代理正在自治执行

## 项目结构

```text
llm_tty/
  main.py          # CLI 入口
  runtime.py       # 会话主循环
  pty_bridge.py    # tty core：启动前台程序、读写 pty、切帧
  shell_layer.py   # shell layer：prompt 检测与 echo 剥离
  llm_client.py    # OpenAI-compatible chat completion client
  context.py       # conversation 追加与压缩
  tui.py           # curses TUI
  session_store.py # events.jsonl / context.jsonl 持久化
```

## 已知限制

- shell layer 目前只实现了 `bash`
- 用户通信依赖环境中可用的 HTTP 能力，例如 `curl`
- 会话内置一个本地 `127.0.0.1:9595` tell endpoint
- 当前帧分隔主要依赖静默超时
- 默认前端只有 `curses` TUI
- `stream` 依赖用户当前终端解释 ANSI；复杂全屏程序仍可能与对话视图不同步

## 文档

- 设计草案：[docs/technical-context/design](/home/vlln/Project/llm-tty/docs/technical-context/design)
- 架构决策：[docs/technical-context/adr](/home/vlln/Project/llm-tty/docs/technical-context/adr)
- 开发记录：[docs/technical-context/devlog](/home/vlln/Project/llm-tty/docs/technical-context/devlog)
