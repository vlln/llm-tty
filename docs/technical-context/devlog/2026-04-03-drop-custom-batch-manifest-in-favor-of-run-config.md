## Context

`batch_manifest.json` 是本项目自行设计的 batch 记录文件，不属于官方 SWE-bench，也不属于 SWE-agent 的既有产物。

这和当前目标冲突：

- 尽量对齐现有 SWE 生态
- 不再保留自造且多余的协议层
- 让“记录就是配置”

## Change

- 删除 batch-first 运行里的 `batch_manifest.json` 写出逻辑
- 改为写出 `run_batch.config.yaml`
- 这份文件是该次 batch 运行的固化配置，包含：
  - 解析后的 batch 配置
  - 实际 `run_id`
  - 本次选中的 `selected_instance_ids`

## Result

- batch 记录方式更接近 SWE-agent 的 `run_batch.config.yaml`
- 后续复现实验时，可以直接把固化配置作为重跑起点
- 分析层也改为优先读取 `run_batch.config.yaml`，不再依赖自造 manifest
