# 2026-04-04 Stop Runtime Immediately After Successful Escape

## Context

Recent SWE-bench runs showed a failure mode where the agent successfully called `escape`, but `llm-tty` still issued another completion request afterward.

This was especially visible when a task had already produced a useful patch and verification output, then later failed only because the provider returned an empty assistant response on the next completion.

## Root Cause

`_print_mode_tell_handler()` called `runtime.request_stop(0)`, but `SessionRuntime._run_loop()` did not treat that as an immediate terminal condition before the next completion request.

`request_stop()` terminated the bridge, but the main loop could still continue far enough to invoke another `client.complete(...)`.

## Fix

- Add an explicit `stop_requested` flag to `SessionRuntime`
- Set it inside `request_stop()`
- Check it in `_run_loop()`:
  - before starting the next completion
  - immediately after `_process_turn()` returns

This preserves normal tell behavior while making a successful `escape` act as a real stop signal for the runtime loop.

## Prompt Update

`swebench_harness/SYSTEM.md` was also tightened to emphasize:

- one output should contain only one stage
- strict observe / act cycling
- no multi-stage guessing without intermediate observation

## Verification

- `python3 -m unittest tests.test_runtime tests.test_main tests.test_swebench_batch tests.test_swebench_analysis`
- `python3 -m py_compile llm_tty/runtime.py`
