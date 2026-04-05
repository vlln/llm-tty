# 2026-03-30 带外信道边界收敛与陈旧测试清理

## 背景

在上一轮 launcher 收敛后，核心层仍残留了一层不该由核心决定的协议假设：

- `environment.py` 直接把 `LLM_TTY_TELL_URL` 组装成 `http://127.0.0.1:<port>`
- system prompt 直接把“如何触发带外信道”描述成 shell/curl 风格
- 仓库里的若干测试还绑定着更早期的 `tell=`、`truncate_after_escape()`、`read_turn()` 等旧 API

这会模糊职责边界。`llm-tty` 核心真正负责的是“提供稳定带外信道 + 纯 PTY 管道”，不是规定所有环境都必须说 HTTP，也不是规定目标环境必须直接理解某个 shell 命令。

## 决策

本轮把职责重新收敛为：

- 核心只向 launcher 注入 `LLM_TTY_TELL_HOST` 与 `LLM_TTY_TELL_PORT`
- launcher 自己决定如何在目标环境中把这条信道接成原生协议
- 仓库内置的 `start-local.sh` / `start-ssh.sh` / `start-docker.sh` 仍然选择为 shell 环境额外导出 `LLM_TTY_TELL_URL`
- runtime prompt 不再硬编码 `curl` / `tell=`，而只说明“使用当前环境原生提供的方式触发带外信道”

这样，shell 只是一个具体示例；游戏、tmux、串口、远端自定义网关都不必再被核心暗中塑造成 HTTP shell 协议。

## 实施

- `llm_tty/environment.py`
  - 删除核心层对 `LLM_TTY_TELL_URL` 的组装
  - prompt 改为只描述信道坐标与职责边界
- `bin/start-local.sh`
  - 根据 host/port 在本地 shell 中组装 `LLM_TTY_TELL_URL`
- `bin/start-ssh.sh`
  - 在远端 shell 中组装带 `http://` 的 `LLM_TTY_TELL_URL`
- `bin/start-docker.sh`
  - 在容器 shell 中组装带 `http://` 的 `LLM_TTY_TELL_URL`

## 测试清理

将测试从“追旧 helper / 旧协议细节”改为“断言当前公开行为”：

- `tests/test_environment.py`
  - 改为断言核心只暴露 host/port
- `tests/test_runtime.py`
  - 保留 tell server rebind 与 startup handoff 行为
- `tests/test_boundary_detectors.py`
  - 改为直接测试 `PromptDetector`
- `tests/test_tui.py`
  - 改为测试当前存在的渲染行为与 `stream_boundary()`
- `tests/test_pty_bridge.py`
  - 改为测试当前 `_pending_submit_echo` 与 `read_frame()` 行为

## 结果

现在的边界更明确：

- 核心只负责“给出带外信道坐标”
- launcher 负责“把坐标接成环境可用协议”
- shell 示例仍然能直接使用 `LLM_TTY_TELL_URL`
- 测试重新覆盖现有实现，而不是继续引用已删除 API
