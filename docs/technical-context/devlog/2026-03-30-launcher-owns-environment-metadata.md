# 2026-03-30 launcher owns environment metadata

## 背景

此前 `main.py` 虽然已经收敛成单一 `--launcher` 入口，但仍然在核心里维护：

- 环境提示 `prompt_text`
- 默认 startup command
- local / launcher 的 interactive host 策略

这意味着核心仍然在“组装 environment”，还不是纯 launcher。

## 本次改动

- `main.py` 不再内置环境提示和 startup command
- launcher 需要支持 `LLM_TTY_LAUNCHER_MODE=describe`
- 在 describe 模式下，launcher 输出自己的 JSON metadata：
  - `display_name`
  - `prompt_text`
  - `interactive_startup`
  - `tell_server_host`
  - `ready_command`
- `main.py` 只负责：
  - 选定 launcher
  - 注入 tell transport 坐标
  - 调 launcher 取 metadata
  - 再按同一个 launcher 真正启动环境

## 结果

- prompt 和 startup command 的 ownership 下放给 launcher
- 默认 local 环境只是“默认 launcher 参数”而不是代码内置环境分支
- `main.py` 更接近纯 launcher / bootstrapper
