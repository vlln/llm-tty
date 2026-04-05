# 2026-04-02 Decouple Agent Env Preparation From Eval Mode

## Decision

SWE-bench 的 `local-build` / `remote` 分支只保留给 official eval。
agent phase 不再根据 `eval-mode` 改变自身的 env image 解析或准备逻辑。

## What Changed

- `run_pipeline.py` 的 `build_prepare_command()` 不再因为 `local-build` 传 `--namespace none`
- `ensure_official_env_image()` 不再接收 `namespace`
- agent phase 统一成一条路径：
  - 从 `manifest.json` 读取 `official_env_image`
  - 如果镜像不存在，就复用官方 `build_env_images()` 本地构建
  - 构建完成后再运行 `run_instance.py`

official eval 仍然保留：

- `--eval-mode auto|remote|local-build`
- `local-build -> --namespace none`
- `remote -> 使用官方 remote namespace`

## Rationale

之前 `eval-mode` 同时影响：

- official eval 的 namespace 选择
- agent phase 的 prepare / image 解析路径

这会把两类不同职责绑在一起：

- official eval 关心的是如何解释 official image key
- agent phase 关心的是本地是否已经具备可运行的官方 env image

现在将两者拆开后，语义更清晰：

- eval phase 仍然保留官方的 local/remote 分支
- agent phase 始终只做一件事：确保官方 env image 已在本地就绪

## Why Local And Remote Exist

这两种模式的来源是官方 SWE-bench 的 image 策略：

- `local-build`
  - 以本地 Docker 构建和缓存 image 为主
  - official eval 通过 `--namespace none` 使用本地 image key

- `remote`
  - 允许 official eval 使用带 namespace 的 remote instance image
  - 适合本机无法本地构建或希望复用远端缓存的场景

它们的意义主要在 official eval，而不是 agent phase。

对当前适配层来说，继续让 agent phase 共享这组分支，只会引入额外耦合，而不会带来实际收益。
