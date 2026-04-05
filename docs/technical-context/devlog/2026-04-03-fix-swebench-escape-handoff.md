## Context

`swebench_harness` 的 system prompt 要求模型以 `escape "summary"` 结束任务，但实例 attach launcher 实际只注入了 `tell` helper。

这导致模型在实例容器里调用 `escape` 时出现 `command not found`。session 最后结束，不是因为完成信号生效，而是因为模型随后显式输入了 `exit`，或以非零状态结束。

## Fix

- `attach-swebench-instance.sh` 改为在实例容器里注入 `escape` helper
- `escape` helper 发送内部完成哨兵 `__LLM_TTY_ESCAPE__` 给 `llm-tty`
- `describe` 模式的 `ready_command` 不再依赖 `tell` helper，改为直接 `printf`

## Result

- `escape` 现在和 SWE-bench system prompt 一致
- `llm-tty` print mode 在收到完成哨兵后停止并以成功状态返回
- batch worker 随后继续导出 patch，并进入 official SWE-bench eval
