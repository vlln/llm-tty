# SWE-bench Harness

这个目录提供一个最小的 `llm-tty` 适配层，用于在独立仓库里运行单个 SWE-bench 风格任务，并在退出后导出 patch。

## 文件

- `SYSTEM.md`: SWE-bench 专用 system prompt，要求模型直接修改工作树并在完成后调用 `escape`
- `COMPACT.md`: SWE-bench 专用压缩提示
- `start-swebench.sh`: 专用 launcher，进入目标仓库并注入 `tell` / `escape`
- `start-swebench-docker.sh`: Docker 版 launcher，把目标仓库挂载进容器后再启动 shell
- `run_instance.py`: 运行单个实例并导出 patch 或 predictions JSON
- `run_manifest.py`: 从本地 JSONL manifest 顺序运行多个实例，并聚合 predictions JSONL

## 用法

准备一个已经 checkout 到目标基线 commit 的独立仓库，然后运行：

```bash
python3 swebench_harness/run_instance.py \
  --repo /path/to/task-repo \
  --problem-statement-file /path/to/problem_statement.txt \
  --patch-output /tmp/model.patch
```

如果还想直接写出一条 SWE-bench predictions 记录：

```bash
python3 swebench_harness/run_instance.py \
  --repo /path/to/task-repo \
  --problem-statement-file /path/to/problem_statement.txt \
  --patch-output /tmp/model.patch \
  --instance-id astropy__astropy-12345 \
  --predictions-output /tmp/prediction.json
```

当前脚本只负责单实例执行。批量调度、容器编排、超时控制和官方 harness 对接，应由更外层脚本负责。

如果实例需要旧 Python 或额外隔离环境，可以切到 Docker launcher，例如：

```bash
python3 swebench_harness/run_instance.py \
  --repo /path/to/task-repo \
  --problem-statement-file /path/to/problem_statement.txt \
  --patch-output /tmp/model.patch \
  --launcher-path /home/vlln/Project/llm-tty/swebench_harness/start-swebench-docker.sh \
  --launcher-arg python:3.10-slim
```

## 批量运行

`run_manifest.py` 接收一个本地 JSONL manifest。每行一个对象，至少包含：

```json
{"instance_id":"demo__1","repo":"/path/to/repo","problem_statement_file":"/path/to/problem.txt"}
```

运行示例：

```bash
python3 swebench_harness/run_manifest.py \
  --manifest /path/to/manifest.jsonl \
  --output-dir /tmp/swebench-batch \
  --predictions-jsonl /tmp/predictions.jsonl
```

输出目录会为每个实例生成：

- `<instance_id>.patch`
- `<instance_id>.status.json`

当前批量入口只做本地顺序调度，不负责 checkout、容器生命周期、并发或超时。
