# SWE-bench Harness

这个目录提供一个尽量薄的 `llm-tty` 适配层，用于把 agent 接到官方 SWE-bench 已经拥有的环境构建链路上。

核心边界：

- 官方 `swebench` 负责 dataset、`TestSpec`、image build、instance container、final eval
- `llm-tty` 只负责 attach 到已经准备好的 instance 容器并输出 patch

## 文件

- `SYSTEM.md`: SWE-bench 专用 system prompt
- `COMPACT.md`: SWE-bench 专用压缩提示
- `instance_runtime.py`: 对官方 dataset / `TestSpec` / `build_container(...)` 的薄封装
- `attach-swebench-instance.sh`: 进入已经准备好的 official instance container
- `batch_worker.py`: 单个 batch worker 的 llm-tty attach 与 patch 导出
- `run_batch.py`: 顶层 batch-first 入口，负责实例选择、并发运行、整批 predictions、整批 official eval
- `official_eval.py`: 薄封装，调用官方 `swebench.harness.run_evaluation`
- `analyze_experiment.py`: 对实验产物做离线分析

## 当前架构

运行方式是：

1. `run_batch.py` 通过 Hugging Face dataset 选出一批 instances
2. 实例源与筛选逻辑对齐 SWE-agent 的 `batch_instances` 思路：
   `instances-type / instances-subset / instances-path-override / instances-dataset-name / instances-split / instances-path / instances-filter / instances-slice / instances-shuffle`
3. 每个 worker 通过 `instance_runtime.py` 用官方 `TestSpec` 和 `build_container(...)` 生成 instance 容器
4. `llm-tty` 通过 `attach-swebench-instance.sh` 进入该容器的 `/testbed`
5. 每个 worker 导出一个 prediction record
6. 整批 predictions 一次性交给官方 `run_evaluation`

这里的环境准备完全复用官方 SWE-bench：

- dataset -> `TestSpec`
- `base image` / `env image` / `instance image`
- repo checkout 与 `install_repo_script`
- final eval

## 用法

直接运行一批实例：

```bash
python3 swebench_harness/run_batch.py \
  --instances-type swe_bench \
  --instances-subset lite \
  --instances-split test \
  --instances-filter 'pallets__flask-.*' \
  --instances-slice '0:4' \
  --num-workers 2
```

单实例只是 batch 的一个特例：

```bash
python3 swebench_harness/run_batch.py \
  --instances-type swe_bench \
  --instance-id pallets__flask-4045 \
  --num-workers 1
```

只列筛选后的实例：

```bash
python3 swebench_harness/run_batch.py \
  --instances-type swe_bench \
  --instances-filter 'pallets__flask-.*' \
  --list-instances
```

官方评测薄封装仍可单独调用：

```bash
python3 swebench_harness/official_eval.py \
  --dataset-name princeton-nlp/SWE-bench_Lite \
  --predictions-path /path/to/predictions.jsonl \
  --run-id demo-run
```

## 注意

- 当前实现依赖官方 `swebench` Python 包
- 这里不自行定义 repo activation 或 image 语义，直接复用官方 `TestSpec`
- `attach-swebench-instance.sh` 只负责 attach，不负责构建环境
- 顶层执行模型是 batch-first；single-instance 只是筛选后的 batch 特例
- CLI 形状尽量贴近 SWE-agent 的 batch instance source 配置，而不复用其 ACI / agent / hook 体系
