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
- `main.py` 新增 `--env`、`--program`、`--bootstrap`、`--cwd`、`--docker-container`、`--ssh-host`
- `runtime.py` 改为在启动 tell server 之后解析环境
- `SYSTEM.md` 去掉写死的 shell + curl 提示，改为由运行时注入环境说明

## 当前结论

这次重构先解决“入口唯一化”，不追求一步到位解决所有远端细节。

当前仍保留的现实边界：

- `docker` 默认使用 `host.docker.internal`，如果容器环境不支持，仍需显式传入容器可达宿主地址
- `ssh` 的远端 tell 访问已改为 `ssh -R` 反向端口转发，但仍依赖远端 sshd 配置允许
- 非 shell 前台程序的出口语义仍主要依赖“程序退出”
