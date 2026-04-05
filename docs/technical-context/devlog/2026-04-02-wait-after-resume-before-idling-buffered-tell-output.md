# 2026-04-02 Wait After Resume Before Idling Buffered Tell Output

## Problem

`tell` requests pause PTY turn reading while the host/UI prepares a reply, then resume the turn once the reply is ready.

That exposed a control-flow race in `PTYBridge.read_frame()`:

- the shell could already have echoed the `tell ...` command into the frame buffer
- `pause_turn` would stop idle expiration while the user replied
- `resume_turn` could arrive on a later `select()` cycle before the shell had emitted the post-`tell` prompt
- the bridge would immediately hit `if buffer and self._pause_count == 0: return idle`

That meant the bridge returned a frame containing only the buffered pre-pause echo, without waiting for the prompt or any post-resume output.

In practice this leaked stale shell state into the next agent turn:

- the next command could consume the previous `tell` prompt as if it were its own output
- the real output from the next command then arrived one turn late

## Resolution

`PTYBridge.read_frame()` now treats `resume_turn` as a special transition:

- if the bridge resumes on a cycle where no PTY bytes were read yet, it does not immediately idle-return buffered output
- instead it continues into another read cycle and gives the PTY a fresh chance to emit the resumed command's prompt or trailing output

This keeps the existing design intact:

- no content inspection
- no special parsing of `tell` text
- only control-plane awareness of an explicit pause/resume lifecycle

## Verification

Added a targeted regression test that reproduces the race:

- buffered `tell` echo is read first
- `pause_turn` arrives
- `resume_turn` arrives later without PTY bytes in the same cycle
- the bridge must keep waiting and capture the prompt on the next PTY read instead of returning `idle` immediately

The relevant test suite passed after the fix:

```bash
python3 -m unittest tests.test_pty_bridge tests.test_runtime tests.test_main
```
