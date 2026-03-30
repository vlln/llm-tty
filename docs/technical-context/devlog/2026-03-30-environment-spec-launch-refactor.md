# 2026-03-30 EnvironmentSpec 启动路径收敛

## 背景

运行时之前只有一条隐含路径：

- 默认启动本地 shell
- 通过 `resolve_target()` 返回命令
- 在 `SYSTEM.md` 中硬编码 `curl ${LLM_TTY_TELL_URL}`

这导致“执行环境选择”和“交还控制权提示”分散在不同位置，也让后续接入 docker / ssh 时容易堆兼容逻辑。

## 本次改动

- 删除旧的 `SessionTarget` / `resolve_target()` 路径
- 新增 `llm_tty/environment.py`
- 用单一 `EnvironmentSpec` 承载启动命令、环境变量、工作目录、环境提示和初始 ready 命令
- `main.py` 一度新增 `--env`、`--program`、`--bootstrap`、`--cwd`、`--docker-container`、`--ssh-host`
- `runtime.py` 改为在启动 tell server 之后解析环境
- `SYSTEM.md` 去掉写死的 shell + curl 提示，改为由运行时注入环境说明

## 当前结论

这次重构先解决“入口唯一化”，不追求一步到位解决所有远端细节。

当前仍保留的现实边界：

- 内建能力只覆盖本地 shell 默认路径
- 非本地环境的认证、挂载、端口转发、进入容器/远端机，都下放到用户启动脚本
- 非 shell 前台程序的出口语义仍主要依赖“程序退出”

## 启动接口继续收敛

后续继续删除了固定的 `ssh-*` / `docker-*` 启动面，最终收敛为单一 `--launcher` 入口。

启动脚本本身负责完整环境启动过程，包括：

- 交互式认证，例如 SSH 密码登录
- 建连、挂载、端口转发、进入容器或远端机器
- 在目标环境中设置 `LLM_TTY_TELL_URL`
- 暴露一个稳定前台 TTY

`llm-tty` 不再区分 “login script” 和 “start script”，只消费这条统一启动路径。

仓库中的 `bin/start-ssh.sh` 也按这个思路收敛成单脚本范例：同一条 `ssh` 启动链里既允许用户输入密码，也负责后续端口转发和远端 `exec`。

后续又补了启动期 handoff：launcher 如果需要交互式认证，当前终端会先直接与该前台进程交互；只有当它真正进入稳定 prompt 后，`llm-tty` 才打印 `begin` 并接管后续 agent 会话。这解决了 “SSH 密码提示还没完成就已经进入 agent 主循环” 的问题。

Docker 启动脚本也继续收敛成“容器名驱动”：

- 传入容器名即可
- 容器不存在时自动按默认镜像 `python:3.10-slim` 创建
- 容器存在但未运行时自动启动
- 容器内 shell 改为运行时自适应 `bash` / `sh`，避免 `slim` 镜像缺少 `bash` 导致启动失败

继续收敛后，本地环境也不再走代码内置分支，而是默认指向仓库内置的 `bin/start-local.sh`。这样本地、SSH、Docker 都统一成 “启动脚本定义计算环境”，`llm-tty` 代码只负责注入协议变量并启动 launcher。

相应地，`LLM_TTY_SSH_HOST`、`LLM_TTY_DOCKER_IMAGE` 这类环境专用配置不再作为推荐入口；示例脚本改为直接通过脚本参数或脚本内部常量定义这些信息。

最终，`llm-tty` 不再感知 `program/bootstrap/cwd` 这类“前台程序启动细节”。对 `llm-tty` 而言，只存在“启动一个脚本定义的环境，并接管它暴露的前台 TTY”。

这里的 `local/ssh/docker` 也只是仓库内置的几个 launcher 示例，不再代表固定的环境类型体系。真正的扩展点是 launcher 脚本本身；用户可以自行创建任何新 launcher，而不需要让 `llm-tty` 核心继续认识更多环境类型。

因此 `llm-tty` 最终只约定注入少量协议变量：

- `LLM_TTY_TELL_HOST`
- `LLM_TTY_TELL_PORT`
- `LLM_TTY_TELL_URL`

至于脚本里如何使用 SSH、Docker、Expect、ControlMaster、端口转发，都不再由 `llm-tty` 固定定义。

## 后续真实 smoke 追加修复

在真实 `ssh localhost` 与 docker 容器 smoke 中，又补了两处运行时问题：

- `ssh` 远端命令不能以多个 argv 片段传给 `ssh`，否则远端 `bash -lc` 只会拿到第一段命令，导致 `export` 被错误执行成“打印全部环境变量”
- `ssh -R` 不能默认复用本地 tell server 的监听端口；在 `ssh localhost` 这类场景会直接与本地 tell server 端口冲突，因此改为单独分配远端 tell 端口
- `run_session()` 的 `/exit` 早退路径此前绕过了 `finally`，会导致 tell server/pty 资源不清理；已将 `try/finally` 提到更外层

真实 smoke 结果：

- `ssh localhost` 已验证远端成功拿到 `LLM_TTY_TELL_URL` 并把 tell 打回 TUI
- docker 容器已验证通过容器可达宿主地址把 tell 打回 TUI
- 两条链路在 tell 之后的收尾仍然不稳定，当前更像 runtime 循环层问题，而不是环境可达性问题

## tell 语义收敛

基于真实 smoke 现象，进一步收敛 tell 语义：

- 内建 `local/docker/ssh` 环境统一规定：唯一出口方式就是 tell
- 一旦 assistant 输出中出现 tell 行，runtime 会截断该行后的所有后续命令
- 这意味着 tell 成为当前环境的硬性 escape 点，后续动作必须等用户回复之后再进入下一轮
- TUI 在 tell 输入态按 `Ctrl+C` 时，会先释放当前 tell 等待，再把整次会话视为用户退出

这样可以避免 `tell` 与 `exit`、`tell` 与其他命令被塞进同一轮 assistant 输出后发生时序串扰。
