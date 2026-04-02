# 2026-04-02 Environment Owns Assistant Submit Mode

## Problem

assistant 的一条多行回复在 shell 中不是原子执行单元。

例如：

```bash
cat > /tmp/test.qdp << 'EOF'
read serr 1 2
1 0.5 1 0.5
EOF
cat /tmp/test.qdp
```

当前实现会把这段回复按“逐次回车输入”发送进 pty。
对 here-doc 这类结构来说，中间会先出现 shell continuation prompt，再在 `EOF` 之后重新出主 prompt。

这会让一条 assistant reply 被 shell 拆成多个执行阶段，进而造成：

- context 中环境回显看起来滞后一轮
- prompt 约束必须反复要求模型把多命令压成单行 `;`
- 问题只能被缓解，不能被结构性解决

## Decision

不让 `PTYBridge` 理解 assistant 内容。

把“assistant reply 如何提交给环境执行”明确定义为 environment 语义，而不是字节桥语义。

## What Changed

- `EnvironmentSpec` 新增 `submit_mode`
- 当前支持：
  - `raw`
  - `shell_block`
- `shell_block` 下：
  - 单行回复保持原样
  - 多行回复自动包装成一次 shell block 执行

包装形式是：

```bash
bash <<'__LLM_TTY_CMD__'
...
__LLM_TTY_CMD__
```

- `runtime.py` 不再直接把 assistant 文本原样发给 bridge
- 而是调用 `environment.prepare_assistant_text(...)`
- `PTYBridge` 继续只负责字节收发，不承担 shell 语义

## Launcher Metadata

shell 型 launcher 现在在 `describe` 输出中显式声明：

- `submit_mode: "shell_block"`

当前已接入：

- `bin/start-local.sh`
- `swebench_harness/start-swebench-docker.sh`

## Rationale

这个改动的目标不是“更聪明地猜 assistant 在写什么”，而是恢复边界：

- transport 层只负责把内容送进 pty
- environment 层负责定义“什么算一次提交”

这样之后如果接别的 environment：

- 可以继续复用 `raw`
- 也可以由该 environment 自己声明新的 submit strategy

而不需要把语义判断塞回 `PTYBridge`。
