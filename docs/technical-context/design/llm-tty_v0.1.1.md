# LLM-TTY 增量实现设计 v0.1.1

本文是对 [llm-tty_v0.1.md](/home/vlln/Project/llm-tty/docs/technical-context/design/llm-tty_v0.1.md) 的补充，只定义会阻塞第一版实现的细节，不重复原文目标和原则。

## 结论

`llm-tty_v0.1.md` 不足以直接开始完整实现。

原因不是方向不清楚，而是以下 5 类信息仍未定死：

- 模块边界和最小接口
- shell 启动方式与环境注入
- 一轮交互何时结束的精确定义
- `ask_user` / `task_done` 的协议与主进程处理方式
- 上下文拼装和异常恢复的最低行为

这些缺口会导致第一轮编码时不断回退改结构，因此先补齐。

## 第一版范围

第一版只支持：

- Linux / macOS
- 单个本地 shell 会话
- 非交互式任务流
- OpenAI Chat Completions 兼容接口
- 纯文本终端场景

第一版明确不支持：

- Windows / ConPTY
- 全屏 TUI 程序正确理解
- 用户主动中断后继续会话
- 多会话 / 多任务并发
- shell 之外的宿主（例如直接挂到 python REPL）

## 目录与模块职责

建议以原文目录为准，但先固定最小职责。

### `main.py`

职责：

- 解析 CLI 参数
- 校验环境变量
- 创建 `LLMClient`、`ContextManager`、`PTYBridge`
- 启动主循环
- 以退出码结束进程

建议 CLI：

```bash
python -m llm_tty.main --task "修复仓库里的 bug 并跑测试"
```

暂不支持子命令。

### `pty_bridge.py`

职责：

- 创建 pty
- fork 并启动 shell
- 持续读取 master 端输出
- 向 master 端写入模型文本
- 检测 shell 退出

最小接口：

```python
class PTYBridge:
    def start(self) -> None: ...
    def read_frame(self) -> "Frame": ...
    def send_text(self, text: str) -> None: ...
    def wait(self) -> int: ...
    def close(self) -> None: ...
```

### `frame.py`

职责：

- 将原始字节流解码为文本
- 做 ANSI 清洗
- 做帧切割
- 做长输出压缩

最小接口：

```python
@dataclass
class Frame:
    text: str
    reason: str   # "prompt" | "idle" | "eof"
    raw_bytes: int

def read_frame(...) -> Frame: ...
def compress_output(text: str) -> str: ...
```

### `context.py`

职责：

- 维护消息历史
- 追加本轮 shell 输出
- 追加模型回复
- 触发摘要压缩

最小接口：

```python
class ContextManager:
    def build_messages(self) -> list[dict]: ...
    def append_shell_frame(self, frame_text: str) -> None: ...
    def append_assistant_text(self, text: str) -> None: ...
    def compact_if_needed(self) -> None: ...
```

### `llm_client.py`

职责：

- 调用兼容 OpenAI Chat Completions 的接口
- 返回纯文本

最小接口：

```python
class LLMClient:
    def complete(self, messages: list[dict]) -> str: ...
```

第一版不做 streaming completion；先拿完整文本，降低状态复杂度。

## Shell 启动约束

第一版固定使用：

```bash
bash --noprofile --norc -i
```

原因：

- 避免用户本地 shell 配置污染输出
- 仍保留交互 shell 的 prompt 和作业控制基本行为

主进程在 fork 前注入环境变量：

- `PATH=<project>/bin:$PATH`
- `PS1=[llm-tty]$ `
- `TERM=xterm-256color`

其中 `PS1` 固定是为了可靠识别 prompt。第一版不尝试兼容用户自定义 prompt。

## 帧切割规则

原文的“prompt 优先，超时兜底”需要落成严格规则。

一次 `read_frame()` 在以下任一条件满足时返回：

1. 输出尾部出现完整 prompt：`[llm-tty]$ `
2. 距离最后一个字节到达已超过 `IDLE_TIMEOUT_MS=200`
3. shell EOF

附加规则：

- 若累计读取时间超过 `MAX_FRAME_MS=5000`，即使仍有零星输出也先切一帧，避免长任务永久不返还控制权
- 若检测到连续 `\r` 覆写进度输出，只保留最后稳定行
- 输出按 `utf-8` 解码，错误字符使用 `replace`

第一版接受以下已知误判：

- 长时间静默的前台程序会被拆成多帧
- 全屏程序输出只会被当作噪声文本处理

## 文本归一化规则

送给模型前，按顺序处理：

1. 去掉 ANSI CSI 转义序列
2. 将 `\r\n` 和孤立 `\r` 统一为 `\n`
3. 去掉末尾 prompt 文本本身，避免模型反复看到固定噪声
4. 进行结构感知压缩

压缩规则第一版固定为：

- 少于等于 80 行：原样保留
- 超过 80 行：保留前 20 行和后 20 行，中间折叠
- 明显进度条输出：仅保留最后 3 行

## 模型输出写回规则

第一版将模型返回视为“要输入到 shell 的原始文本”。

写回规则：

- 若模型输出不以 `\n` 结尾，则自动补一个 `\n`
- 原样写入 pty master，不做命令级拆分
- 记录完整 assistant 文本进入 context

这里要求 system prompt 明确约束模型：

- 只输出将要输入终端的内容
- 不要使用 Markdown 代码块
- 一次只做当前最合适的一步

## `ask_user` / `task_done` 协议

原文说“作为 shell 命令”，但还缺主进程如何感知。

第一版协议如下。

### `ask_user`

实现形式：

- 一个放在 `bin/ask_user` 的可执行脚本
- 直接从宿主进程标准输入读取一行用户输入
- 将该输入写到标准输出

约束：

- `ask_user "问题"` 自身负责把问题打印到标准错误
- 返回值只是一行纯文本，不保留多行输入
- 非零退出码视为用户输入失败，主循环直接终止

原因：

- 第一版不实现 shell 与主进程之间的额外 side-channel
- 让 `ask_user` 像普通命令一样工作，保持原设计

### `task_done`

实现形式：

- 一个放在 `bin/task_done` 的可执行脚本
- 接收一个可选文本参数并打印到标准错误
- 最终执行 `exit 0`

关键约束：

- `task_done` 必须以 `source` 方式生效才可能结束当前 shell，单独脚本进程的 `exit 0` 不会退出父 shell

因此第一版改为：

```bash
. task_done "测试全部通过"
```

为了降低模型犯错概率，system prompt 必须明确写出这一点。

如果坚持保留 `task_done "..."` 形式，则需要额外做 bash function 注入，而不是仅靠 PATH 脚本。第一版不引入这个复杂度。

## System Prompt 最小约束

原始 prompt 过短，不足以防止无效输出。第一版至少应包含：

- 你在一个真实 bash 终端中
- 你的回复会被直接键入终端
- 只输出终端要输入的文本，不要解释，不要 Markdown
- 优先使用短命令观察环境，再逐步行动
- 需要用户信息时执行 `ask_user "问题"`
- 完成任务时执行 `. task_done "原因"`
- 如果刚看到的是命令输出，先基于该输出决定下一步，不要重复上一条命令

这仍然是“模型原生”，因为没有引入工具 schema，只是把环境规则讲清楚。

## 主循环最小行为

主循环固定为：

1. `frame = pty.read_frame()`
2. 若 `frame.reason == "eof"`，结束并返回 shell 退出码
3. `context.append_shell_frame(frame.text)`
4. `context.compact_if_needed()`
5. `reply = llm.complete(context.build_messages())`
6. `context.append_assistant_text(reply)`
7. `pty.send_text(reply)`
8. 循环

异常处理：

- LLM API 错误：最多重试 2 次，之后失败退出
- pty 读写错误：直接退出
- shell 非零退出：视为任务失败，但保留退出码

## MVP 验收标准

达到以下条件，就可以认为“足够开始写博客 demo”，不需要再补设计：

- 能启动固定 bash，并稳定看到固定 prompt
- 模型能执行 `pwd`、`ls`、`cat` 之类基础命令并继续下一轮
- `ask_user` 能阻塞并把用户输入返回给 shell
- `. task_done "..."` 能可靠结束整个会话
- 长输出不会把上下文完全冲爆
- 在一个最小 demo 仓库上至少能完整跑完一次失败或成功的修复流程

## 现在可以开始的实现顺序

1. `pty_bridge.py`
2. `frame.py`
3. `bin/ask_user` 与 `bin/task_done`
4. `llm_client.py`
5. `context.py`
6. `main.py`

这个顺序的原因是：先证明终端闭环成立，再接模型，再做上下文压缩。
