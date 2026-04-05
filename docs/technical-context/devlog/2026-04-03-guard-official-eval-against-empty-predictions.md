## Context

当 batch 没有生成任何 prediction 时，`predictions.jsonl` 为空文件。此时直接调用官方 `swebench.harness.run_evaluation`，会在其 `make_run_report(...)` 阶段因为空 predictions 触发：

`IndexError: list index out of range`

这不是官方评分语义错误，而是我们把无效输入直接传给了官方 harness。

## Fix

- `official_eval.py` 新增对空 predictions 文件的显式检测
- 若没有任何 prediction record，则直接打印 skip 信息并返回 0
- `run_batch.py` 也在批量入口处提前检测；若本次 batch 没有任何 predictions，则写 `eval_skipped_reason: no predictions generated`

## Result

- 没有 prediction 的 batch 不会在 eval 阶段崩溃
- summary/analysis 中会明确显示 eval 被跳过，而不是留下官方异常栈
