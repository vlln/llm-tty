# SWE-bench Harness

这个目录提供一个最小的 `llm-tty` 适配层，用于：

- 准备单个真实 SWE-bench 实例的 agent 初始状态
- 在 Docker 里运行 `llm-tty` 并导出 patch
- 直接把 patch 交给官方 `swebench.harness.run_evaluation`

## 文件

- `SYSTEM.md`: SWE-bench 专用 system prompt，要求模型直接修改工作树并在完成后调用 `escape`
- `COMPACT.md`: SWE-bench 专用压缩提示
- `prepare_instance.py`: 从官方数据接口准备严格的 agent 初始状态，只给 agent 基线仓库与 problem statement
- `start-swebench-docker.sh`: Docker 版 launcher，把目标仓库挂载进容器后再启动 shell
- `run_instance.py`: 运行单个实例并导出 patch 或 predictions JSON
- `run_pipeline.py`: 薄总入口，顺序调用 prepare、agent、official eval
- `run_experiment.py`: 外层实验入口，负责固定 instance 集、重复运行和聚合 summary
- `analyze_experiment.py`: 实验后处理脚本，提取每次 run 的剩余 FAIL_TO_PASS 和 patch 文件列表
- `presets/light-10.txt`: 第一组偏轻量的 10 个 instance 预设
- `run_light_experiment.sh`: 轻量预设的一键启动入口
- `official_eval.py`: 薄封装，调用官方 `swebench.harness.run_evaluation`

## 用法

首次运行前，请先按官方 SWE-bench 安装方式安装 `swebench`。

如果当前 Python 环境里没有官方 `swebench`，相关命令会自然报错并停止。

如果你希望直接一条命令跑完整流程：

```bash
python3 swebench_harness/run_pipeline.py \
  --instance-id psf__requests-2317 \
  --run-id llm-tty-psf-2317
```

这个总入口只做三步串联：

- `prepare_instance.py`
- `run_instance.py`
- `official_eval.py`

默认会自动读取仓库根目录的 `.env`。
默认工作目录是 `swebench_harness/runs/<instance_id>-<timestamp>`。
每次运行都会自动创建新的目录，避免与上一次实例工作区冲突。
官方 eval 也会在这个工作目录下生成 `logs/` 和 summary JSON，便于统一管理。
仓库基线镜像会缓存在 `swebench_harness/cache/repos/`，同一个上游仓库重复跑时会直接复用这个本地 mirror。
数据集分页结果会缓存在 `swebench_harness/cache/datasets/`，后续实例查找和 `--list-instances` 会优先读取本地缓存；只有缓存缺失时才访问远端 dataset server。

如果你不知道有哪些真实实例，可以先列出：

```bash
python3 swebench_harness/run_pipeline.py --list-instances
```

如需查看更多条目：

```bash
python3 swebench_harness/run_pipeline.py --list-instances --limit 200
```

常用参数只保留少量高频项：

- `--instance-id`
- `--run-id`
- `--eval-mode auto|remote|local-build`
- `--skip-eval`

`--eval-mode auto` 是默认值。
这个模式只影响 official eval 的 image namespace 选择。
总入口会优先检查这次实例对应的官方 image key 是否已经存在于本机 Docker：

- 如果命中本地 `local-build` 路径下的 image tag，就直接走 `local-build`
- 如果命中本地 `remote` namespace 路径下的 image tag，就直接走 `remote`
- 如果本地没有命中任何现成 image，但本机 Docker 可用，就回退到 `local-build`
- 只有在本机无法使用 Docker 时才回退到 `remote`

agent phase 不再依赖这组分支：

- 会先读取 `manifest.json` 中的 `official_env_image`
- 如果本地缺失，就直接复用官方 `swebench` 的 `build_env_images()` 先构建出来
- 然后再启动 `run_instance.py`

如果只想跑到 patch 导出为止，可以加 `--skip-eval`。
如果必须传递更底层的官方参数，可以重复使用 `--official-arg`。

严格模式下，先准备实例：

```bash
python3 swebench_harness/prepare_instance.py \
 --instance-id django__django-10914 \
  --output-dir /tmp/django__django-10914
```

这个步骤会：

- 先更新或创建本地 repo mirror，再从 mirror 派生这次运行的可写工作副本
- 优先从本地 dataset cache 查找指定 `instance_id`；缓存缺失时才通过官方数据接口分页拉取并回填缓存
- 通过官方 `swebench` harness helper 解析对应的 env image
- 写出 `problem_statement.txt`
- 写出仅供 agent 使用的 `agent_input.json`
- 另外保存 `eval_metadata.json`，供后续评测使用，但不应喂给 agent
- 在 `manifest.json` 里写出 `official_env_image`

然后用准备好的基线仓库运行 agent：

```bash
python3 swebench_harness/run_instance.py \
  --repo /tmp/django__django-10914/repo \
  --problem-statement-file /tmp/django__django-10914/problem_statement.txt \
  --patch-output /tmp/model.patch \
  --image sweb.env.x86_64.example:latest
```

如果还想直接写出一条 SWE-bench predictions 记录：

```bash
python3 swebench_harness/run_instance.py \
  --repo /path/to/task-repo \
  --problem-statement-file /path/to/problem_statement.txt \
  --patch-output /tmp/model.patch \
  --image sweb.env.x86_64.example:latest \
  --instance-id astropy__astropy-12345 \
  --predictions-output /tmp/prediction.json
```

当前脚本只负责单实例执行。批量调度、容器编排、超时控制和官方 harness 对接，应由更外层脚本负责。

如果你想先做一组可重复实验，而不是临时手工跑单例，可以用：

```bash
python3 swebench_harness/run_experiment.py \
  --instance-id astropy__astropy-14365 \
  --instance-id django__django-10914 \
  --repeats 3
```

或者从文件读取固定实例集：

```bash
python3 swebench_harness/run_experiment.py \
  --instances-file /path/to/instances.txt \
  --repeats 5
```

这个入口会在 `swebench_harness/experiments/<timestamp>/` 下写出：

- `experiment_manifest.json`
- `results.jsonl`
- `summary.json`
- `runs/<instance_id>/run-XX/`

它当前只做最小 orchestration 和聚合，不负责更细的 failure taxonomy 自动分析。

跑完一批实验后，可以再做一次后处理：

```bash
python3 swebench_harness/analyze_experiment.py \
  swebench_harness/experiments/<timestamp>
```

这个脚本会输出每次 run：

- patch 改动文件列表
- `FAIL_TO_PASS` 通过/剩余数量
- 剩余未过的目标测试

并把结构化结果写到 `analysis.json`。

如果你想直接启动当前默认的 10 个轻量 instance 预设，可以用单命令：

```bash
./swebench_harness/run_light_experiment.sh
```

它默认使用：

- `swebench_harness/presets/light-10.txt`
- `repeats=3`（可用环境变量 `LLM_TTY_EXPERIMENT_REPEATS` 覆盖）

例如：

```bash
LLM_TTY_EXPERIMENT_REPEATS=5 ./swebench_harness/run_light_experiment.sh --model-name GLM-5
```

前提：

- 对应解释器里已经安装官方 `swebench`
- 本机 Docker 可用，或你明确接受 `--eval-mode remote`

`run_light_experiment.sh` 会优先尝试：

- `LLM_TTY_EXPERIMENT_PYTHON`
- 当前激活的 `VIRTUAL_ENV`
- 仓库根目录下的 `.venv` / `venv` / `.venv*`

最后再把 predictions 交给官方评测 harness：

```bash
python3 swebench_harness/official_eval.py \
  --dataset-name princeton-nlp/SWE-bench_Lite \
  --predictions-path /tmp/predictions.jsonl \
  --run-id strict-eval-1 \
  --instance-id django__django-10914
```

如果你需要显式覆盖默认自动策略，可以强制切本地构建路径：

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
- `prepare_instance.py` 和 `official_eval.py` 都依赖官方 `swebench` Python 包
- agent phase 默认直接复用官方 SWE-bench env image，不再提供自定义 agent image 路径
- 若该 env image 本地缺失，总入口会先调用官方构建逻辑补齐
- `swebench_harness/cache/repos/` 是静态 repo mirror cache
- `swebench_harness/cache/datasets/` 是实例元数据 cache
- `swebench_harness/runs/` 是每次运行的动态可写工作区
