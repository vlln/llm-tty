# LLM-TTY 下一阶段实验计划 v0.2

本文定义 `llm-tty` 在当前阶段的首要目标：先把“可讨论的现象”变成“可重复分析的证据”，再决定何时对外发布更强结论。

`./docs/technical-context/design/` 下的既有文档继续描述 runtime 设计与已实现边界；本文只定义下一阶段的实验目标、验收标准和最小实现路径。

## 背景

当前我们已经有：

- 真实 SWE-bench Lite instance 的成功样本
- 同 instance 的失败样本
- 一组已定位过的 runtime / launcher / eval pipeline 边界问题

当前我们还没有：

- 足够的重复运行统计
- 清晰的失败类型分类
- 一份可以直接支撑对外文章的聚合结果

因此，下一阶段的重点不是“继续扩功能”，而是“先补实验支撑”。

## 目标

下一阶段聚焦三个可交付结果。

### 1. 固定实例集的重复运行统计

对一组固定的 SWE-bench Lite instances 做重复运行。

最小目标：

- 10 到 20 个 instance
- 每个 instance 至少重复 3 到 5 次
- 固定模型、prompt、评测配置

我们要回答的问题不是“能不能偶尔过”，而是：

- 同一配置下通过率是多少
- 同一 instance 的结果方差多大
- 哪类 instance 更稳定，哪类更脆弱

### 2. 失败类型分类

pass/fail 还不够。

每次运行至少要能落入以下一类：

- `resolved`: official eval resolved
- `unresolved`: official eval completed but unresolved
- `empty_patch`: agent 没有产出有效 patch
- `run_error`: prepare / agent / eval 某一步直接失败
- `completed_no_eval`: agent 跑完但本次显式跳过 eval

在这个基础上，后续再继续细分更贴近系统边界的 failure taxonomy，例如：

- 问题定位错误
- patch 不完整
- 构建/测试恢复失败
- 终端交互失真
- 长任务上下文退化

### 3. 可直接引用的实验产物

实验不应只留下散落的 run 目录。

每组实验应至少产出：

- 实验 manifest：本次 instance 集、重复次数、公共参数
- 每次运行的结果记录
- 聚合 summary：总次数、状态分布、按 instance 的统计

这样后续写文章、做对照、回看波动，都不需要重新人工翻日志。

## 暂不追求的目标

本阶段明确不追求：

- 一次性跑完整个 SWE-bench 数据集
- 先做复杂的多机并发调度
- 在 runtime 内部提前实现完整 failure taxonomy 自动判别
- 在文章发出前给出“shell-only 优于 tools”这类强结论

原因很直接：现在的瓶颈是证据密度，而不是跑量上限。

## 验收标准

当满足以下条件时，认为“下一阶段实验支撑”达到第一轮可用：

- 可以用一个外层入口定义 instance 集并重复运行
- 每次运行都会产出结构化记录
- 能自动汇总每个 instance 的重复结果
- 能生成总览 summary，直接回答通过率、方差和空 patch / 运行错误占比

更高一档的验收标准：

- 失败类型进一步细分，不再只停留在 `run_error`
- 支持后处理脚本从 run artifacts 中补充分类
- 可以对两组不同配置做轻量对比

## 最小实现路径

实现顺序固定为：

1. 文档化实验目标和边界
2. 在 `swebench_harness/` 增加实验入口，负责：
   - 接收 instance 集
   - 按 repeats 调用现有 `run_pipeline.py`
   - 写出每次运行的结构化结果
   - 生成聚合 summary
3. 用一小组真实 instance 验证实验入口本身可用
4. 再开始积累第一批有分析价值的结果

这里刻意不改动现有单实例入口的控制流。

原因：

- 单实例路径已经跑通过，需要保持稳定
- 实验入口是 orchestration 层，应该作为外层附加能力出现

## 对外文章的门槛

在再次推动公开文章前，至少应满足：

- 10+ 个 instance
- 每个 instance 多次运行
- 有聚合通过率
- 有基础失败分类
- 有 2 到 3 个能支撑关键论点的具体 transcript / artifact

在此之前，任何更强的设计结论都只能作为工作假设，而不是公开主张。
