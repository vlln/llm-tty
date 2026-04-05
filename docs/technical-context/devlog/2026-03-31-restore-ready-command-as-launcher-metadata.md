# 2026-03-31 restore ready_command as launcher metadata

在尝试把 startup tell 完全下放到 launcher 之后，重新恢复了 `ready_command`。

原因：

- 如果把“空 prompt 时发 startup tell”和“有 prompt 时直接进入首轮任务”都放进每个 launcher，会把同一套启动分支逻辑复制到 local / ssh / docker 等所有脚本里
- 这会让 launcher 既负责环境建立，又负责通用启动策略，导致重复实现和后续维护成本上升

最终收敛为：

- launcher 在 metadata 中声明自己的 `ready_command`
- Python runtime 统一处理：
  - 有初始 prompt：直接发送首条用户消息
  - 无初始 prompt：发送 `ready_command`
- launcher 仍只负责环境建立、tell 出口接入和环境描述

同时保留了 local 非 interactive startup 的首帧回放修复，避免本地 shell 首个 prompt 被静默吞掉。
