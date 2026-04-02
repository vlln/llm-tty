# 2026-04-02 SWE-bench System Prompt Prefers Native Tests And Objective Signals

## Problem

在 `astropy__astropy-14365` 的一次失败 run 中，agent 抓住了 issue 文本里最显眼的表象：

- lowercase `read serr`

并围绕这个单点现象收敛：

- 修改 `_line_type` 的 regex 为大小写不敏感
- 用手写脚本验证 `read serr` 被识别

但仓库内真实 failing test `test_roundtrip[True]` 覆盖的行为更完整，还包括：

- lowercase `no`

结果是 agent 修对了一部分现象，却没有修到仓库原生测试真正要求的完整行为。

## Decision

收紧 SWE-bench `SYSTEM.md` 的工作流约束：

- issue 文本是 problem report，不是完整 fix plan
- 优先相信仓库内已有测试、已有代码和实际运行结果
- 如果存在相关原生测试，不要把手写验证脚本当成最终验收

## What Changed

`swebench_harness/SYSTEM.md` 现在明确要求：

- 把 issue 文本当作线索，而不是完整 requirement
- 在仓库已有相关测试时，优先运行这些测试
- ad-hoc repro / one-off script 只作为辅助验证
- 当 issue 文本的首个症状和仓库测试覆盖的行为范围不一致时，以仓库测试为准

## Rationale

对于 benchmark 任务，模型天然容易过度遵循显式文字要求。

如果 prompt 把 requirement 注入得过于片面，模型会把“首个被提到的症状”错当成“完整修复边界”。

更稳的方式是让 prompt 明确：

- objective signals first
- native tests first
- issue wording is evidence, not truth

这样能降低 agent 在真实仓库里“修对局部现象、修错整体行为”的概率。
