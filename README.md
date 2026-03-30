# llm-tty

`llm-tty` 把一个 LLM 直接接到真实 pty 前面。

它启动一个前台交互程序，把模型回复写进该程序，把程序输出再送回模型。默认执行环境是本地 shell，也可以显式换成 docker / ssh，或指定任意前台程序，例如 `python3 -q`、`sqlite3` 或其他行式 CLI。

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

启动默认本地 shell 会话：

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

这个脚本不会切换当前目录，所以从哪里启动，默认 shell 就会继承哪里的工作目录。

显式指定前台程序：

```bash
python3 -m llm_tty.main --program "python3 -q" "输出 6*7，然后退出。"
```

显式指定执行环境：

```bash
python3 -m llm_tty.main --env docker --docker-container devbox "检查当前容器环境。"
python3 -m llm_tty.main --env ssh --ssh-host user@example.com "检查远端环境。"
```

在启动前执行一段 bootstrap：

```bash
python3 -m llm_tty.main --bootstrap "source .env" "读取环境后告诉我下一步。"
```

如果 docker 容器内无法通过 `host.docker.internal` 访问宿主 tell 服务，可以显式指定容器里可达的宿主地址：

```bash
python3 -m llm_tty.main --env docker --docker-container devbox --docker-tell-host 172.17.0.1 "检查容器环境。"
```

如果远端 SSH 需要自定义认证或启动链，可以把完整启动命令留在 `ssh` 环境内部：

```bash
python3 -m llm_tty.main \
  --env ssh \
  --ssh-host user@example.com \
  --ssh-launcher 'sshpass -p secret ssh -tt -R {remote_tell_port}:127.0.0.1:{local_tell_port} {host} {remote_command}' \
  "检查远端环境。"
```

可用占位符：

- `{host}`
- `{remote_command}`
- `{local_tell_port}`
- `{remote_tell_port}`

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
  environment.py        # 执行环境解析（local / docker / ssh）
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
- 内建 `local/docker/ssh` 都把 `tell` 作为唯一出口；当前实现依赖前台环境里可用的 HTTP 客户端，例如 `curl`
- `docker` 当前默认通过 `host.docker.internal` 回连 tell；若环境不支持，需要显式传 `--docker-tell-host`
- `ssh` 当前通过 `ssh -R` 建立 tell 反向端口转发，依赖远端允许该转发方式
- 如需密码、跳板机或自定义认证链，放进 `--ssh-launcher`，不要进入 `llm-tty` runtime

如果 SSH 需要先交互式登录，再把控制权交回 `llm-tty`，可以先跑一个启动前 prepare 阶段：

```bash
python3 -m llm_tty.main \
  --env ssh \
  --ssh-host user@example.com \
  --ssh-control-path /tmp/llm-tty-ssh.sock \
  --ssh-prepare 'ssh -tt -o ControlMaster=yes -o ControlPersist=yes -o ControlPath={control_path} {host} exit' \
  --ssh-launcher 'ssh -tt -o ControlPath={control_path} -R {remote_tell_port}:127.0.0.1:{local_tell_port} {host} {remote_command}' \
  "检查远端环境。"
```

`--ssh-prepare` 会在 `llm-tty` 启动 TUI 和 runtime 之前直接接管当前终端；这段交互不进入模型上下文，也不属于 `llm-tty` 会话本身。

## 相关文档

- 设计草案：[docs/technical-context/design](/home/vlln/Project/llm-tty/docs/technical-context/design)
- 架构决策：[docs/technical-context/adr](/home/vlln/Project/llm-tty/docs/technical-context/adr)
- 开发记录：[docs/technical-context/devlog](/home/vlln/Project/llm-tty/docs/technical-context/devlog)
