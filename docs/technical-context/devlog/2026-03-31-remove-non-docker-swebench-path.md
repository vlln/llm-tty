# 2026-03-31 remove non-docker swebench path

在确认 SWE-bench 适配的目标路径是“容器化 agent 运行环境 + 官方 harness 判分”之后，删除了 `swebench_harness/` 中与该路径无关的分叉。

本次收敛包括：

- 删除 `swebench_harness/start-swebench.sh`
- `run_instance.py` 不再允许切换 launcher，只固定走 `start-swebench-docker.sh`
- `run_manifest.py` 不再允许切换 launcher，只保留 `--image`
- README 明确说明 SWE-bench harness 只支持 Docker 运行环境

这样收敛后，`swebench_harness/` 的边界更明确：

- 它不是通用 launcher 试验场
- 它是一个面向 SWE-bench 的容器化 agent runner
