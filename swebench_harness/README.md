# SWE-bench Harness

这个目录只保留当前仍然有效的 SWE-bench 相关约定：

- `SYSTEM.md`: SWE-bench 专用 system prompt
- `COMPACT.md`: SWE-bench 专用压缩提示
- `run_instance.py`: prompt 与 prediction record 的纯辅助函数
- `official_eval.py`: 薄封装，调用官方 `swebench.harness.run_evaluation`
- `analyze_experiment.py`: 对既有实验产物做离线分析

已经删除的内容：

- 任何把官方运行环境、容器生命周期或 repo activation 写死为当前架构的实现
- 对这些实现的测试
- 把这些实现描述成既定正确方向的说明文字

## 当前保留内容

### `run_instance.py`

提供两个纯数据层辅助函数：

- `build_task_prompt(problem_statement)`
- `build_prediction_record(...)`

它们不再隐含任何特定 launcher、容器或环境准备流程。

### `official_eval.py`

仍然是一个对官方 `swebench.harness.run_evaluation` 的薄封装。

### `SYSTEM.md` / `COMPACT.md`

这些提示词仍然可以作为 SWE-bench 风格任务的行为约束参考。

## 用法

运行官方评测：

```bash
python3 swebench_harness/official_eval.py \
  --dataset-name princeton-nlp/SWE-bench_Lite \
  --predictions-path /path/to/predictions.jsonl \
  --run-id demo-run
```

## 注意

- 当前实现依赖官方 `swebench` Python 包
- 已删除旧的环境构建和运行入口，避免把未定稿方案误当成既定架构
