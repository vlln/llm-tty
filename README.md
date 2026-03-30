# llm-tty

`llm-tty` 把一个 LLM 直接接到真实 pty 前面。

它启动一个前台交互程序，把模型回复写进该程序，把程序输出再送回模型。所有执行环境都通过启动脚本建立；本地只是默认使用仓库内置的 `bin/start-local.sh`。

## 核心模型

- `PTYBridge` 负责启动前台程序、读写 pty、按静默窗口切帧
- `runtime` 负责维护上下文、调用 LLM、把回复送回 pty
- `boundary_detectors` 负责少量高置信 prompt 检测
- `TUI` 只显示单一 `stream`，正文只回放真实 `tty.input` / `tty.output`

这个项目的中心是 `tty`，不是某个特定 shell，也不是聊天式 agent UI。

## 用户通信

内建 shell 环境只有一种出口方式：`tell`。也就是说，模型一旦发起 tell，本轮自主执行立即结束，转入等待用户决定是继续还是退出。当前 shell 型环境通过本地 HTTP 实现 tell：

```bash
curl -X POST ${LLM_TTY_TELL_URL} -d "tell=请提供下一步目标"
```

运行时会启动一个本地 tell endpoint。`curl` 的响应正文就是用户输入。

当 tell 请求到达时：

- TUI 临时进入输入态
- `Enter` 提交
- `Ctrl+J` 插入换行
- 输入框首行显示 `> `，续行按该前缀对齐

用户输入不会伪造为控制事件；最终进入 `stream` 的仍然只是前台程序自己的 `tty.input` / `tty.output`。

## 快速开始

先准备环境变量：

```bash
export LLM_API_KEY=...
export LLM_MODEL=...
export LLM_BASE_URL=...
```

如果仓库里已有 `.env`：

```bash
source .env
```

启动默认本地会话：

```bash
python3 -m llm_tty.main "检查当前环境，然后告诉我你的计划。"
```

如果希望在任意目录直接运行，可以把仓库里的脚本软链接到 `PATH`：

```bash
chmod +x /home/vlln/Project/llm-tty/bin/llm-tty
ln -s /home/vlln/Project/llm-tty/bin/llm-tty ~/.local/bin/llm-tty
```

之后可以在任意目录直接执行：

```bash
llm-tty
llm-tty "检查当前环境，然后告诉我你的计划。"
```

默认本地 launcher 不会切换当前目录，所以从哪里启动，默认前台 shell 就会继承哪里的工作目录。

显式指定前台程序：

```bash
python3 -m llm_tty.main --program "python3 -q" "输出 6*7，然后退出。"
```

在启动前执行一段 bootstrap：

```bash
python3 -m llm_tty.main --bootstrap "source .env" "读取环境后告诉我下一步。"
```

如果需要使用别的启动脚本，直接覆盖 `--launcher`：

```bash
python3 -m llm_tty.main \
  --launcher './scripts/start-mbp-b003.sh' \
  "检查远端环境。"
```

`llm-tty` 只向启动脚本注入协议级环境变量：

- `LLM_TTY_TELL_HOST`
- `LLM_TTY_TELL_PORT`
- `LLM_TTY_TELL_URL`
- `LLM_TTY_PROGRAM`
- `LLM_TTY_BOOTSTRAP`
- `LLM_TTY_CWD`

脚本职责只有两件事：

1. 自己处理认证、建连、挂载、端口转发、进入容器或远端机器
2. 在目标环境中准备好 `LLM_TTY_TELL_URL`，然后 `exec` 最终前台程序

如果环境启动本身需要交互，例如 SSH 密码登录，也应当放进同一个启动脚本里处理：

```bash
python3 -m llm_tty.main \
  --launcher './bin/start-ssh.sh user@mbp-b003.mgi' \
  "检查远端环境。"
```

脚本里的 `ssh` 会直接在当前终端里处理 host key 确认和密码输入，然后继续建立远端会话并 `exec` 成正式前台程序；`llm-tty` 只消费这条统一的启动路径。
交互式启动输出会先直接显示在终端里；只有当启动脚本真正进入稳定前台程序后，`llm-tty` 才打印 `begin` 并接管后续 agent 循环。

Docker 也可以只传容器名。仓库内置的 [start-docker.sh](./bin/start-docker.sh) 会自动：

1. 检查容器是否存在
2. 不存在则用 `python:3.10-slim` 创建
3. 已存在但未运行则自动启动
4. 进入容器并准备 `LLM_TTY_TELL_URL`

例如：

```bash
source .env

python3 -m llm_tty.main \
  --launcher './bin/start-docker.sh llm-tty-smoke' \
  "python3 --version"
```

如果你想固定别的镜像，建议直接复制一份脚本并把镜像写死在里面；`llm-tty` 本身不需要理解 docker 专用配置。

## 运行结果

每次会话都会写到 `session/<session_id>/`：

- `events.jsonl`
  - 执行事实流
  - 当前只包含 `session.started`、`runtime.error`、`session.ended`、`tty.input`、`tty.output`
- `trajectory/context.jsonl`
  - 当前活跃上下文
  - 供后续 completion / compact 使用

TUI 只 tail `events.jsonl`。

## 代码结构

```text
llm_tty/
  main.py               # CLI 入口
  runtime.py            # 会话主循环
  environment.py        # 统一 launcher 解析与协议变量注入
  pty_bridge.py         # pty 启动、读写、切帧
  boundary_detectors.py # prompt 等强边界检测
  llm_client.py         # OpenAI-compatible client
  context.py            # 活跃上下文与 compact
  tell_server.py        # 本地 tell HTTP endpoint
  tui.py                # 单一 stream TUI
  session_store.py      # events / context 持久化
```

## 运行要求

- Linux 或 macOS
- `python3`
- 支持原始终端模式的交互终端
- 可用的 OpenAI-compatible API

## 当前边界

- 强边界检测只覆盖少量高置信 prompt
- 当前更适合 shell、Python REPL、SQLite 这类行式程序
- 复杂全屏终端程序不保证正确显示
- 所有环境都通过 launcher 脚本提供；本地、远端、容器都不再走代码内置特判
- `tell` 仍是当前 shell 型环境的唯一出口；启动脚本必须在目标环境里准备同一出口
- 远端、容器、认证、挂载、端口转发全部由启动脚本负责；`llm-tty` 不再内置固定的 ssh/docker/local 启动参数

## 相关文档

- 设计草案：[docs/technical-context/design](/home/vlln/Project/llm-tty/docs/technical-context/design)
- 架构决策：[docs/technical-context/adr](/home/vlln/Project/llm-tty/docs/technical-context/adr)
- 开发记录：[docs/technical-context/devlog](/home/vlln/Project/llm-tty/docs/technical-context/devlog)
