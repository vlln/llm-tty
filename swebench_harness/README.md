# SWE-bench Harness

这个目录提供一个最小的 `llm-tty` 适配层，用于在独立仓库里运行单个 SWE-bench 风格任务，并在退出后导出 patch。

## 文件

- `SYSTEM.md`: SWE-bench 专用 system prompt，要求模型直接修改工作树并在完成后调用 `escape`
- `COMPACT.md`: SWE-bench 专用压缩提示
- `start-swebench.sh`: 专用 launcher，进入目标仓库并注入 `tell` / `escape`
- `run_instance.py`: 运行单个实例并导出 patch 或 predictions JSON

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
