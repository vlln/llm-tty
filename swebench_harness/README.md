# SWE-bench Harness

这个目录提供一个最小的 `llm-tty` 适配层，用于在独立仓库里运行单个 SWE-bench 风格任务，并在退出后导出 patch。
它现在只保留一条路径：Docker 作为 agent 运行环境。

目录约定：

- `assets/`: 静态资产。实例元数据、基线仓库副本等长期缓存放这里
- `runtime/`: 动态运行输出。batch 结果、官方评测 report 等放这里

## 文件

- `SYSTEM.md`: SWE-bench 专用 system prompt，要求模型直接修改工作树并在完成后调用 `escape`
- `COMPACT.md`: SWE-bench 专用压缩提示
- `prepare_instance.py`: 从官方数据接口准备严格的 agent 初始状态，只给 agent 基线仓库与 problem statement
- `start-swebench-docker.sh`: Docker 版 launcher，把目标仓库挂载进容器后再启动 shell
- `run_instance.py`: 运行单个实例并导出 patch 或 predictions JSON
- `run_manifest.py`: 从本地 JSONL manifest 顺序运行多个实例，并聚合 predictions JSONL
- `official_eval.py`: 调用官方 `swebench.harness.run_evaluation` 进行最终判分

## 用法

严格模式下，先准备实例：

```bash
python3 swebench_harness/prepare_instance.py \
  --instance-id django__django-10914
```

这个步骤会：

- clone 仓库到 `base_commit`
- 通过官方数据接口分页查找指定 `instance_id`
- 写出 `problem_statement.txt`
- 写出仅供 agent 使用的 `agent_input.json`
- 另外保存 `eval_metadata.json`，供后续评测使用，但不应喂给 agent
- 默认输出到 `swebench_harness/assets/instances/<instance_id>`

然后用准备好的基线仓库运行 agent：

```bash
python3 swebench_harness/run_instance.py \
  --repo /tmp/django__django-10914/repo \
  --problem-statement-file /tmp/django__django-10914/problem_statement.txt \
  --patch-output /tmp/model.patch \
  --image python:3.10-slim
```

如果还想直接写出一条 SWE-bench predictions 记录：

```bash
python3 swebench_harness/run_instance.py \
  --repo /path/to/task-repo \
  --problem-statement-file /path/to/problem_statement.txt \
  --patch-output /tmp/model.patch \
  --image python:3.10-slim \
  --instance-id astropy__astropy-12345 \
  --predictions-output /tmp/prediction.json
```

当前脚本只负责单实例执行。批量调度、容器编排、超时控制和官方 harness 对接，应由更外层脚本负责。

最后再把 predictions 交给官方评测 harness：

```bash
python3 swebench_harness/official_eval.py \
  --dataset-name princeton-nlp/SWE-bench_Lite \
  --predictions-path /tmp/predictions.jsonl \
  --run-id strict-eval-1 \
  --instance-id django__django-10914
```

如果默认官方镜像拉取受到限流，可以切本地构建路径：

```bash
python3 swebench_harness/official_eval.py \
  --dataset-name princeton-nlp/SWE-bench_Lite \
  --predictions-path /tmp/predictions.jsonl \
  --run-id strict-eval-local-build \
  --instance-id django__django-10914 \
  --namespace none
```

注意：

- `prepare_instance.py` 会保存评测元数据，但这些内容不应进入 agent prompt
- `official_eval.py` 依赖官方 `swebench` Python 包；本仓库不复制官方判分逻辑
- `official_eval.py` 默认把官方 report 写到 `swebench_harness/runtime/eval_reports/<run_id>`

## 批量运行

`run_manifest.py` 接收一个本地 JSONL manifest。每行一个对象，至少包含：

```json
{"instance_id":"demo__1","repo":"/path/to/repo","problem_statement_file":"/path/to/problem.txt"}
```

运行示例：

```bash
python3 swebench_harness/run_manifest.py \
  --manifest /path/to/manifest.jsonl \
  --predictions-jsonl /tmp/predictions.jsonl \
  --image python:3.10-slim
```

输出目录会为每个实例生成：

- `<instance_id>.patch`
- `<instance_id>.status.json`

当前批量入口只做本地顺序调度，不负责 checkout、容器生命周期、并发或超时。
未显式指定 `--output-dir` 时，batch 结果默认写到 `swebench_harness/runtime/batch_runs/<manifest_stem>`。
