# 2026-04-02 Restore Idle Fallback While Waiting For Prompt

## Problem

`llm-tty` originally used a mixed boundary strategy:

- prompt detection first
- idle timeout as fallback

But the current runtime had drifted into a stricter rule:

- when `expect_prompt=True`, `idle` no longer ended a turn
- the runtime would wait indefinitely for a prompt or EOF

This worked for ordinary shell commands, but it broke the original design goal for hard-to-model foreground programs such as pagers or private interactive tools.

In those cases the terminal can become temporarily stable without returning to the shell prompt. The correct behavior is to surface the stable screen back to the LLM as an observation and let the model decide whether to wait, quit, continue, or interrupt.

## Resolution

`runtime._read_turn()` now restores `idle` as a fallback even when a prompt is expected.

The new rule is:

- prompt still wins immediately when detected
- EOF still ends immediately
- when waiting for a prompt, the first idle after output starts a grace period
- a second consecutive idle without a prompt ends the turn and returns the current observation to the LLM

At the same time, the PTY idle timeout was increased slightly from `200ms` to `350ms`.

## Rationale

This keeps the original design intent:

- most normal commands still end on prompt
- promptless or hard-to-classify foreground programs no longer deadlock the agent forever
- idle remains a fallback observation boundary rather than a shell-completion claim

The extra idle grace step and slightly longer timeout reduce the chance of cutting ordinary commands too aggressively while still preserving a universal escape hatch.
