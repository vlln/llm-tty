## Context

实际 batch run 中，上游模型网关会比较频繁地返回瞬时异常响应，例如：

- `empty assistant content`
- `unexpected response payload`

这类错误往往不是任务本身失败，而是网关或模型接口的瞬时抖动。此前 runtime 只重试 3 次，过早把一次可恢复的 run 标成 `run_error`。

## Change

- `SessionRuntime._get_llm_reply()` 的默认尝试次数从 3 提高到 5

## Result

- 对上游短暂异常更有韧性
- 只有连续 5 次取不到有效 assistant 回复时，才会将本轮会话标记为失败
