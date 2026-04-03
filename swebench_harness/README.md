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
- `configs/lite-flask.yaml`: 仓库内置的最小可运行 batch config 样例
- `run_lite_flask_batch.sh`: 一条命令启动内置样例 config
- `official_eval.py`: 薄封装，调用官方 `swebench.harness.run_evaluation`
- `analyze_batch.py`: 对 batch 产物做离线分析，优先汇总官方 eval 结果，并补充 `llm-tty` 行为摘要

## 当前架构

运行方式是：

1. `run_batch.py` 先读取 config，再解析一批 instances
2. 实例源与筛选逻辑对齐 SWE-agent 的 `batch_instances` 思路：
   `instances.type / instances.subset / instances.path_override / instances.dataset_name / instances.split / instances.path / instances.filter / instances.slice / instances.shuffle`
3. 每个 worker 通过 `instance_runtime.py` 用官方 `TestSpec` 和 `build_container(...)` 生成 instance 容器
4. `llm-tty` 通过 `attach-swebench-instance.sh` 进入该容器的 `/testbed`
   - 实例环境会注入 `escape` helper，模型调用 `escape "summary"` 时会把控制权交还给 `llm-tty`
5. 每个 worker 导出一个 prediction record
6. 整批 predictions 一次性交给官方 `run_evaluation`
7. batch 结束后自动生成 `analysis.json`

这里的环境准备完全复用官方 SWE-bench：

- dataset -> `TestSpec`
- `base image` / `env image` / `instance image`
- repo checkout 与 `install_repo_script`
- final eval

## 用法

推荐先写 config：

```yaml
instances:
  type: swe_bench
  subset: lite
  split: test
  filter: "pallets__flask-.*"
  slice: "0:4"
prompts:
  system_file: swebench_harness/SYSTEM.md
  compact_file: swebench_harness/COMPACT.md
runtime:
  launcher: swebench_harness/attach-swebench-instance.sh
num_workers: 2
```

然后运行：

```bash
python3 swebench_harness/run_batch.py --config /path/to/batch.yaml
```

仓库内置了一个可直接运行的最小入口：

```bash
./swebench_harness/run_lite_flask_batch.sh
```

默认使用：

- `swebench_harness/configs/lite-flask.yaml`
- 项目根目录的 `.venv-swebench-e2e/bin/python`（如果存在）

如需覆盖 config：

```bash
LLM_TTY_SWEBENCH_CONFIG=/path/to/batch.yaml ./swebench_harness/run_lite_flask_batch.sh
```

单实例只是 batch 的一个特例：

```bash
python3 swebench_harness/run_batch.py \
  --config /path/to/batch.yaml \
  --instances.filter '^pallets__flask-4045$' \
  --num_workers 1
```

只列筛选后的实例：

```bash
python3 swebench_harness/run_batch.py \
  --config /path/to/batch.yaml \
  --list_instances
```

官方评测薄封装仍可单独调用：

```bash
python3 swebench_harness/official_eval.py \
  --dataset-name princeton-nlp/SWE-bench_Lite \
  --predictions-path /path/to/predictions.jsonl \
  --run-id demo-run
```

每次 batch 启动时都会固化一份可直接复现该次运行的配置：

```text
run_batch.config.yaml
```

它对齐的是 SWE-agent 的 `run_batch.config.yaml` 思路，而不是我们自造的 manifest。
同时会把本次实际使用的输入文件复制到 batch 目录下的 `inputs/`：

```text
inputs/
  SYSTEM.md
  COMPACT.md
  attach-swebench-instance.sh
```

`run_batch.config.yaml` 会直接引用这些固化副本。也就是说，这份配置既是记录，也是该次运行真正使用的输入定义。

手动重跑 batch 分析：

```bash
python3 swebench_harness/analyze_batch.py /path/to/swebench_harness/batches/<batch-id>
```

## 注意

- 当前实现依赖官方 `swebench` Python 包
- 这里不自行定义 repo activation 或 image 语义，直接复用官方 `TestSpec`
- `attach-swebench-instance.sh` 只负责 attach，不负责构建环境
- `escape` 是实例环境中的完成信号；触发后 worker 会返回 batch runner，随后继续导出 patch 并进入 official eval
- `run_batch.config.yaml` 是该次运行的固化配置记录
- `prompts.*` 和 `runtime.launcher` 是 run config 的一部分；运行时会先复制成 batch 目录下的固化副本，再实际使用
- `analysis.json` 会同时汇总官方 eval 结果和 `llm-tty` session 行为，例如 `escape` 是否成功、是否 fallback 到 `exit`
- 顶层执行模型是 batch-first；single-instance 只是筛选后的 batch 特例
- 参数形状尽量贴近 SWE-agent 的 config-first + `instances.*` 配置，而不复用其 ACI / agent / hook 体系
