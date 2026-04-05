# 2026-04-01 Restore TTY Input Facts

## Decision

`llm-tty` restores `tty.input` as a persisted fact stream, but keeps display and replay focused on environment `tty.output`.

## What Changed

- `PTYBridge` again records `tty.input` events whenever runtime writes to the PTY
- `TUI`, print mode, and resume replay still do not render `tty.input`
- removed the previous runtime-only prefix stripping workaround

## Rationale

Input facts are useful because they preserve the structural distinction between:

- what `llm-tty` sent into the environment
- what the environment emitted back

That distinction should exist in the event model even if the default UI chooses not to render input lines.

This keeps the PTY layer factual without forcing display behavior or relying on a runtime-specific string workaround.
