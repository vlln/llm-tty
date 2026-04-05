# 2026-04-02 Work Around SWE-bench build_env_images None Tag Bug

## Problem

在接入官方 `build_env_images()` 之后，`astropy__astropy-14365` 首次实际运行暴露出当前安装的 `swebench` 版本存在一个接口问题。

调用链是：

- `build_env_images()`
- `build_base_images()`
- `get_test_specs_from_dataset()`
- `make_test_spec()`

当前版本中：

- `build_env_images()` / `build_base_images()` 的 `instance_image_tag`、`env_image_tag` 默认值是 `None`
- `get_test_specs_from_dataset()` 再把这些值按位置参数传给 `make_test_spec()`
- 结果 `instance_image_tag=None` 被错位传成了 `base_image_tag`
- 最终触发：
  - `AssertionError: base_image_tag cannot be None`

## Resolution

适配层没有重写官方构建过程，只做了一个最小兼容修正：

- 调用官方 `build_env_images()` 时，显式传入
  - `instance_image_tag="latest"`
  - `env_image_tag="latest"`

这样可以绕过当前官方包中的 `None` 默认值问题，同时继续复用官方构建逻辑。

## Rationale

这次修正仍然遵循同一个原则：

- 优先复用官方能力
- 只在官方当前版本存在明显接口缺陷时补一个最小兼容层

这里没有回退到自定义 Docker 构建逻辑，也没有重写 image key 生成规则。
