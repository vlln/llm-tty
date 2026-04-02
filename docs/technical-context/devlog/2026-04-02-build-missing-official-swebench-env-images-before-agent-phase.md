# 2026-04-02 Build Missing Official SWE-bench Env Images Before Agent Phase

## Decision

在 SWE-bench agent phase 启动前，如果 `official_env_image` 本地不存在，就先复用官方 `swebench` harness 的 `build_env_images()` 构建该 env image。

## Problem

`prepare_instance.py` 通过官方 helper 解析出了 `official_env_image`，并把它写入 `manifest.json`。

但对 `astropy__astropy-14365` 这类实例，`official_env_image` 的值是：

- `sweb.env.py.x86_64.<hash>:latest`

这不是一个保证可以从远端 registry 直接拉取的公开镜像名，而是官方 harness 基于环境脚本内容生成的本地 Docker tag。

之前的 agent phase 直接把这个 key 传给 `docker run`。当本地还没有该镜像时，Docker 会错误地尝试从：

- `docker.io/library/sweb.env...`

拉取它。镜像加速器只是在这个错误路径上暴露出了 `401` / `403` / `429`。

根本问题不是 mirror，而是我们把官方的本地缓存键当成了远端镜像引用。

## What Changed

- `run_pipeline.py` 新增 `ensure_official_env_image()`
- 在 prepare 完成、agent phase 启动前：
  - 先检查 `official_env_image` 是否已存在于本地 Docker
  - 如果不存在，则调用官方 `swebench.harness.docker_build.build_env_images()`
  - 构建成功后再继续运行 `run_instance.py`

实现上保持最小自定义：

- 不自己拼 Dockerfile
- 不自己算 image key
- 不自己重写官方构建过程
- 只负责在 agent phase 前调用官方构建入口，补齐缺失前置条件

## Rationale

这次修正遵循的原则是：

- 最大程度复用官方功能
- 最小化自行实现

这样做有两个直接收益：

- agent phase 对 official env image 的使用方式，和 official harness 的缓存模型保持一致
- 减少把官方内部约定误读成“可直接远端拉取镜像”的机会

## Verification

新增和更新了针对 `run_pipeline.py` 的测试，覆盖：

- env image 已存在时跳过构建
- env image 缺失时通过官方 `build_env_images()` 构建
- `main()` 在 agent phase 前先调用这一步准备逻辑
