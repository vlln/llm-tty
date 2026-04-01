# 2026-04-01 Split TTY Output Raw And Clean

## Summary

`llm-tty` already had an internal distinction between raw PTY output and ANSI-stripped text, but only the raw stream was persisted as a first-class event. That made the human-visible stream correct, while the LLM context path still had to recover a readable form indirectly.

## Resolution

- `tty.output` events now persist both `raw_text` and `clean_text`.
- `raw_text` remains the source for TUI, print mode, and replay.
- `clean_text` is the control-filtered text form intended for internal consumption.
- Removed the runtime-only submit-echo stripping step so shell-rendered echo stays part of the semantic text stream.

## Consequence

- Human-facing visibility continues to reflect the real terminal stream.
- Internal consumers now have a stable clean text field instead of inferring it from raw PTY output.
