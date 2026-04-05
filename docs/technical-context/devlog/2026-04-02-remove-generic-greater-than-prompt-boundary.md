# 2026-04-02 Remove Generic Greater-Than Prompt Boundary

## Problem

在一次 astropy 真实运行中，context 出现了“环境输出错位一轮”的问题。

进一步检查后，发现不是 assistant 多行提交的问题，而是 prompt boundary 误判：

- Python traceback 中的行
  - `File "<string>", line 1, in <module>`
- 末尾带有 `>`
- 被通用 boundary 规则误判成了 shell prompt

于是 runtime 在 traceback 还没打印完时就提前结束了当前 turn，剩余 traceback 和真实 shell prompt 被推迟到下一轮。

## Resolution

收紧通用 shell prompt 规则：

- 从通用 `[#$%>]` 结尾匹配中移除 `>`
- 继续保留更具体的 prompt 规则：
  - `>>>`
  - `sqlite>`
  - `mysql>`
  - `...=>`
  - `PS ...>`
  - Windows 路径 prompt
  - `(gdb)`

## Rationale

`>` 在程序输出里出现得太频繁，不能安全地作为通用 shell prompt 终止符。

相比保留一条过宽规则，安全做法是：

- 去掉通用 `>`
- 只保留明确语义的特定 prompt 模式

这样能减少 turn 被提前截断的风险。
