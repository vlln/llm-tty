# 2026-04-02 Wrap SWE-bench Problem Statement As Problem Report

## Problem

之前 agent phase 的启动消息是把 `problem_statement` 原文直接作为用户任务注入。

这会带来一个语义问题：

- issue 文本虽然来自 benchmark
- 但它本质上是问题报告和现象描述
- 不是一份精确定义、边界完整的执行指令

对于高度指令遵循的模型来说，直接裸注入 issue 文本，容易把首个显眼症状误读成完整 requirement。

## Decision

保留 `problem_statement` 的原始内容，但改变启动注入方式：

- 不再把它当作裸任务文本直接塞给 agent
- 而是显式包装成：
  - `TASK CONTEXT`
  - `PROBLEM REPORT`

并在前缀里说明：

- 这是 bug 的证据和现象描述
- 不是完整 fix plan
- 仓库代码、仓库内测试和实际运行结果才是 ground truth

## What Changed

`swebench_harness/run_instance.py` 的 `build_task_prompt()` 现在会把 `problem_statement` 包成结构化启动消息，而不是原样返回。

这样做不会泄露额外 benchmark 元数据，也不会注入 gold patch 或官方测试列表，只是修正了语义 framing。

## Rationale

这次调整的目标不是提供更多信息，而是减少错误的语义暗示。

同样一段 issue 文本：

- 裸注入时，更像“请按这个描述直接执行”
- 包装后，更像“这是现象和线索，请结合仓库证据判断真实修复边界”

这样更符合 benchmark 输入的实际性质，也更符合 agent 在真实仓库中应采用的工作方式。
