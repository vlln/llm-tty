# llm-tty

`llm-tty` 把一个 LLM 直接接到真实 pty 前面。

它启动一个由脚本定义的交互环境，把模型回复写进该环境当前暴露的前台 TTY，再把输出送回模型。所有执行环境都通过启动脚本建立；本地只是默认使用仓库内置的 `bin/start-local.sh`。

仓库内置的 `start-local.sh`、`start-ssh.sh`、`start-docker.sh` 只是示例 launcher，不是 `llm-tty` 的固定环境类型。你可以直接复制、改写或新建任意 launcher，用于 REPL、游戏、tmux、kubectl exec、串口、远端自定义网关等场景。

## 设计立场

这个项目是在 AI agent 的语境下设计的，但它刻意把 `agent` 与 `environment` 分开。

- `agent` 是决策者，不包含环境本身
- `environment` 负责状态演化、执行反馈、权限边界与通信介质
- 用户不是 agent 脑内的幽灵，而是环境中的一个实体
- 因此 agent 与用户通信也必须先经过环境，再由环境转发给用户

这意味着我们不把 shell、browser、数据库、human feedback 或 tool router 算作 agent 本体。它们都属于环境，或者属于环境中的某个实体。

这里借用了 RL 里 agent / environment 的思维框架，但目标不是训练一个 RL agent，也不强调“可学习性”本身。重点只是用这套边界来重新整理传统 AI agent 的设计。

### Tool 的定义

这个项目不把 `tool` 当成一个混合了“环境接口、动作语义、权限控制”的模糊概念。

- tool 应该只是环境中的另一个可交互对象
- 权限约束首先应该落在环境能力上，而不是落在 tool 名称上
- 如果需要严格能力边界，应当定义专用环境，再在该环境中设计 JSON 执行器或 DSL

即使这样的环境最终看起来和常见的 function calling / tools 很像，它的语义也不同：不是 agent 天生“拥有一组内建工具”，而是 agent 处在一个受限环境里，只能通过该环境允许的协议行动。

## 核心模型

- `PTYBridge` 负责启动前台程序、读写 pty、按静默窗口切帧
- `runtime` 负责维护上下文、调用 LLM、把回复送回 pty
- `boundary_detectors` 负责少量高置信 prompt 检测
- `TUI` 只显示单一 `stream`，正文只回放环境真实 `tty.output.raw_text`

这个项目的中心是 `tty`，不是某个特定 shell，也不是聊天式 agent UI。

## 用户通信

`llm-tty` 为“环境与人类通信”提供一条稳定的宿主侧标准出口：tell 信道。当前仓库只内置了一个内容协议：`tell`。

这个定义的是宿主侧标准出口，不是要求所有环境内部都必须原生理解 `tell`。环境内部完全可以使用自己的事件格式、日志语义、消息协议或触发机制；只要它最终能通过兼容层把这些信息转发到 tell 信道即可。

核心运行时通过 tell server 提供这条标准出口的监听能力，并只向 launcher 注入中性的信道坐标：

- `LLM_TTY_TELL_URL`
- `LLM_TTY_TELL_HOST`
- `LLM_TTY_TELL_PORT`

至于目标环境里如何接入这条信道，属于 launcher 和环境自己的职责，不属于 `llm-tty` 核心。

其中 `LLM_TTY_TELL_URL` 是唯一真值，必须由外部显式配置成带显式端口的完整 URL。核心会从这个 URL 中解析出 host/port，再把三者一起注入 launcher。仓库内置的 shell launcher 会把这条底层通道包装成环境原生命令 `tell`，于是 shell 可以这样交还控制权：

```bash
tell "请提供下一步目标"
```

运行时会从 `LLM_TTY_TELL_URL` 中解析出监听端口并启动 tell endpoint；`LLM_TTY_TELL_URL` 则由你自己决定应该暴露成什么地址。对于 shell 示例，`tell` 底层仍然可以走 HTTP，但 HTTP 只是 launcher 的实现细节，不再直接暴露为 agent-facing 命令。

如果你希望远端环境直接与人类对话，那么应当由你自己完成这条 URL 的部署与可达性设计，例如：

- 选择在哪个网卡或反向代理上开放
- 选择是否通过 SSH 隧道、Nginx、Caddy、Cloudflare Tunnel 等方式转发
- 决定远端环境最终看到的是本机地址、局域网地址还是公网地址

不同环境应当把 tell server 包装成自己的原生交互方式。例如：

- shell 环境把它包装成 `tell` 命令
- 游戏环境把它包装成游戏内命令、控制台指令或日志触发器
- 受限执行器把它包装成 DSL 指令、sidecar 进程或本地代理

如果某个环境既不能直接访问 tell endpoint，也不能原生说 `tell` 协议，那么应当由该环境的启动层或兼容转发层负责把环境内部事件映射到 tell 信道。例如：

- 游戏日志被后台脚本捕捉后，再由该脚本向 tell endpoint 发请求
- 远端专用网关先接收环境内部 JSON 事件，再转成 tell 请求
- 某个受限执行器先通过自己的 DSL 产生日志，再由旁路转发器映射到 tell

也就是说，`tell` 是 `llm-tty` 规定的人类通信标准出口，而不是环境内部唯一允许存在的协议。

当 tell 请求到达时：

- TUI 临时进入输入态
- `Enter` 提交
- `Ctrl+J` 插入换行
- 输入框首行显示 `> `，续行按该前缀对齐

用户输入不会伪造为控制事件；当前事件流中仍会保留 `tty.input` 事实记录，但默认显示层只回放环境真实输出。

## 快速开始

先准备环境变量：

```bash
export LLM_API_KEY=...
export LLM_MODEL=...
export LLM_BASE_URL=...
export LLM_CONTEXT_WINDOW_TOKENS=...
export LLM_COMPACT_TRIGGER_RATIO=0.6
```

如果仓库里已有 `.env`：

```bash
source .env
```

compact 触发现在优先按模型上下文预算控制：

- `LLM_CONTEXT_WINDOW_TOKENS`
  - 显式声明当前模型的总上下文容量
- `LLM_COMPACT_TRIGGER_RATIO`
  - 表示达到总容量多少比例时触发 compact，默认 `0.6`

如果没有设置 `LLM_CONTEXT_WINDOW_TOKENS`，运行时会先尝试使用内置的少量模型默认映射；如果仍然拿不到窗口大小，才会回退到旧的字符阈值策略。

启动默认本地会话：

```bash
python3 -m llm_tty.main "检查当前环境，然后告诉我你的计划。"
```

如果不传 prompt 参数，`llm-tty` 会执行 launcher 在 metadata 中声明的 `ready_command`；如果传了 prompt，则直接把该 prompt 作为首条用户消息发送，而不会执行 `ready_command`。

如果希望在任意目录直接运行，可以把仓库里的脚本软链接到 `PATH`：

```bash
chmod +x /home/vlln/Project/llm-tty/bin/llm-tty
ln -s /home/vlln/Project/llm-tty/bin/llm-tty ~/.local/bin/llm-tty
```

之后可以在任意目录直接执行：

```bash
llm-tty
llm-tty "检查当前环境，然后告诉我你的计划。"
llm-tty resume <session_id>
```

默认本地 launcher 不会切换当前目录，所以从哪里启动，默认前台 shell 就会继承哪里的工作目录。

如果需要使用别的启动脚本，直接覆盖 `--launcher`：

```bash
python3 -m llm_tty.main \
  --launcher './scripts/start-mbp-b003.sh' \
  "检查远端环境。"
```

`llm-tty` 的主要扩展点就是 launcher 脚本，而不是在代码里继续新增内置环境类型。

如果希望用于管道、脚本或 benchmark，可以使用 print 模式：

```bash
python3 -m llm_tty.main -p "检查当前仓库，然后运行测试"
```

此模式下：

- 不启动 TUI
- 传入的 prompt 会直接作为首条用户消息
- 前台程序的 `tty.output.raw_text` 会直接打印到 stdout
- 一旦环境内部触发 `tell`，当前会话就会结束并退出

如果需要为某个特定场景覆盖默认提示文件，也可以显式指定：

```bash
python3 -m llm_tty.main \
  --system-file /path/to/SYSTEM.md \
  --compact-file /path/to/COMPACT.md \
  -p "检查当前仓库，然后运行测试"
```

`llm-tty` 只向启动脚本注入最小信道环境变量：

- `LLM_TTY_TELL_URL`
- `LLM_TTY_TELL_HOST`
- `LLM_TTY_TELL_PORT`

其中 `LLM_TTY_TELL_URL` 是唯一真值，必须显式包含端口；`LLM_TTY_TELL_HOST` / `LLM_TTY_TELL_PORT` 只是核心从 URL 解析后派生出来、方便 launcher 使用的值。

除此之外，launcher 还需要支持一条 metadata 协议：

- 当 `LLM_TTY_LAUNCHER_MODE=describe` 时，launcher 输出一段 JSON 描述自己的环境 metadata
- 当前字段包括 `display_name`、`interactive_startup`、`tell_server_host`
- `main.py` 只负责读取这段 metadata，然后按同一个 launcher 真正启动环境

脚本职责只有两件事：

1. 自己定义和建立完整计算环境
2. 在目标环境中把宿主侧 tell 信道接成该环境可用的兼容出口，并在 describe 模式下提供该环境自己的启动语义 metadata，然后暴露一个稳定前台 TTY

如果环境启动本身需要交互，例如 SSH 密码登录，也应当放进同一个启动脚本里处理：

```bash
python3 -m llm_tty.main \
  --launcher './bin/start-ssh.sh user@mbp-b003.mgi' \
  "检查远端环境。"
```

脚本里的 `ssh` 会直接在当前终端里处理 host key 确认和密码输入，然后继续建立远端会话；`llm-tty` 只消费这条统一的启动路径。
对于 `LLM_TTY_TELL_URL=http://127.0.0.1:<port>` 这类宿主 loopback 地址，内置 `start-ssh.sh` 会自动建立一条 `ssh -R` 反向转发，并把远端环境里的 `LLM_TTY_TELL_URL` 改写成远端可达的 `http://127.0.0.1:<port>`。
交互式启动场景下，`begin/end` 统一由 `main.py` 输出；启动脚本自身的原始交互输出仍直接显示在当前终端。

例如，仓库内置的 [start-docker.sh](./bin/start-docker.sh) 支持只传容器名，并会自动：

1. 检查容器是否存在
2. 不存在则用 `python:3.10-slim` 创建
3. 已存在但未运行则自动启动
4. 进入容器并准备 shell 可直接使用的 `tell` 命令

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
  - `tty.output` 同时保存 `raw_text` 与去掉终端控制序列后的 `clean_text`
- `trajectory/context.jsonl`
  - 当前活跃上下文
  - 供后续 completion / compact 使用
- `trajectory/context-*.jsonl`
  - 每次 compact 前自动备份旧的活跃上下文快照
  - 用于审计 compact 之前的原始上下文状态

TUI 只 tail `events.jsonl`。

如果要从某次已保存会话继续：

```bash
llm-tty resume 20260331T112821535470Z
llm-tty resume 20260331T112821535470Z "继续刚才的任务，先检查失败原因。"
```

`resume` 会：

- 读取 `session/<session_id>/trajectory/context.jsonl` 作为恢复后的模型上下文
- 重放已保存的 `tty.output.raw_text`、`runtime.error`，方便继续观察现场
- 启动一个新的环境进程继续工作，而不是恢复原来的 PTY 进程状态

也就是说，`resume` 恢复的是“会话上下文和可见历史”，不是旧 shell 进程本身。

## 代码结构

```text
llm_tty/
  main.py               # CLI 入口
  runtime.py            # 会话主循环
  environment.py        # launcher metadata 的运行时结构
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
- 对 `llm-tty` 而言，不再区分“前台程序”类型；它只接管启动脚本最终暴露出来的那个前台 TTY
- `tell` 是当前 `llm-tty` 对人类通信提供的标准出口；环境内部可以有自己的协议，但需要自行兼容到 tell
- 远端、容器、认证、挂载、端口转发全部由启动脚本负责；`llm-tty` 不再内置固定的 ssh/docker/local 启动参数

## 相关文档

- 设计草案：[docs/technical-context/design](/home/vlln/Project/llm-tty/docs/technical-context/design)
- 架构决策：[docs/technical-context/adr](/home/vlln/Project/llm-tty/docs/technical-context/adr)
- 开发记录：[docs/technical-context/devlog](/home/vlln/Project/llm-tty/docs/technical-context/devlog)

## SWE-bench 适配

仓库内置了一个独立的 [swebench_harness](/home/vlln/Project/llm-tty/swebench_harness) 目录，用于把 `llm-tty` 作为 headless agent runner 挂到 SWE-bench 风格任务上。

这个适配层包含：

- 独立的 `SYSTEM.md` / `COMPACT.md`
- Docker launcher `start-swebench-docker.sh`
- 官方 instance runtime 解析与容器准备：`instance_runtime.py`
- 单实例运行脚本 `run_instance.py`
- 总入口脚本 `run_pipeline.py`
- 官方评测转调脚本 `official_eval.py`

它的职责是：

- 通过官方 SWE-bench harness 解析并构建 `instance image`
- 直接基于官方 instance container 启动 `llm-tty -p`
- 让模型在官方 `/testbed` runtime 中直接修改仓库
- 在模型调用 `escape` 后从容器中导出 `git diff`
- 将导出的 patch 直接交给官方 SWE-bench harness

现在提供的总入口 `run_pipeline.py`，用于列出实例或串联单实例的 instance runtime prepare -> agent -> official eval。
