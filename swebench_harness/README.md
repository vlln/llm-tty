# SWE-bench Harness

这个目录提供一个尽量薄的 `llm-tty` 适配层，用于把 agent 直接挂到官方 SWE-bench `instance` runtime 上。

核心原则：

- 复用官方 SWE-bench 的 `instance image`
- 复用官方 `/testbed` repo 安装状态
- `llm-tty` 只提供 terminal-style agent 交互
- 最终 patch 仍交给官方 `swebench.harness.run_evaluation`

## 文件

- `SYSTEM.md`: SWE-bench 专用 system prompt
- `COMPACT.md`: SWE-bench 专用压缩提示
- `instance_runtime.py`: 官方 dataset / test spec / instance container 准备
- `start-swebench-docker.sh`: 进入官方 instance container 的 launcher
- `run_instance.py`: 运行单实例 agent，并从容器导出 patch
- `run_pipeline.py`: 单实例总入口，串联 instance runtime、agent、official eval
- `run_experiment.py`: 外层实验入口，负责固定 instance 集、重复运行和聚合 summary
- `analyze_experiment.py`: 实验后处理脚本
- `run_light_experiment.sh`: 轻量预设的一键启动入口
- `official_eval.py`: 薄封装，调用官方 `swebench.harness.run_evaluation`

## 当前架构

现在的 agent phase 不再自己准备 repo 环境。

它直接复用官方 `instance image` 中已经存在的：

- `/testbed` 仓库
- 对应 `base_commit`
- 官方 `install_repo_script` 产生的 repo 安装状态

运行方式是：

1. `run_pipeline.py` 根据 `instance_id` 解析官方 `TestSpec`
2. 通过官方 harness 创建该 instance 的 Docker container
3. `llm-tty` 通过 `start-swebench-docker.sh` 进入这个容器
4. 模型直接在 `/testbed` 中工作
5. 结束后从容器里执行 `git diff --binary`
6. patch 再交给官方 eval

## 用法

首次运行前，请先按官方 SWE-bench 安装方式安装 `swebench`。

直接运行单个实例：

```bash
python3 swebench_harness/run_pipeline.py \
  --instance-id pallets__flask-4045 \
  --run-id llm-tty-flask-4045
```

默认会自动读取仓库根目录的 `.env`。
默认工作目录是 `swebench_harness/runs/<instance_id>-<timestamp>`。

如果你只想跑到 patch 导出为止：

```bash
python3 swebench_harness/run_pipeline.py \
  --instance-id pallets__flask-4045 \
  --skip-eval
```

列出实例：

```bash
python3 swebench_harness/run_pipeline.py --list-instances
```

查看更多条目：

```bash
python3 swebench_harness/run_pipeline.py --list-instances --limit 200
```

## 实验入口

批量实验仍然通过 `run_experiment.py` 调度：

```bash
python3 swebench_harness/run_experiment.py \
  --instance-id pallets__flask-4045 \
  --instance-id pallets__flask-5063 \
  --repeats 3
```

或从文件读取固定实例集：

```bash
python3 swebench_harness/run_experiment.py \
  --instances-file /path/to/instances.txt \
  --repeats 5
```

实验目录会写到：

- `swebench_harness/experiments/<timestamp>/experiment_manifest.json`
- `swebench_harness/experiments/<timestamp>/results.jsonl`
- `swebench_harness/experiments/<timestamp>/summary.json`
- `swebench_harness/experiments/<timestamp>/runs/<instance_id>/run-XX/`

跑完后可进一步分析：

```bash
python3 swebench_harness/analyze_experiment.py \
  swebench_harness/experiments/<timestamp>
```

## 轻量预设

```bash
./swebench_harness/run_light_experiment.sh
```

默认使用：

- `swebench_harness/presets/light-10.txt`
- `repeats=3`

覆盖重复次数：

```bash
LLM_TTY_EXPERIMENT_REPEATS=5 ./swebench_harness/run_light_experiment.sh
```

## 注意

- 当前实现依赖官方 `swebench` Python 包
- agent phase 直接复用官方 `instance image`，而不是只复用 `env image`
- `official_eval.py` 仍然是最终判分入口
- `swebench_harness/cache/datasets/` 仍用来缓存实例元数据
- `swebench_harness/runs/` 和 `swebench_harness/experiments/` 用于本地实验产物
