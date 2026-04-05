# 2026-03-31 real instance docker launcher

在首个真实 SWE-bench Lite 实例 `django__django-10914` 上验证时，宿主环境暴露出两个不适配点：

- 宿主只有 Python 3.12，而该 Django 基线依赖 `distutils`
- 真实实例需要额外依赖安装，不能假设宿主 Python 环境可直接运行

因此新增 `swebench_harness/start-swebench-docker.sh`，并让 `run_instance.py` / `run_manifest.py` 支持切换 launcher 与追加 launcher 参数。

当前 Docker launcher 的职责：

- 将目标仓库挂载到容器内 `/workspace`
- 复用 tell/escape 协议
- 默认使用 `python:3.10-slim`
- 允许调用方通过额外参数覆盖镜像

这样真实实例可以继续走同一套 `llm-tty -p -> escape -> git diff` 流程，但执行环境由容器承担，而不是把 `llm-tty` 主流程和宿主 Python 版本耦合在一起。
