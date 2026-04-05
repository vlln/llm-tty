# 2026-04-04 Stabilize Batch Eval Artifacts And Stage Agent Workflow

## Context

An experiment batch completed with mixed outcomes:

- one non-empty patch reached official evaluation
- one run ended with `run_error`
- one run exited cleanly with an empty patch

The immediate optimization needs were:

1. keep official evaluation artifacts local to the batch directory
2. tighten the swebench system prompt so the agent works in smaller stages instead of one large shell block

## Changes

### 1. Batch-local official eval artifacts

- Default official eval `report_dir` to `<batch_dir>/official_eval`
- Run the official eval subprocess with `cwd=<batch_dir>` so the aggregate official report JSON lands inside the batch directory
- Teach `analyze_batch.py` to read that local aggregate report and classify submitted-but-not-completed instances as `eval_incomplete`

### 2. Stage-based workflow constraints in `SYSTEM.md`

Added a small set of workflow rules:

- work in stages instead of one large shell block
- narrow the scope before broad checks
- reproduce with the smallest relevant native test before editing
- do not call `escape` unless a real patch exists and relevant verification has run

## Verification

- `python3 -m unittest tests.test_swebench_batch tests.test_swebench_analysis`
- `python3 -m py_compile swebench_harness/run_batch.py swebench_harness/analyze_batch.py`
