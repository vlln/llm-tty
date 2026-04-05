# 2026-04-01 Filter Context Using TTY Input Facts

## Decision

Context filtering now uses recorded `tty.input` facts from the current turn instead of a direct runtime string workaround.

## What Changed

- `runtime` now receives bridge events through a small wrapper instead of writing bridge events straight to `SessionStore`
- the wrapper still persists all bridge events unchanged
- `tty.input` events from the current turn are also tracked in memory
- before appending `turn.output` into `context.user`, runtime removes an exact leading echo that matches the recorded `tty.input` facts for that turn

## Rationale

The previous runtime-only prefix stripping patch relied on the submitted assistant string directly, which was too ad hoc.

`tty.input` is now the source of truth for:

- what `llm-tty` actually wrote into the PTY
- what may later reappear as pure environment echo

This keeps the display boundary unchanged while making context filtering depend on factual PTY input events instead of a separate workaround parameter.
