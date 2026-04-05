## Context

原有 `analyze_experiment.py` 仍然面向早期 `experiments/<timestamp>` 结构，假设有 `repeat_index` 等字段，已经不匹配当前 batch-first 的 `swebench_harness/batches/<batch-id>` 产物。

同时，后续优化 SWE-bench system prompt 时，需要的不只是官方 eval 结果，还需要能直接看见 `llm-tty` 运行行为，例如：

- 是否成功通过 `escape` 结束
- 是否因为 `escape` 失败而 fallback 到 `exit`
- 是否出现 `PASS_TO_PASS` 回归

## Change

- 新增 `swebench_harness/analyze_batch.py`
- `run_batch.py` 在 batch 结束后自动写出 `analysis.json`
- 每个 worker 记录稳定的 `session_id` / `session_dir`
- `llm_tty.main` 支持显式 `--run-session-id`
- 保留 `analyze_experiment.py` 作为兼容入口，但内部直接转到新的 batch analyzer

## Analysis Boundary

新的分析层遵循两层边界：

1. 官方 SWE-bench 仍然是评测事实来源  
   优先读取官方 `report.json` 和 `tests_status`

2. `llm-tty` 只补充行为分析  
   从 `session/<id>/events.jsonl` 提取完成方式、`escape` 失败、shell `exit` 等指标

这样后续优化 system prompt 时，可以同时看到：

- 修复是否通过官方 eval
- 模型是如何结束任务的
- 它是否倾向于引入回归或只完成部分修复
