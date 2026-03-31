# ADR 0009: 用 EnvironmentSpec 统一启动方式与退出提示

## 状态

Accepted

## 背景

此前运行时只支持一条隐含路径：

- 本地启动当前 shell
- 将 `curl ${LLM_TTY_TELL_URL}` 写死进 system prompt

这会带来两个问题：

- “执行环境”无法显式选择，`docker` / `ssh` / 自定义前台程序没有接入点
- “交还控制权”被写死成 shell + curl 语义，不利于后续扩展到非 shell 前台程序

## 决策

新增单一抽象 `EnvironmentSpec`，由运行时在会话启动前解析得到。

`EnvironmentSpec` 只负责 5 件事：

- 启动命令 `command`
- 启动环境变量 `env`
- 启动目录 `cwd`
- 给模型的环境提示 `prompt_text`
- 启动期交互行为描述 `interactive_startup`

运行时不再维护旧的 `SessionTarget` / `resolve_target` 路径。

## 结果

优点：

- 启动方式与退出提示收敛到一个对象，避免多套半抽象并存
- `local` / `docker` / `ssh` 可以用同一入口接入
- system prompt 不再写死 shell + curl 细节

代价：

- `docker` / `ssh` 当前仍主要依赖 shell wrapper 启动前台程序
- 跨环境 `tell` 可达性仍未完全自动化，例如容器 host 映射或 SSH 反向端口转发

## 当前范围

第一版仅落地：

- `--env local|docker|ssh`
- `--program`
- `--bootstrap`
- `--cwd`

后续若要支持更复杂的挂载、端口映射或非 shell 出口，再继续扩展 `EnvironmentSpec`，而不是恢复多层旧路径。
