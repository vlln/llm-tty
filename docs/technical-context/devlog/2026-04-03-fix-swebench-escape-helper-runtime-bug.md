## Context

一次 batch run 在用户看来像是进入 official eval 后长时间无输出，但主线程堆栈显示仍停在 `run_batch.py` 的 worker 收集阶段。

复盘 session 发现实例容器中的 `escape` helper 没有稳定完成控制权交接：

- 旧版本先走 `curl`，在部分输入下报 `curl: (3) URL using bad/illegal format or missing URL`
- 改写后又引入了一个新的运行时错误：生成的 `escape` 子脚本引用了未定义的 `helper_dir`

结果是模型多次调用 `escape` 失败，随后 fallback 到 `exit`，worker 以非零状态结束，batch 看起来像“卡住”在 eval 前后交界处。

## Fix

- `attach-swebench-instance.sh` 现在先注入独立的 `tell` helper，再注入 `escape` helper
- `tell` helper 优先使用 `python3 urllib`，只在缺少 `python3` 时回退到 `curl`
- `escape` helper 不再引用未定义变量，直接通过 `PATH` 中的 `tell` helper 发送 `__LLM_TTY_ESCAPE__`
- 更新 launcher 单测，覆盖新的 helper 结构

## Result

- `escape` 的收尾路径不再依赖脆弱的字符串拼接变量
- batch worker 可以更稳定地以完成信号结束，而不是由模型 fallback 到 `exit`
- “看似 eval 卡住”的一类问题现在能在 launcher 层提前避免
