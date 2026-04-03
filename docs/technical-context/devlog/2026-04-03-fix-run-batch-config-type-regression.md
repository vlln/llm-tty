## Context

`run_batch.py` 在生成默认 `run_id` 后，用 `asdict(config)` 重新构造 `RunBatchConfig`。这会把嵌套的 `InstanceSourceConfig` 展平成普通 `dict`。

后续 `resolve_eval_dataset_name(config.instances)` 仍然按 dataclass 访问 `.type`，导致 batch inference 已跑完、准备进入 official eval 时崩溃：

`AttributeError: 'dict' object has no attribute 'type'`

## Fix

- 不再用 `asdict` round-trip 重建 `RunBatchConfig`
- 新增 `with_run_id(...)`，只覆写 `run_id`，保留 `instances` 的 dataclass 类型

## Result

- batch 运行完成后可以正常进入 official eval 和自动分析阶段
- 新增回归测试，确保 `with_run_id(...)` 不会破坏 `instances` 的类型
