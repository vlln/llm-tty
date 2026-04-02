# 2026-04-02 Analyze Initial Flask Experiment Failures

## Context

在 `swebench_harness/experiments/20260402-185809/` 中，当前已经有一批真实 official eval 结果：

- `pallets__flask-4045` 重复 3 次
- `pallets__flask-4992` 重复 3 次

这 6 次都不是空 patch，也不是 harness 报错；它们都成功进入 official eval，但最终都是 `unresolved`。

## Findings

### 1. 失败不是随机散点，而是稳定的“补丁不完整”

`pallets__flask-4045` 三次运行都只剩同一个 `FAIL_TO_PASS`：

- `tests/test_blueprints.py::test_route_decorator_custom_endpoint_with_dots`

`pallets__flask-4992` 三次运行都只剩同一个 `FAIL_TO_PASS`：

- `tests/test_config.py::test_config_from_file_toml`

这说明当前主要问题不是环境漂移，而是 agent 在接近正确方向时提前停下。

### 2. agent 已经具备“定位到大致修复方向”的能力

从 patch 看：

- `pallets__flask-4045` 一直在处理 blueprint dotted names
- `pallets__flask-4992` 一直在给 `Config.from_file()` 增加 `mode`

也就是说，问题不是完全找错位置，而是没有把目标 failure surface 全部覆盖。

### 3. `pallets__flask-4045` 暴露的是“语义边界理解不完整”

三次 patch 都试图通过“禁止 blueprint name 中包含 dot”来修复问题。

但 official eval 一直显示另一个相关测试未过：

- `test_route_decorator_custom_endpoint_with_dots`

这意味着模型抓住了 issue 的一个显著表征，却没有理解 dotted names 在 Flask 中还承担 endpoint naming / route decorator 相关语义。

### 4. `pallets__flask-4992` 暴露的是“验证闭环不够严”

patch 方向基本正确，但实现细节多次不对：

- 只改文档与接口，没把实际 target test 跑通
- `run-03` 甚至把 `mode="rb"` 写成了 `mode="b"`

这说明模型没有把“目标测试实际通过”作为强退出条件。

### 5. 当前 experiment summary 维度还不够

只有 `resolved/unresolved` 不足以快速定位问题。

对这批结果而言，更有价值的信号是：

- 剩余 `FAIL_TO_PASS` 数量
- 剩余 `FAIL_TO_PASS` 名称
- patch 改动文件列表

这些信息能直接区分：

- 完全没定位到问题
- 定位对了但补丁不完整
- 改到了测试却没改对实现

## Decision

下一步先不改 system prompt。

先补 experiment 后处理能力，把每次 run 的：

- patch 改动文件
- 剩余 `FAIL_TO_PASS`
- PASS_TO_PASS / FAIL_TO_PASS 计数

自动提取出来，再基于这些结构化结果决定下一轮针对性调整。

## Immediate Implications

短期内不继续盲目扩大 instance 数量。

更合理的路径是：

- 先围绕少数几个“几乎修对”的 instance 做失败模式分析
- 再决定是否加强验证约束、收紧退出条件、或限制不必要的测试改动
