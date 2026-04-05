# 2026-04-02 Restore Long Idle Fallback While Waiting For Prompt

## Problem

`llm-tty` originally aimed to use a mixed boundary strategy:

- prompt detection first
- idle timeout as fallback

But the runtime had drifted into a stricter rule:

- when `expect_prompt=True`, `idle` no longer ended a turn
- the runtime would wait indefinitely for a prompt or EOF

That broke the original design goal for hard-to-model foreground programs such as pagers or private interactive tools.

An earlier fix reintroduced idle fallback with a short two-idle grace rule, but that still tied the decision too closely to turn-internal timing and made it easier to surface a still-running but temporarily quiet command too early.

## Resolution

The runtime now uses a simpler and more principle-aligned fallback:

- prompt still wins immediately when detected
- EOF still ends immediately
- as long as bytes keep arriving, keep waiting
- if there is no prompt or EOF and the terminal stays quiet for a longer idle window, arm the fallback
- if the terminal is still quiet through the next long idle window, return the current screen to the LLM as an observation

At the same time, the PTY idle timeout was increased from `350ms` to `1500ms`.

## Rationale

This keeps the fallback purely time-based instead of content-based:

- no need to decide whether output is shell echo or "real" program output
- no need to recognize specific foreground programs
- no need to inspect the semantic meaning of terminal text

The tradeoff is intentional:

- most ordinary commands still finish by returning to a shell prompt
- rare interactive or hard-to-classify programs take longer before the LLM sees an observation
- the system keeps a universal escape hatch without forcing the transport/runtime layer to understand command content
- the extra quiet window reduces the chance of cutting a normal command immediately after a short pause
