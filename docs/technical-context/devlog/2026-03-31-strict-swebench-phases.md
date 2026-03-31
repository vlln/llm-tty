# 2026-03-31 strict swebench phases

为对齐标准 SWE-bench 任务定义，新增了更严格的阶段边界：

- `prepare_instance.py`: 只准备 `base_commit` 上的仓库与 `problem_statement`
- `run_instance.py`: 只负责 agent phase
- `official_eval.py`: 只负责调用官方 harness 判分

关键约束：

- agent phase 不接收 `FAIL_TO_PASS`
- agent phase 不接收 `PASS_TO_PASS`
- agent phase 不接收 `test_patch`
- 这些字段只保存在 `eval_metadata.json`，供后续评测流程使用

这样收敛后，`llm-tty` 的 SWE-bench 适配更接近 benchmark 原始语义：

- 输入是 issue + codebase
- 输出是 patch
- 判分由官方 harness 负责
