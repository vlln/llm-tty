# 2026-04-01 Only Detect Trailing Prompts

## Issue

During long-running commands such as `python3 -m pytest ... | tail -30`, the runtime could wrongly conclude that the shell prompt had returned.

The root cause was prompt detection:

- `PromptDetector.detect()` scanned all non-empty lines from the end
- if an older prompt line still existed earlier in the buffered output chunk, it could be treated as a boundary
- runtime then started a new turn while the previous foreground command was still running

That made later commands look like they were "stuck", even though they had never actually been executed by a returned shell prompt.

## Fix

- prompt detection now only accepts the final non-empty line as a prompt candidate
- if output continues after a prompt-looking line, it is no longer treated as a turn boundary

## Result

Long-running foreground commands no longer release control just because an earlier prompt line appears in the same frame.
