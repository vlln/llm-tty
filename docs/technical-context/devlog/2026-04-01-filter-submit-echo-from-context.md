# 2026-04-01 Filter Submit Echo From Context

## Decision

`llm-tty` now filters an exact leading echo of the current submitted text before appending turn output into model context.

## What Changed

- `runtime` now passes the current submitted text into `_process_turn()`
- before writing `turn.output` into `context.user`, runtime removes a leading prefix that exactly matches the just-submitted text
- display behavior stays unchanged: TUI and print mode still show environment `tty.output` as-is

## Rationale

After removing synthetic `tty.input`, the environment's own command echo became visible again.
That is acceptable for display, but letting the same echo flow into `context.user` causes the model to read its own submitted commands as if they were environment feedback.

This change keeps the PTY/display boundary narrow while preventing pure echoed input from polluting the model-visible trajectory.
