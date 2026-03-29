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
- `boundary detectors`
  - 可选增强层
  - 统一承载边界逻辑
  - 包括通用边界：`idle` / `EOF`
  - 以及高置信强边界检测，例如 shell prompt、Python `>>>`、SQL 主提示符

这意味着：

- 默认启用 boundary detector
- `python -q`、`sqlite3` 等其他程序只走 tty core
- boundary module 内部同时处理通用边界和强边界

## tell

`tell` 不是系统内建命令，也不是宿主私有协议。

如果模型需要与用户通信，应使用环境里的普通能力，例如：

```bash
curl -X POST 127.0.0.1:9595 -d "tell=请提供下一步目标"
```

会话运行期间，`llm-tty` 会在本机启动一个 `127.0.0.1:9595` HTTP endpoint。响应正文就是用户输入。

## TUI

- 当前前端只有一个纯 `stream` 视图
- TUI 只 tail `session/<session_id>/events.jsonl`
- runtime 不直接驱动 TUI；它只写事件
- `stream` 只回放 `tty.input` / `tty.output` 事件
- TUI 同时监听 tell 请求；收到 `curl ... tell=...` 的 POST 后，临时开放输入并把回复回传给该 HTTP 请求
- LLM 生成期间，终端底部会显示一个临时 ASCII spinner
- 用户输入阶段会显示固定前缀 `> `，该前缀不属于提交内容
- `events.jsonl` 是主记录，按文件顺序保存会话事件
- `trajectory/context.jsonl` 现在是从事件流派生出来的兼容视图，不再是主存储
- `events.jsonl` 当前只保留三类事实：
  - tty 事件：`tty.input` / `tty.output`
  - context 派生事件：`context.message` / `context.reset`
  - 生命周期事件：`session.started` / `session.ended` / `runtime.error`
- `tty.input` 记录的是一次已提交输入的可见文本，不包含提交换行；`stream` 会按“已提交输入”语义显示它
- 启动时的第一条 `curl ... tell=已就绪...` 由系统真实送入 shell，因此会自然出现在 `stream` 与 `context` 中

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

- 你看到的是单一终端流，不再有 `Agent>` / `User>` 之类的对话标签
- 若 CLI 未提供初始 prompt，TUI 会先在本地输入首条任务，再启动前台程序
- 当模型调用 `curl ... tell=...` 并等待时，TUI 会临时接管键盘输入
- tell 输入态下，`Enter` 提交回复，`Ctrl+J` 插入换行；续行会与 `> ` 前缀对齐
- 你的输入会通过 HTTP response 返回给前台 `curl`
- 最终进入 `stream` 的，仍然只有真实 `tty.input` / `tty.output`
- LLM 生成阶段底部会有一个短暂 spinner，收到新事件后会自动清掉

## 项目结构

```text
llm_tty/
  main.py          # CLI 入口
  runtime.py       # 会话主循环
  pty_bridge.py    # tty core：启动前台程序、读写 pty、切帧
  boundary_detectors.py # 强边界检测：prompt 等硬标志
  llm_client.py    # OpenAI-compatible chat completion client
  context.py       # conversation 追加与压缩
  tui.py           # curses TUI
  session_store.py # events.jsonl / context.jsonl 持久化
```

## 已知限制

- 当前只把高置信 ready prompt 当作强边界；continuation prompt 不会直接结束一轮
- 用户通信依赖环境中可用的 HTTP 能力，例如 `curl`
- 会话内置一个本地 `127.0.0.1:9595` tell endpoint
- 当前帧分隔主要依赖静默超时
- 默认前端是单一 stream TUI
- `stream` 依赖用户当前终端解释 ANSI；复杂全屏程序仍可能表现异常
- `events.jsonl` 已缩减为执行事实流；用户回复控制不再通过事件协议同步

## 文档

- 设计草案：[docs/technical-context/design](/home/vlln/Project/llm-tty/docs/technical-context/design)
- 架构决策：[docs/technical-context/adr](/home/vlln/Project/llm-tty/docs/technical-context/adr)
- 开发记录：[docs/technical-context/devlog](/home/vlln/Project/llm-tty/docs/technical-context/devlog)
