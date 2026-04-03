## Context

“记录就是配置”的前提不只是保存参数，还要把真正影响 agent 行为的输入显式纳入 config：

- system prompt
- compact prompt
- launcher / startup script

如果这些仍然只是活文件路径，那么旧实验会被后续修改污染，无法严格复现。

## Change

- `RunBatchConfig` 新增：
  - `prompts.system_file`
  - `prompts.compact_file`
  - `runtime.launcher`
- batch 启动时会先把这些输入文件复制到 batch 目录下的 `inputs/`
- 随后写出的 `run_batch.config.yaml` 直接引用这些固化副本
- 实际运行时也使用这些固化副本，而不是工作区里的活文件

## Result

- `run_batch.config.yaml` 现在既是记录，也是本次运行的真实输入定义
- 后续调整 prompt 或 launcher 时，不会污染既有实验
- 对 prompt / launcher 的实验变量管理更接近深度学习实验里“config + frozen artifacts”的做法
