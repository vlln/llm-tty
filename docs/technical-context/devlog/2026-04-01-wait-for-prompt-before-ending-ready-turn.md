# 2026-04-01 Wait For Prompt Before Ending Ready Turn

## Issue

When `ready_command` used `tell`, the runtime could end the turn before the shell prompt returned.
If the shell echoed the command and then blocked waiting for the tell reply, `_read_turn(expect_prompt=True)` treated an `idle` frame as the end of the turn.
That let the main loop ask the model for another reply before the user had actually answered the tell prompt.

## Fix

- `_read_turn(expect_prompt=True)` no longer ends on `idle`
- a turn that expects the shell prompt now waits for `boundary` or `eof`
- added a runtime test that reproduces `tell` echo followed by `idle`, then prompt

## Result

`ready_command` no longer duplicates `tell` just because the user has not replied yet.
