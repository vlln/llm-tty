# 2026-03-31 Remove Synthetic Input Rendering

## Decision

`llm-tty` no longer renders synthetic `tty.input` in the default UI, and it no longer strips shell submit echo inside `PTYBridge`.

## What Changed

- stopped rendering `tty.input` in the default UI and replay path
- removed submit echo stripping state and logic from `PTYBridge`
- `TUI`, print mode, and resume replay now consume only environment `tty.output` plus `runtime.error`
- updated tests and README to reflect the narrower PTY boundary

## Rationale

Synthetic input rendering in the default UI and submit echo stripping both depended on assumptions about how a shell echoes submitted commands.
Those assumptions do not belong in the PTY core.

The PTY layer now acts as a narrower transport boundary:

- model output is written into the PTY
- environment output is read back from the PTY

If an environment wants cleaner input visibility or different echo behavior, that should be solved in the environment layer, not in `llm-tty` core.
