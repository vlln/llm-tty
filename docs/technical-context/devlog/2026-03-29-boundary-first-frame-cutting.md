# 2026-03-29 恢复 boundary-first 的帧切割顺序

## 问题

`tty core + boundary detectors` 重写后，实际切帧顺序变成了：

1. `PTYBridge.read_frame()` 先按 `idle/EOF` 返回
2. `boundary_detectors.read_turn()` 再在已切开的文本上检查 prompt

这违背了原始设计中的“强边界优先，超时兜底”。

## 影响

- 已知 prompt 不能在读循环中立即截断
- prompt 检测退化成帧后启发式
- boundary 层实际上接管了本应属于 tty core 的 `idle/EOF` 保底语义

## 修正

- `PTYBridge.read_frame()` 新增可选 `boundary_checker`
- 每次读取并归一化 chunk 后，先检查强边界；命中则立刻返回 `reason="boundary"`
- 命中的 boundary 文本随 `Frame.boundary` 一起返回，避免同一帧再做一次重复 detect
- `idle/EOF` 继续留在 tty core，作为未命中强边界时的保底策略
- `boundary_detectors.read_turn()` 不再自行决定 `idle/EOF` 切帧，只消费 `read_frame()` 的结果
- startup 首帧读取也接入同样的 boundary-first 规则

## 验证

- `python3 -m unittest tests.test_pty_bridge tests.test_boundary_detectors`
- `python3 -m compileall llm_tty tests`
