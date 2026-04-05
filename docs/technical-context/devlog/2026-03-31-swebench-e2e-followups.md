# 2026-03-31 swebench e2e followups

在首轮 SWE-bench 风格 E2E 后，补了两处协议修正和一个最小批量入口。

修正：

- `escape` 默认不再通过 print 模式回显完成哨兵，避免污染 benchmark stdout
- SWE-bench launcher 在 bash 下显式 `set +H`，避免 `!` 触发 history expansion，干扰一行 Python 验证命令

实现方式：

- `main.py` 新增 `--suppress-print-tell-message`
- `swebench_harness/start-swebench.sh` 的 `escape` 默认发送 `__LLM_TTY_ESCAPE__`
- `swebench_harness/run_instance.py` 在 print 模式下抑制该哨兵输出

另外新增 `swebench_harness/run_manifest.py`：

- 输入本地 JSONL manifest
- 顺序运行多个实例
- 为每个实例输出 patch / status
- 可选聚合为 predictions JSONL

这仍然不是官方 SWE-bench 全量 harness；它只是为后续接真实实例 checkout、超时控制和容器编排提供一个稳定外层接口。
