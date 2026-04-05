# LLM-TTY 项目启动文档


 目标：发一篇博客文章，用 demo 说话

------

## 一句话描述

把 LLM 直接接进 tty，让它像人一样坐在终端前操作计算机，不加任何工具抽象层。

------

## 核心假设（需要被验证）

> **LLM 在 raw tty 上，能否独立完成一个真实任务？**

这个假设成立，文章就有了。不需要数据，不需要论文，一个可复现的 demo 足够。

------

## 这不是什么

- 不是 Agent 框架
- 不是工具编排器
- 不是 Claude Code 的替代品
- 不是带 read/write/run 工具的封装

去掉所有这些之后剩下的东西，才是这个项目。

------

## 技术方案

### 架构

```
真实用户
  ↕ ask_user 命令（阻塞）
LLM API
  ↕ token 流
[llm-tty]         ← 这是我们写的全部
  ↕ 字节流
pty (master 端)
  ↕
bash (slave 端，PATH 里注入两个命令）
```

中间没有任何其他层。用户通信本身也是一条 shell 命令。

### 核心循环

```
1. 读 pty master 的输出，等到"静止"（shell prompt 出现 或 200ms 无新输出）
2. 对输出做结构感知压缩（见下）
3. 把缓冲区内容追加进 context，发给 LLM API
4. 把 LLM 的回复写入 pty master（模拟键盘输入）
5. 检测 shell 是否退出（task_done 执行后进程退出）→ 退出则停机
6. 回到 1
```

### 难点一：噪声处理

硬截断会切掉 error message（往往在输出最后几行）。用**结构感知压缩**：

```python
def compress_output(raw: str) -> str:
    lines = raw.splitlines()

    # 进度条类输出（含 \r 覆写 / 百分比）：只保留最后一行
    if is_progress(lines):
        return lines[-1]

    # 长输出：保留头尾，中间折叠
    if len(lines) > 50:
        return "\n".join([
            *lines[:5],
            f"\n[... {len(lines)-10} 行省略 ...]\n",
            *lines[-5:]
        ])

    return raw
```

这不是"过滤层"——终端模拟器本来就只显示当前屏幕，人也看不到滚走的内容。

### 难点二：用户输入与停机

**用户通信作为 shell 命令。** LLM 不需要知道自己在跟"人"说话，形式与其他命令完全一致：

```bash
# LLM 想问用户
ask_user "目标仓库的地址是什么？"
# → 阻塞，等用户在终端输入，返回结果到 stdout

# LLM 判断任务完成
task_done "测试全部通过，任务结束"
# → 进程退出，主循环检测到退出码，停机
```

两个脚本注入 bash 的 PATH，LLM 发现并使用它们——这是模型原生的，不是人工编排的。

**用户主动打断：不做。**

这不是功能缺失，是设计原则：允许用户随时打断，本质上是把控制权从模型手里夺回来，违背模型主导的前提。如果任务方向错了，下一次给更好的初始指令。

### 难点三：多轮 context 管理

LLM 无状态，任务有状态。用追加 + 压缩维持连续性：

```python
context = [
    {"role": "system", "content": SYSTEM_PROMPT},
    {"role": "user",   "content": f"任务：{task}"},
]

# 每轮追加
context.append({"role": "user",      "content": compressed_frame})
context.append({"role": "assistant", "content": llm_response})

# 超长时：让 LLM 摘要自己的历史，保留最近 N 轮
if token_count(context) > THRESHOLD:
    summary = llm.summarize(context[2:-N])
    context = [context[0], context[1],
               {"role": "user", "content": f"[历史摘要]\n{summary}"},
               *context[-N:]]
```

摘要由 LLM 自己生成，不是人写的压缩规则。

### 帧切割策略

| 策略        | 触发条件                      | 问题                         |
| ----------- | ----------------------------- | ---------------------------- |
| Prompt 检测 | 启发式检测, 例如 `$ ` 或 `# ` | 交互式程序（vim/htop）会卡住 |
| 静默超时    | 200ms 无新输出                | 长进程误判                   |
| 混合        | Prompt 优先，超时兜底         | **默认选这个**               |

### 跨平台

| 平台    | pty 实现                    |
| ------- | --------------------------- |
| macOS   | `pty` 标准库（Python 内置） |
| Linux   | 同上                        |
| Windows | 暂不支持（ConPTY 另说）     |

Python `pty` 模块在 macOS 和 Linux 行为一致，不需要额外处理。

------

## 实现范围

### 写的代码

```
llm_tty/
  __init__.py
  main.py          # 入口，CLI 参数解析，任务输入
  pty_bridge.py    # pty 创建、读写循环、停机检测
  frame.py         # 帧切割 + 结构感知压缩
  context.py       # 多轮 context 追加与压缩
  llm_client.py    # LLM API 封装（provider 无关）
bin/
  ask_user         # 注入 PATH 的用户交互命令
  task_done        # 注入 PATH 的停机命令
```

### 不写的代码

- 记忆系统
- 工具调用
- 测试（先跑通再说）

------

## LLM 接入

Provider 无关设计，通过环境变量切换：

```bash
export LLM_PROVIDER=anthropic   # 或 openai / deepseek / 任意兼容 OpenAI 格式的
export LLM_API_KEY=xxx
export LLM_MODEL=claude-opus-4-5
```

内部统一用 OpenAI SDK 格式（绝大多数 provider 兼容）。

------

## System Prompt

这是唯一的"结构"，也是需要反复实验的变量：

```
你正在操作一台真实的计算机终端。
你看到的是 shell 的输出，你的回复会直接作为键盘输入发送给 shell。

现在开始。
```

这个 prompt 会随实验结果迭代，不是最终版本。

------

## 第一个演示任务

**任务：从零克隆一个 GitHub 仓库，找到其中的 bug 并修复，跑通测试。**

选这个任务的原因：

- 步骤多（clone → 读代码 → 定位 bug → 修改 → 验证），能暴露 LLM 在长任务中的真实行为
- 结果二元（测试通过 or 不通过），没有主观判断
- 对观众直观，不需要解释背景
- 可以挑一个有明确 bug 的小仓库，控制难度

具体仓库：找一个 100-300 行的 Python 项目，手动埋一个逻辑 bug，测试套件已有。

------

## 观察指标

不追求量化，记录以下定性现象：

```
□ LLM 第一次"卡住"在哪里？（长输出 / 交互程序 / 等待进程）
□ LLM 怎么处理它没预期到的输出？
□ LLM 会主动用 grep/head 过滤输出吗？
□ LLM 在第几步开始"迷失"（忘记任务目标）？
□ 任务最终完成了吗？
```

这些现象直接成为博客文章的内容。

------

## 博客文章结构（预设）

```
标题：我把 LLM 直接接进了终端

1. 一个反直觉的问题
   → 为什么要去掉所有工具抽象？

2. 实现只有 200 行
   → pty 是什么，核心循环怎么跑

3. 给它一个真实任务
   → 演示 GIF + 关键时刻截图

4. 它在哪里跌倒
   → 诚实记录失败点

5. 这说明了什么
   → 模型原生路线的当前边界在哪里
```

文章在 demo 跑通后写，用实际观察填充第 3、4 节。

------

## 开发顺序

```
Step 1  跑通 pty 基础循环（不接 LLM，先用 echo 模拟）
Step 2  接入 LLM API，跑通单轮问答
Step 3  实现完整的读写循环
Step 4  给 LLM 第一个任务，观察行为
Step 5  根据观察调整 system prompt
Step 6  录制 demo，写文章
```

Step 1-3 是工程，Step 4-5 是实验，Step 6 是交付。

------

## 成功标准

> 有一个可以录制成 GIF 的 demo，LLM 在 tty 里完成了任务的大部分步骤，哪怕最后失败了也行——失败本身就是内容。

文章发出去，有人能用 `pip install llm-tty` 跑起来复现。
