# 2026-03-30 删除 resolve_environment

## 背景

上一轮虽然把默认 local launcher 的选择移出了 `resolve_environment()`，但这个函数本身仍然在内部硬编码：

- shell 包装方式
- tell 环境变量注入
- prompt 文案
- tell server 监听绑定策略

这会让 `resolve_environment` 这个名字继续误导人，以为它只是“解析一个环境”，实际上它仍然在偷偷夹带固定运行时策略。

## 本次调整

- 删除 `llm_tty/environment.py` 中的 `resolve_environment()`
- `environment.py` 只保留 `EnvironmentSpec` 数据结构
- `runtime.py` 改为显式构造 `EnvironmentSpec`
- 对应测试不再围绕 `resolve_environment()` 展开

## 结果

现在这层边界更直接：

- `EnvironmentSpec` 只是数据
- 默认 local 选择在 CLI 入口
- 运行时组装逻辑在 runtime 内部显式可见

这样至少不会再出现“一个叫 resolve 的函数，内部却仍然写死多层策略”的命名错位。
