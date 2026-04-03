## Context

当上游模型网关返回非预期 JSON 结构时，`llm-tty` 之前只会报：

- `unexpected response payload`

这不足以复盘真实问题，因为 session 中没有保留原始响应体。

## Change

- `LLMClient` 增加可选 `artifact_dir`
- 在以下异常路径落盘原始响应及元数据：
  - `unexpected_response_payload`
  - `non_json_response`
  - `http_error_response`
- `create_session_runtime(...)` 默认把 artifact 目录指到当前 session 下的 `llm_response_artifacts/`
- 错误消息中附带 artifact 路径，便于从 `runtime.error` 直接追到文件

## Result

- 上游返回异常 payload 时，不再只有一句笼统报错
- session 目录下会保留可复盘的原始响应副本
- 这类问题可以直接与具体 batch/session 对应起来分析
