# 2026-04-02 Start SWE-Bench Experiment Layer

## Problem

当前 `swebench_harness/` 已经可以准备并运行单个真实 instance，也能把 patch 交给 official eval。

但对于下一阶段最关键的问题，它还缺一层最小实验能力：

- 无法直接定义一组固定 instance
- 无法对同一 instance 做重复运行
- 无法自动产出聚合 summary

这会导致后续文章和设计讨论继续建立在零散样本上，而不是结构化证据上。

## Decision

下一阶段先不追求全量跑完整套 SWE-bench，也不继续扩 runtime 功能。

先增加一层轻量 experiment orchestration：

- 以现有 `run_pipeline.py` 为稳定单次执行单元
- 在其外层增加批量 / 重复运行入口
- 自动产出每次运行记录和聚合 summary

同时补一份设计文档，明确下一阶段的实验目标和验收标准。

## Rationale

当前最缺的不是新 capability，而是更强支撑：

- 通过率需要放到重复运行统计里看
- 方差需要按 instance 观察
- 失败模式需要有结构化落点

如果没有这层实验入口，后续每次分析都只能手工翻 run 目录，无法稳定积累证据。

## Scope

这次实现只覆盖：

- instance 集输入
- repeats 调度
- 每次运行结果记录
- 聚合 summary 输出

不覆盖：

- 完整 failure taxonomy 自动推断
- 多机调度
- 全量 benchmark 管理
