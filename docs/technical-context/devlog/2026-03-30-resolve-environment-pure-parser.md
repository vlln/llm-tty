# 2026-03-30 resolve_environment 收敛为纯解析器

## 背景

此前 `resolve_environment()` 还残留着一层入口策略：

- 当 `launcher_text` 为空时，自动回退到仓库内置的 `bin/start-local.sh`
- 同时通过“是否为空”隐式推断 `display_name` 与启动期是否需要 interactive handoff

这让 `environment.py` 不只是解析一个已经选定的环境，还偷偷承担了“默认选哪个环境”的产品入口职责。

## 本次调整

- 默认 local launcher 的选择上提到 `main.py`
- `main.py` 显式决定：
  - 默认 launcher 路径
  - `display_name`
  - `interactive_startup`
- `resolve_environment()` 不再硬编码默认 local 路径
- `runtime.complete_startup()` 不再依赖 `display_name == "launcher"` 推断 handoff，而改为显式读取 `interactive_startup`

## 结果

现在职责边界更清晰：

- CLI 入口负责“如果用户没选 launcher，就默认用哪个 launcher”
- `environment.py` 只负责“把一个已经选定的 launcher 解析成运行时环境配置”
- startup handoff 由显式语义控制，不再依赖空值或名字猜测

监听绑定策略仍然保留当前现实假设：

- 默认 local 人类接口监听在本机
- interactive launcher 为了可达性仍绑定 `0.0.0.0`

这部分暂不继续抽象为远程人类接口模型。
