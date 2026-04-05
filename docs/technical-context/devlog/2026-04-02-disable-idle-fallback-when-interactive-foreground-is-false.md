# 2026-04-02 Disable Idle Fallback When Interactive Foreground Is False

## Problem

After switching the runtime toward non-interactive shell usage, prompt-wait turns could still end early through idle fallback. That caused lagging-output misalignment for quiet commands.

## Resolution

- Added `interactive_foreground` to `EnvironmentSpec`.
- Launcher metadata now controls it (`interactive_foreground: false` for current local/swebench launchers).
- `runtime._read_turn(expect_prompt=True)` now ignores idle fallback when `interactive_foreground` is `false`; it waits for prompt boundary or EOF.

## Verification

- Added runtime regression test for non-interactive mode prompt waiting.
- Updated launcher parsing test to assert `interactive_foreground` is wired from launcher metadata.
